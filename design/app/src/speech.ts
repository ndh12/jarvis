import { useEffect, useRef, useState } from "react";
import { call, transcribe, type SttStatus } from "./api";

/**
 * 음성 입력.
 * 1순위: 로컬 Whisper(/api/stt). 녹음 → 맥에서 받아쓰기 → 입력창에 넣어 확인 후 보내기. 음성이 외부로 나가지 않는다.
 * 2순위: 서버에 Whisper가 없을 때만 브라우저 내장 음성 인식(Chrome은 Google 서버 사용).
 */
type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((e: any) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: any) => void) | null;
};

const Ctor: (new () => Recognition) | undefined =
  (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
const canRecord = typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
const MAX_SECONDS = 120;

function pickMime() {
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]) {
    if (MediaRecorder.isTypeSupported?.(m)) return m;
  }
  return "";
}

export function useDictation(onFinal: (text: string) => void, onError: (msg: string) => void) {
  const [mode, setMode] = useState<"whisper" | "browser" | "none">(canRecord ? "whisper" : Ctor ? "browser" : "none");
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [interim, setInterim] = useState("");
  const rec = useRef<Recognition | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<number>();
  const finalRef = useRef(onFinal);
  const errorRef = useRef(onError);
  finalRef.current = onFinal;
  errorRef.current = onError;

  useEffect(() => {
    call<SttStatus>("/stt")
      .then((s) => !s.available && setMode(Ctor ? "browser" : "none"))
      .catch(() => {});
    return () => {
      rec.current?.abort();
      recorder.current?.state === "recording" && recorder.current.stop();
      clearInterval(timer.current);
    };
  }, []);

  async function startWhisper() {
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      errorRef.current("마이크 권한을 허용해 주세요.");
      return;
    }
    const mime = pickMime();
    const r = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks: Blob[] = [];
    r.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    r.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      clearInterval(timer.current);
      setListening(false);
      const blob = new Blob(chunks, { type: r.mimeType || mime || "audio/webm" });
      if (blob.size < 2000) return; // 바로 끈 경우
      setBusy(true);
      try {
        const res = await transcribe(blob);
        if (res.text) finalRef.current(res.text);
        else errorRef.current("말소리를 듣지 못했어요. 다시 말해 주세요.");
      } catch (e) {
        errorRef.current(e instanceof Error ? e.message : "받아쓰지 못했어요.");
      } finally {
        setBusy(false);
      }
    };
    recorder.current = r;
    r.start(250);
    setSeconds(0);
    setListening(true);
    const started = Date.now();
    timer.current = window.setInterval(() => {
      const s = Math.floor((Date.now() - started) / 1000);
      setSeconds(s);
      if (s >= MAX_SECONDS && r.state === "recording") r.stop();
    }, 250);
  }

  function startBrowser() {
    const r = new Ctor!();
    r.lang = "ko-KR";
    r.interimResults = true;
    r.continuous = false;
    let finalText = "";
    r.onresult = (e) => {
      let live = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) finalText += t;
        else live += t;
      }
      setInterim(finalText + live);
    };
    r.onerror = (e) => {
      const code = e?.error;
      if (code === "no-speech" || code === "aborted") return;
      errorRef.current(code === "not-allowed" ? "마이크 권한을 허용해 주세요." : `음성 인식 오류: ${code || "알 수 없음"}`);
    };
    r.onend = () => {
      setListening(false);
      setInterim("");
      rec.current = null;
      if (finalText.trim()) finalRef.current(finalText.trim());
    };
    rec.current = r;
    setListening(true);
    r.start();
  }

  function toggle() {
    if (busy) return;
    if (listening) {
      if (mode === "whisper") recorder.current?.stop();
      else rec.current?.stop();
      return;
    }
    if (mode === "whisper") startWhisper();
    else if (mode === "browser") startBrowser();
    else errorRef.current("이 브라우저는 녹음을 지원하지 않아요. Chrome이나 Safari에서 열어 주세요.");
  }

  return { mode, listening, busy, seconds, interim, toggle };
}
