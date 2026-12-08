"""구글 캘린더 연동 (표준 라이브러리만 사용).

- 인증: OAuth 2.0 데스크톱 앱 + 루프백 리디렉션 + PKCE. 권한은 calendar.events(일정 읽기·쓰기)만.
- 클라이언트 정보: server/google_client.json (구글 콘솔에서 받은 JSON) 또는 GOOGLE_CLIENT_ID/SECRET 환경변수.
- 토큰: DB kv 테이블(서버 data/ 안, 이 맥 밖으로 나가지 않음).
- 동기화
  · 올리기: 자비스에서 만든 일정(gcal_id 없음) → 구글에 추가, 자비스에서 지운 일정 → 구글에서 삭제
  · 가져오기: 지난 WINDOW_PAST일 ~ 앞으로 WINDOW_FUTURE일 구글 일정을 받아 그대로 반영(구글이 기준)
  · 자비스에서 일정을 만들거나 지우면 바로, 그 외에는 SYNC_EVERY초마다
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from . import db

try:
    import truststore

    _SSL: ssl.SSLContext | None = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
except ImportError:  # pragma: no cover
    _SSL = None

SCOPE = "https://www.googleapis.com/auth/calendar.events"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/calendar/v3"
CLIENT_FILE = Path(os.environ.get("GOOGLE_CLIENT_FILE", db.ROOT / "google_client.json"))
CALENDAR = os.environ.get("JARVIS_GCAL_ID", "primary")
SYNC_EVERY = int(os.environ.get("JARVIS_GCAL_SYNC_SECONDS", "300"))
WINDOW_PAST = 30
WINDOW_FUTURE = 180
EVENT_MINUTES = 60  # 자비스 일정은 시작 시각만 있으므로 구글에는 1시간짜리로 올린다
TZ_NAME = "Asia/Seoul"

_pending: dict[str, dict[str, Any]] = {}  # state → {verifier, redirect, origin, at}
_kick: asyncio.Event | None = None
_loop: asyncio.AbstractEventLoop | None = None
_lock = asyncio.Lock()
_last: dict[str, Any] = {"at": None, "error": None, "pulled": 0, "pushed": 0}


class GoogleError(RuntimeError):
    pass


# ---------- 설정/토큰 ----------


def client() -> dict[str, str] | None:
    cid, secret = os.environ.get("GOOGLE_CLIENT_ID"), os.environ.get("GOOGLE_CLIENT_SECRET")
    if cid and secret:
        return {"client_id": cid, "client_secret": secret}
    if CLIENT_FILE.exists():
        try:
            data = json.loads(CLIENT_FILE.read_text())
            info = data.get("installed") or data.get("web") or data
            if info.get("client_id") and info.get("client_secret"):
                return {"client_id": info["client_id"], "client_secret": info["client_secret"]}
        except (OSError, ValueError):
            return None
    return None


def _kv_get(key: str) -> Any:
    r = db.rows("SELECT value FROM kv WHERE key = ?", (key,))
    return json.loads(r[0]["value"]) if r else None


def _kv_set(key: str, value: Any) -> None:
    if value is None:
        db.execute("DELETE FROM kv WHERE key = ?", (key,))
    else:
        db.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def token() -> dict[str, Any] | None:
    return _kv_get("google.token")


def status() -> dict[str, Any]:
    t = token()
    return {
        "configured": client() is not None,
        "connected": bool(t),
        "account": t.get("email") if t else None,
        "needs_reconnect": bool(t and t.get("broken")),
        "last_sync": _last["at"],
        "error": _last["error"],
    }


# ---------- HTTP ----------


def _http(method: str, url: str, *, form: dict | None = None, body: dict | None = None, auth: str | None = None) -> Any:
    headers = {"Accept": "application/json"}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if auth:
        headers["Authorization"] = f"Bearer {auth}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20, context=_SSL) as res:
            raw = res.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read() or b"{}")
        except ValueError:
            detail = {}
        err = GoogleError(_explain(exc.code, detail))
        err.status = exc.code  # type: ignore[attr-defined]
        err.detail = detail  # type: ignore[attr-defined]
        raise err from None
    except urllib.error.URLError as exc:
        raise GoogleError(f"구글에 접속하지 못했어요 ({exc.reason}).") from None


def _explain(code: int, detail: dict) -> str:
    e = detail.get("error")
    if isinstance(e, dict):
        msg = e.get("message") or ""
        if "has not been used" in msg or "is disabled" in msg:
            return "구글 클라우드 콘솔에서 Google Calendar API를 '사용'으로 켜 주세요."
        return f"구글 캘린더 오류 ({code}) {msg}".strip()
    if e == "invalid_grant":
        return "구글 연결이 만료됐어요. 다시 연결해 주세요."
    return f"구글 오류 ({code}) {e or ''}".strip()


async def _access_token() -> str:
    t = token()
    if not t:
        raise GoogleError("구글 캘린더가 연결되어 있지 않아요.")
    if t.get("access_token") and t.get("expires_at", 0) > time.time() + 60:
        return t["access_token"]
    c = client()
    if not c:
        raise GoogleError("google_client.json이 없어요.")
    try:
        res = await asyncio.to_thread(
            _http, "POST", TOKEN_URL,
            form={**c, "grant_type": "refresh_token", "refresh_token": t["refresh_token"]},
        )
    except GoogleError as exc:
        if getattr(exc, "status", 0) in (400, 401):
            t["broken"] = True
            _kv_set("google.token", t)
        raise
    t.update(access_token=res["access_token"], expires_at=time.time() + int(res.get("expires_in", 3600)), broken=False)
    _kv_set("google.token", t)
    return t["access_token"]


async def _api(method: str, path: str, body: dict | None = None, **params: Any) -> Any:
    tok = await _access_token()
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    url = f"{API}{path}" + (f"?{q}" if q else "")
    return await asyncio.to_thread(_http, method, url, body=body, auth=tok)


# ---------- 연결 (OAuth) ----------


def _loopback(origin: str) -> bool:
    try:
        u = urllib.parse.urlsplit(origin)
    except ValueError:
        return False
    return u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost") and not u.path.strip("/")


def start(origin: str) -> str:
    """구글 동의 화면 주소를 만든다. origin = 앱 주소(예: http://127.0.0.1:5180)."""
    c = client()
    if not c:
        raise GoogleError("server/google_client.json이 없어요. README의 구글 캘린더 설정을 따라 주세요.")
    origin = origin.rstrip("/")
    if not _loopback(origin):
        raise GoogleError("구글 연결은 이 맥에서 http://127.0.0.1 주소로 열었을 때만 할 수 있어요.")
    for s, v in list(_pending.items()):
        if time.time() - v["at"] > 600:
            _pending.pop(s, None)
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    redirect = f"{origin}/api/google/callback"
    _pending[state] = {"verifier": verifier, "redirect": redirect, "origin": origin, "at": time.time()}
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": c["client_id"],
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": f"{SCOPE} openid email",
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })


