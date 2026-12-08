"""로컬 음성 인식 (Whisper). 음성은 이 컴퓨터 밖으로 나가지 않는다.

엔진 (JARVIS_STT_ENGINE, 기본 auto)
- mlx: Apple 칩 맥. mlx-community/whisper-large-v3-turbo (GPU, 문장당 1초 미만)
- faster: 그 밖의 PC(Intel/AMD, Windows/Linux). faster-whisper large-v3-turbo
  장치(JARVIS_STT_DEVICE, 기본 auto): NVIDIA GPU가 보이면 cuda(float16), 아니면 cpu(int8).
  GPU에서 불러오기·시험 받아쓰기가 실패하면 자동으로 CPU로 내려간다.
- auto: mlx가 설치돼 있으면 mlx, 아니면 faster
모델은 처음 한 번 다운로드(약 1.6GB). JARVIS_STT_MODEL로 바꿀 수 있다.
정확도 보정: 업무 용어/거래처명을 initial_prompt로 주고, 받아쓴 뒤 교정 규칙 적용.
"""

from __future__ import annotations

import asyncio
import ctypes
import importlib.util
import os
import sys
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import db

MAX_BYTES = 25 * 1024 * 1024
MAX_SECONDS = 120
DEFAULT_MODEL = {"mlx": "mlx-community/whisper-large-v3-turbo", "faster": "large-v3-turbo"}


def _has(mod: str) -> bool:
    return importlib.util.find_spec(mod) is not None


def _engine() -> str | None:
    want = os.environ.get("JARVIS_STT_ENGINE", "auto")
    if want in ("mlx", "faster"):
        return want if _has({"mlx": "mlx_whisper", "faster": "faster_whisper"}[want]) else None
    if _has("mlx_whisper"):
        return "mlx"
    if _has("faster_whisper"):
        return "faster"
    return None


ENGINE = _engine()
MODEL = os.environ.get("JARVIS_STT_MODEL") or DEFAULT_MODEL.get(ENGINE or "", "")

# MLX의 GPU 스트림은 스레드마다 따로라서, 모델 로드와 받아쓰기를 항상 같은 스레드 하나에서 한다.
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stt")
_lock = threading.Lock()
_state: dict[str, Any] = {"status": "idle", "error": None}  # idle | loading | ready | error
_faster: Any = None
_device: str | None = None  # faster 엔진이 실제로 쓰는 장치: cuda | cpu

TERMS = "견적, 매입가, 마진, 부가세, 입금, 거래처, 컴퓨존, RTX 5070, RTX 5070 Ti, RTX 5080, DDR5, SSD, NVMe, 파워, 메인보드, 라이젠, 인텔"


def available() -> bool:
    if ENGINE == "mlx":
        return shutil.which("ffmpeg") is not None  # mlx-whisper는 ffmpeg로 디코딩
    return ENGINE == "faster"  # faster-whisper는 자체 디코더(PyAV)


def status() -> dict[str, Any]:
    if not available():
        why = "ffmpeg가 없어요 (brew install ffmpeg)." if ENGINE == "mlx" else "음성 인식 패키지가 설치되어 있지 않아요."
        return {"available": False, "status": "missing", "error": why, "model": MODEL, "engine": ENGINE}
    return {"available": True, "model": MODEL, "engine": ENGINE, "device": _device, **_state}


def _preload_cuda_libs() -> None:
    """pip로 받은 nvidia-cublas/cudnn(.venv 안)을 미리 올려 둔다. LD_LIBRARY_PATH 없이도 CTranslate2가 찾게."""
    if not sys.platform.startswith("linux"):
        return
    libs: list[str] = []
    for base in sys.path:
        for sub in ("cublas", "cudnn"):
            d = os.path.join(base, "nvidia", sub, "lib")
            if os.path.isdir(d):
                libs += sorted(os.path.join(d, f) for f in os.listdir(d) if ".so" in f)
    # 서로 의존하므로, 더 이상 올라가는 게 없을 때까지 반복
    pending = libs
    while pending:
        left = []
        for path in pending:
            try:
                ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL)
            except OSError:
                left.append(path)
        if len(left) == len(pending):
            break
        pending = left


def _want_cuda() -> bool:
    want = os.environ.get("JARVIS_STT_DEVICE", "auto")
    if want == "cpu":
        return False
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


def _load_faster() -> None:
    global _faster, _device
    import numpy as np
    from faster_whisper import WhisperModel

    _preload_cuda_libs()
    if _want_cuda():
        try:
            m = WhisperModel(MODEL, device="cuda", compute_type=os.environ.get("JARVIS_STT_COMPUTE", "float16"))
            # cuDNN·커널 문제는 첫 받아쓰기에서야 드러나서, 1초 무음으로 시험한다
            list(m.transcribe(np.zeros(16000, dtype=np.float32), language="ko")[0])
            _faster, _device = m, "cuda"
            return
        except Exception as exc:  # noqa: BLE001 — CPU로 내려간다
            print(f"[stt] GPU 사용 실패, CPU로 전환: {exc}", file=sys.stderr)
    threads = int(os.environ.get("JARVIS_STT_THREADS", "0")) or max(1, (os.cpu_count() or 4) - 2)
    _faster = WhisperModel(MODEL, device="cpu", compute_type="int8", cpu_threads=threads)
    _device = "cpu"