async def finish(state: str, code: str) -> str:
    """콜백 처리. 돌아갈 앱 주소를 돌려준다."""
    p = _pending.pop(state, None)
    if not p or time.time() - p["at"] > 600:
        raise GoogleError("연결 요청이 만료됐어요. 다시 눌러 주세요.")
    c = client()
    if not c:
        raise GoogleError("google_client.json이 없어요.")
    res = await asyncio.to_thread(
        _http, "POST", TOKEN_URL,
        form={**c, "code": code, "code_verifier": p["verifier"], "grant_type": "authorization_code", "redirect_uri": p["redirect"]},
    )
    if SCOPE not in (res.get("scope") or ""):
        raise GoogleError("캘린더 권한에 체크하지 않았어요. 다시 연결하면서 캘린더 항목을 허용해 주세요.")
    if not res.get("refresh_token"):
        raise GoogleError("구글이 갱신 토큰을 주지 않았어요. 구글 계정 > 보안 > 서드파티 앱에서 자비스를 삭제하고 다시 연결해 주세요.")
    _kv_set("google.token", {
        "refresh_token": res["refresh_token"],
        "access_token": res["access_token"],
        "expires_at": time.time() + int(res.get("expires_in", 3600)),
        "email": _email(res.get("id_token")),
        "connected_at": db.now_iso(),
    })
    db.audit("google.connect", {"account": _email(res.get("id_token"))})
    kick()
    return p["origin"]


def _email(id_token: str | None) -> str | None:
    """id_token은 구글 토큰 엔드포인트에서 TLS로 직접 받은 것이라 서명 검증 없이 이메일만 읽는다."""
    if not id_token:
        return None
    try:
        payload = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("email")
    except (IndexError, ValueError):
        return None


async def disconnect() -> None:
    t = token()
    if t:
        try:
            await asyncio.to_thread(_http, "POST", REVOKE_URL, form={"token": t["refresh_token"]})
        except GoogleError:
            pass  # 이미 끊긴 경우도 있음. 로컬 토큰은 어쨌든 지운다.
    _kv_set("google.token", None)
    # 구글에서 가져온 일정은 지우고, 자비스에서 만든 일정은 연결 표시만 지워 남긴다.
    db.execute("DELETE FROM events WHERE origin = 'google'")
    db.execute("DELETE FROM events WHERE deleted_at IS NOT NULL")
    db.execute("UPDATE events SET gcal_id = NULL, gcal_etag = NULL")
    _last.update(at=None, error=None)
    db.audit("google.disconnect", {})


# ---------- 변환 ----------


def _to_google(e: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {"summary": e["title"]}
    if e["place"]:
        body["location"] = e["place"]
    if e["time"]:
        start = datetime.fromisoformat(f"{e['date']}T{e['time']}:00")
        end = start + timedelta(minutes=EVENT_MINUTES)
        body["start"] = {"dateTime": start.isoformat(), "timeZone": TZ_NAME}
        body["end"] = {"dateTime": end.isoformat(), "timeZone": TZ_NAME}
    else:
        d = date.fromisoformat(e["date"])
        body["start"] = {"date": d.isoformat()}
        body["end"] = {"date": (d + timedelta(days=1)).isoformat()}
    return body


def _from_google(g: dict[str, Any]) -> dict[str, Any] | None:
    s = g.get("start") or {}
    if "dateTime" in s:
        dt = datetime.fromisoformat(s["dateTime"].replace("Z", "+00:00")).astimezone(db.TZ)
        d, t = dt.date().isoformat(), dt.strftime("%H:%M")
    elif "date" in s:
        d, t = s["date"], ""  # 종일 일정
    else:
        return None
    return {
        "date": d,
        "time": t,
        "title": (g.get("summary") or "(제목 없음)").strip()[:200],
        "place": (g.get("location") or "").strip()[:100] or None,
        "gcal_id": g["id"],
        "gcal_etag": g.get("etag"),
    }


# ---------- 동기화 ----------


async def _push() -> int:
    n = 0
    for e in db.rows("SELECT * FROM events WHERE deleted_at IS NOT NULL"):
        if e["gcal_id"]:
            try:
                await _api("DELETE", f"/calendars/{urllib.parse.quote(CALENDAR)}/events/{urllib.parse.quote(e['gcal_id'])}")
            except GoogleError as exc:
                if getattr(exc, "status", 0) not in (404, 410):
                    raise
        db.execute("DELETE FROM events WHERE id = ?", (e["id"],))
        n += 1
    for e in db.rows("SELECT * FROM events WHERE gcal_id IS NULL AND deleted_at IS NULL"):
        g = await _api("POST", f"/calendars/{urllib.parse.quote(CALENDAR)}/events", _to_google(e))
        db.execute("UPDATE events SET gcal_id = ?, gcal_etag = ? WHERE id = ?", (g["id"], g.get("etag"), e["id"]))
        n += 1
    return n


async def _pull() -> int:
    today = db.now().date()
    t_min = datetime.combine(today - timedelta(days=WINDOW_PAST), datetime.min.time(), db.TZ)
    t_max = datetime.combine(today + timedelta(days=WINDOW_FUTURE), datetime.min.time(), db.TZ)
    items: list[dict[str, Any]] = []
    page = None
    while True:
        res = await _api(
            "GET", f"/calendars/{urllib.parse.quote(CALENDAR)}/events",
            timeMin=t_min.isoformat(), timeMax=t_max.isoformat(), singleEvents="true",
            maxResults=2500, pageToken=page,
        )
        items += res.get("items") or []
        page = res.get("nextPageToken")
        if not page:
            break
    seen: set[str] = set()
    changed = 0
    local = {e["gcal_id"]: e for e in db.rows("SELECT * FROM events WHERE gcal_id IS NOT NULL")}
    for g in items:
        if g.get("status") == "cancelled":
            continue
        ev = _from_google(g)
        if not ev:
            continue
        seen.add(ev["gcal_id"])
        cur = local.get(ev["gcal_id"])
        if cur is None:
            db.execute(
                "INSERT INTO events (id, date, time, title, created_at, place, gcal_id, gcal_etag, origin)"
                " VALUES (?,?,?,?,?,?,?,?, 'google')",
                (db.new_id(), ev["date"], ev["time"], ev["title"], db.now_iso(), ev["place"], ev["gcal_id"], ev["gcal_etag"]),
            )
            changed += 1
        elif cur["deleted_at"] is None and cur["gcal_etag"] != ev["gcal_etag"]:
            db.execute(
                "UPDATE events SET date = ?, time = ?, title = ?, place = ?, gcal_etag = ? WHERE id = ?",
                (ev["date"], ev["time"], ev["title"], ev["place"], ev["gcal_etag"], cur["id"]),
            )
            changed += 1
    # 구글에서 지워진 일정(가져오는 기간 안에 있던 것만)
    lo, hi = t_min.date().isoformat(), (t_max.date() - timedelta(days=1)).isoformat()
    for gid, e in local.items():
        if gid not in seen and e["deleted_at"] is None and lo <= e["date"] <= hi:
            db.execute("DELETE FROM events WHERE id = ?", (e["id"],))
            changed += 1
    return changed


async def sync() -> dict[str, Any]:
    if not token():
        raise GoogleError("구글 캘린더가 연결되어 있지 않아요.")
    async with _lock:
        try:
            pushed = await _push()
            pulled = await _pull()
        except GoogleError as exc:
            _last.update(error=str(exc))
            db.audit("google.sync_error", {"error": str(exc)})
            raise
        _last.update(at=db.now_iso(), error=None, pushed=pushed, pulled=pulled)
        if pushed or pulled:
            db.audit("google.sync", {"pushed": pushed, "pulled": pulled})
        return {"pushed": pushed, "pulled": pulled, "at": _last["at"]}


def kick() -> None:
    """일정이 바뀌었으니 곧 동기화하라고 알린다(어느 스레드에서 불러도 됨)."""
    if _loop and _kick and token():
        _loop.call_soon_threadsafe(_kick.set)


async def run_forever() -> None:
    global _kick, _loop
    _kick = asyncio.Event()
    _loop = asyncio.get_running_loop()
    _kick.set()  # 서버가 켜지면 바로 한 번 동기화
    while True:
        try:
            await asyncio.wait_for(_kick.wait(), timeout=SYNC_EVERY)
        except asyncio.TimeoutError:
            pass
        _kick.clear()
        await asyncio.sleep(1)  # 연달아 바뀌는 경우 한 번에 모아서
        t = token()
        if not t or t.get("broken"):
            continue
        try:
            await sync()
        except GoogleError:
            pass  # 상태(_last.error)로 앱에 표시
        except Exception as exc:  # noqa: BLE001 — 백그라운드 루프는 죽지 않게
            _last.update(error=f"동기화 중 오류: {exc.__class__.__name__}")