def _load() -> None:
    """모델을 메모리에 올린다(처음이면 다운로드). 블로킹, _worker 스레드에서만."""
    _state.update(status="loading", error=None)
    try:
        if ENGINE == "mlx":
            import mlx.core as mx
            from mlx_whisper.transcribe import ModelHolder

            ModelHolder.get_model(MODEL, mx.float16)  # transcribe()와 같은 캐시를 채운다
        else:
            _load_faster()
        _state.update(status="ready")
    except Exception as exc:  # noqa: BLE001
        _state.update(status="error", error=f"음성 모델을 불러오지 못했어요 ({exc.__class__.__name__}).")
        raise


def preload() -> None:
    """서버 시작 때 백그라운드로 모델을 올려 둔다(첫 녹음이 느리지 않게)."""
    if available() and _state["status"] == "idle":
        _worker.submit(_safe, _load)


def _safe(fn) -> None:
    try:
        with _lock:
            fn()
    except Exception:  # noqa: BLE001 — 상태에 기록됨
        pass


def glossary() -> str:
    """거래처명은 받아쓰기 정확도에 가장 큰 영향을 준다."""
    names: list[str] = []
    for r in db.rows(
        "SELECT name FROM (SELECT name, created_at FROM deposits UNION ALL SELECT customer, created_at FROM quotes)"
        " GROUP BY name ORDER BY MAX(created_at) DESC LIMIT 20"
    ):
        n = (r["name"] or "").strip()
        if n and n not in names:
            names.append(n)
    return TERMS + (", " + ", ".join(names) if names else "")


# 받아쓴 뒤 교정 (모델 번호 + 수량이 붙는 문제가 대표적)
GPU = r"(RTX|GTX|RX)\s?"
FIXES: list[tuple[re.Pattern[str], str]] = [
    # "RTX 5072개" (5070 2개) — 그래픽카드 번호는 끝자리가 0
    (re.compile(GPU + r"(\d{3})([1-9])\s?(개|장|대|EA)", re.I), r"\1 \g<2>0 \3\4"),
    # "RTX 50702개" / "RTX 507010개"
    (re.compile(GPU + r"(\d{3}0)(\d{1,2})\s?(개|장|대|EA)", re.I), r"\1 \2 \3\4"),
    (re.compile(r"(\d{4})\s?티아이\b|(\d{4})\s?TI\b"), lambda m: f"{m.group(1) or m.group(2)} Ti"),
    (re.compile(r"디디알\s?(파이브|5|오)", re.I), "DDR5"),
    (re.compile(r"디디알\s?(포|4|사)", re.I), "DDR4"),
    (re.compile(r"알티엑스\s?"), "RTX "),
    (re.compile(r"(\d)\s?기가\b"), r"\1GB"),
    (re.compile(r"(\d)\s?테라\b"), r"\1TB"),
]


def correct(text: str) -> str:
    text = " ".join(text.split())
    for pat, rep in FIXES:
        text = pat.sub(rep, text)
    return text.strip()


def _transcribe(path: str) -> dict[str, Any]:
    with _lock:
        if _state["status"] != "ready":
            _load()
        t = time.time()
        if ENGINE == "mlx":
            import mlx_whisper

            r = mlx_whisper.transcribe(
                path,
                path_or_hf_repo=MODEL,
                language="ko",
                initial_prompt=glossary(),
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                verbose=None,
            )
            segments = r.get("segments") or []
        else:
            it, _info = _faster.transcribe(
                path,
                language="ko",
                initial_prompt=glossary(),
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                vad_filter=True,
                beam_size=5,
            )
            segments = [{"text": seg.text, "no_speech_prob": seg.no_speech_prob} for seg in it]
        r = {"segments": segments}
    segs = [s for s in r.get("segments") or [] if s.get("no_speech_prob", 0) < 0.6]
    raw = "".join(s["text"] for s in segs) if segs else ""
    # 침묵에서 흔히 나오는 환각 문구
    if re.fullmatch(r"\s*(감사합니다|시청해\s?주셔서 감사합니다|구독과 좋아요.*|MBC 뉴스.*|\.+)\s*[.!]?\s*", raw or ""):
        raw = ""
    return {"text": correct(raw), "raw": raw.strip(), "elapsed": round(time.time() - t, 2)}


async def transcribe(audio: bytes, suffix: str) -> dict[str, Any]:
    if not available():
        raise RuntimeError("로컬 음성 인식이 설치되어 있지 않아요 (mlx-whisper, ffmpeg).")
    if len(audio) < 1000:
        raise RuntimeError("녹음이 너무 짧아요.")
    tmp = db.DATA_DIR / f"stt-{db.new_id()}{suffix}"
    tmp.write_bytes(audio)
    try:
        dur = await _duration(str(tmp))
        if dur is not None and dur > MAX_SECONDS:
            raise RuntimeError(f"한 번에 {MAX_SECONDS // 60}분까지만 받아쓸 수 있어요.")
        try:
            return await asyncio.get_running_loop().run_in_executor(_worker, _transcribe, str(tmp))
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001 — 디코딩 실패 등
            raise RuntimeError(f"받아쓰지 못했어요 ({exc.__class__.__name__}).") from exc
    finally:
        tmp.unlink(missing_ok=True)


async def _duration(path: str) -> float | None:
    if not shutil.which("ffprobe"):
        return None
    p = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    out, _ = await p.communicate()
    try:
        return float(out.decode().strip())
    except ValueError:
        return None  # webm은 길이 정보가 없을 수 있음
