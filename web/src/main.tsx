import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  AudioLines,
  Boxes,
  CalendarDays,
  Check,
  CheckCheck,
  ChevronLeft,
  ChevronRight,
  Circle,
  Clock3,
  FileText,
  LayoutDashboard,
  Loader2,
  MessageSquare,
  Mic,
  Plus,
  Radio,
  Send,
  Settings,
  ShieldCheck,
  Square,
  Sun,
  Terminal,
  Wallet,
  Wifi,
  X,
} from "lucide-react";
import { ApiError, call, chat, tasksFor, useDictation, type ActionResult, type Message, type Quote, type State, type Task } from "./shared";
import { Panel, money, type Act } from "./ui";
import { DepositsPage, QuoteList, QuoteView, StockPage } from "./work";
import "./style.css";

type Page = "home" | "chat" | "calendar" | "quotes" | "approvals" | "stock" | "deposits" | "settings";
type Server = "loading" | "up" | "down" | "auth";
type Health = { codex?: { installed: boolean; logged_in: boolean; detail: string }; model?: string; busy?: boolean };
type Stt = { available: boolean; status?: string; engine?: string; model?: string; error?: string | null };

const nav: { id: Page; label: string; en: string; icon: typeof Activity }[] = [
  { id: "home", label: "관제 센터", en: "OVERVIEW", icon: LayoutDashboard },
  { id: "chat", label: "자비스 대화", en: "COMMUNICATION", icon: MessageSquare },
  { id: "calendar", label: "일정", en: "SCHEDULE", icon: CalendarDays },
  { id: "quotes", label: "견적서", en: "QUOTATIONS", icon: FileText },
  { id: "approvals", label: "승인함", en: "APPROVALS", icon: ShieldCheck },
  { id: "stock", label: "재고", en: "INVENTORY", icon: Boxes },
  { id: "deposits", label: "입금", en: "RECEIVABLES", icon: Wallet },
  { id: "settings", label: "설정", en: "SYSTEM", icon: Settings },
];

const EMPTY: State = {
  today: "",
  tasks: [],
  events: [],
  deposits: [],
  quotes: [],
  issuers: [],
  inventory: { parts: [], customers: [], moves: [], low: 0 },
  conversation: { id: "", title: "새 대화", saved: false, messages: [] },
  saved: [],
  google: { configured: false, connected: false, account: null, needs_reconnect: false, last_sync: null, error: null },
};

const pad2 = (n: number) => String(n).padStart(2, "0");
const keyOf = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
const byTime = (a: { time: string }, b: { time: string }) => (a.time || "00:00").localeCompare(b.time || "00:00");

function Radar() {
  return (
    <div className="radar" aria-label="자비스 대기 중">
      <div className="orbit orbit-one" />
      <div className="orbit orbit-two" />
      <div className="orbit orbit-three" />
      <div className="radar-sweep" />
      <div className="cross horizontal" />
      <div className="cross vertical" />
      <svg viewBox="0 0 400 400" className="radar-ticks" aria-hidden="true">
        {Array.from({ length: 80 }, (_, i) => (
          <line key={i} x1="200" y1="14" x2="200" y2={i % 5 === 0 ? "27" : "19"} transform={`rotate(${i * 4.5} 200 200)`} stroke={i % 5 === 0 ? "#50dcff" : "#1d647d"} />
        ))}
        <circle cx="200" cy="200" r="146" fill="none" stroke="#34b6e8" strokeDasharray="120 45 2 15" />
        <path d="M200 75V100M200 300V325M75 200H100M300 200H325" stroke="#78e7ff" />
        <path d="M155 183L200 157L245 183V221L200 248L155 221Z" fill="#0c3850" fillOpacity=".5" stroke="#37c9fb" />
        <path d="M155 183L200 209L245 183M200 209V248M200 157V209" fill="none" stroke="#37c9fb" />
      </svg>
      <span className="radar-tag tag-a">NEURAL INTERFACE</span>
      <span className="radar-tag tag-b">J.A.R.V.I.S / V.01</span>
      <span className="radar-point point-a" />
      <span className="radar-point point-b" />
      <div className="core-glow" />
    </div>
  );
}

function App() {
  const modalRef = useRef<HTMLDialogElement>(null);
  const chatEnd = useRef<HTMLDivElement>(null);
  const conversationId = useRef("");
  const [page, setPage] = useState<Page>("home");
  const [now, setNow] = useState(new Date());
  const [online, setOnline] = useState(navigator.onLine);
  const [data, setData] = useState<State>(EMPTY);
  const [server, setServer] = useState<Server>("loading");
  const [health, setHealth] = useState<Health>({});
  const [stt, setStt] = useState<Stt | null>(null);
  const [theme, setTheme] = useState(() => localStorage.getItem("jarvis.pc.theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
  const [input, setInput] = useState("");
  const [toast, setToast] = useState("");
  const [confirm, setConfirm] = useState<Quote | null>(null);
  const [quoteId, setQuoteId] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [thinking, setThinking] = useState("");
  const [month, setMonth] = useState(new Date(new Date().getFullYear(), new Date().getMonth(), 1));
  const [selected, setSelected] = useState(new Date().getDate());
  const [eventTitle, setEventTitle] = useState("");
  const [eventTime, setEventTime] = useState("14:00");
  const [newTask, setNewTask] = useState("");
  const [tokenDraft, setTokenDraft] = useState("");

  const refresh = useCallback(async (cid = conversationId.current) => {
    try {
      const s = await call<State>("/state" + (cid ? `?conversation=${cid}` : ""));
      conversationId.current = s.conversation.id;
      setData(s);
      setServer("up");
    } catch (e) {
      setServer(e instanceof ApiError && e.status === 401 ? "auth" : "down");
    }
  }, []);

  const checkHealth = useCallback(async () => {
    try {
      const r = await fetch("/api/health");
      setHealth(r.ok ? await r.json() : {});
    } catch {
      setHealth({});
    }
    call<Stt>("/stt").then(setStt, () => setStt(null));
  }, []);

  useEffect(() => {
    refresh();
    checkHealth();
    const t = setInterval(() => document.visibilityState === "visible" && refresh(), 30000);
    const h = setInterval(checkHealth, 60000);
    const clock = setInterval(() => setNow(new Date()), 1000);
    const on = () => setOnline(navigator.onLine);
    const focus = () => refresh();
    window.addEventListener("online", on);
    window.addEventListener("offline", on);
    window.addEventListener("focus", focus);
    return () => {
      clearInterval(t);
      clearInterval(h);
      clearInterval(clock);
      window.removeEventListener("online", on);
      window.removeEventListener("offline", on);
      window.removeEventListener("focus", focus);
    };
  }, [refresh, checkHealth]);

  // 구글 연결 후 돌아왔을 때
  useEffect(() => {
    const p = new URLSearchParams(location.search);
    if (p.get("google") === "connected") {
      setToast("구글 캘린더를 연결했습니다 · 일정을 맞추는 중");
      setPage("settings");
      history.replaceState(null, "", location.pathname);
      setTimeout(() => refresh(), 4000);
    }
  }, [refresh]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("jarvis.pc.theme", theme);
  }, [theme]);
  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => setToast(""), 4000);
      return () => clearTimeout(t);
    }
  }, [toast]);
  useEffect(() => {
    if (confirm) modalRef.current?.showModal();
  }, [confirm]);
  useEffect(() => {
    chatEnd.current?.scrollIntoView({ block: "nearest" });
  }, [data.conversation.messages.length, pending, thinking, page]);

  const act: Act = async (fn, ok) => {
    try {
      await fn();
      await refresh();
      if (ok) setToast(ok);
      return true;
    } catch (e) {
      setToast(e instanceof Error ? e.message : "서버에 연결할 수 없습니다.");
      await refresh();
      return false;
    }
  };

  async function send(text: string) {
    text = text.trim();
    if (!text || thinking) return;
    if (server !== "up") {
      setToast("자비스 서버에 연결할 수 없습니다.");
      return;
    }
    setPage("chat");
    setInput("");
    setPending(text);
    setThinking("생각 중");
    try {
      await chat(text, conversationId.current, (event, d) => {
        if (event === "conversation") conversationId.current = d.id;
        else if (event === "status") setThinking(d.text || "생각 중");
        else if (event === "error") setToast(d.text || "요청을 처리하지 못했습니다.");
      });
    } catch (e) {
      setToast(e instanceof Error ? e.message : "서버에 연결할 수 없습니다.");
    } finally {
      await refresh();
      setThinking("");
      setPending(null);
    }
  }

  async function newConversation() {
    try {
      const c = await call<{ id: string }>("/conversations", "POST");
      conversationId.current = c.id;
      await refresh(c.id);
      setToast("새 대화를 시작했습니다.");
    } catch (e) {
      setToast(e instanceof Error ? e.message : "새 대화를 만들지 못했습니다.");
    }
  }

  const dictation = useDictation(
    (t) => (dictation.mode === "whisper" ? setInput((d) => (d.trim() ? `${d.trim()} ${t}` : t)) : send(t)),
    (m) => setToast(m),
  );

  const today = data.today || keyOf(now);
  const dateKey = `${month.getFullYear()}-${pad2(month.getMonth() + 1)}-${pad2(selected)}`;
  const todayEvents = data.events.filter((e) => e.date === today).sort(byTime);
  const tasks = tasksFor(data.tasks, today, today);
  const pendingQuotes = data.quotes.filter((q) => q.status === "pending");
  const lowCount = data.inventory.parts.filter((p) => p.status !== "ok").length;
  const quote = data.quotes.find((q) => q.id === quoteId) || data.quotes[0];
  const openQuote = (id: string) => {
    setQuoteId(id);
    setPage("quotes");
  };
  const editByChat = (text: string) => {
    setInput(text);
    setPage("chat");
  };
  const connected = server === "up";
  const codexOk = !!health.codex?.logged_in;

  const composer = (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        send(input);
      }}
    >
      <button
        type="button"
        className={"mic " + (dictation.listening ? "listening" : "")}
        aria-label={dictation.listening ? "녹음 멈추고 받아쓰기" : "음성 입력"}
        disabled={dictation.mode === "none" || dictation.busy}
        onClick={dictation.toggle}
      >
        {dictation.busy ? <Loader2 size={20} className="spin" /> : dictation.listening ? <Square size={16} /> : <Mic size={20} />}
      </button>
      <input
        aria-label="자비스에게 메시지"
        placeholder={dictation.listening ? `듣는 중 ${Math.floor(dictation.seconds / 60)}:${pad2(dictation.seconds % 60)} · 다시 누르면 받아쓰기` : dictation.busy ? "받아쓰는 중…" : "자비스, 오늘은 무엇을 도와줄 수 있어?"}
        value={input}
        onChange={(e) => setInput(e.target.value)}
      />
      <button className="send" aria-label="메시지 전송" disabled={!input.trim() || !!thinking}>
        <Send size={19} />
      </button>
    </form>
  );

  const toggleTask = (t: Task) => act(() => call(`/tasks/${t.id}`, "PATCH", { done: !t.done }), !t.done && t.routine ? "다음 회차를 만들었습니다." : undefined);
  const taskContent = (
    <>
      <div className="task-list">
        {tasks.map((t) => (
          <label className={"task " + (t.done ? "done" : "")} key={t.id}>
            <input type="checkbox" checked={t.done} onChange={() => toggleTask(t)} />
            <span>{t.title}</span>
            {t.done && <CheckCheck size={16} />}
          </label>
        ))}
        {!tasks.length && <p className="muted">오늘 할 일이 없습니다.</p>}
      </div>
      <form
        className="inline-add"
        onSubmit={(e) => {
          e.preventDefault();
          if (!newTask.trim()) return;
          act(() => call("/tasks", "POST", { title: newTask.trim() })).then((ok) => ok && setNewTask(""));
        }}
      >
        <input aria-label="새 할 일" placeholder="새 할 일 추가" value={newTask} onChange={(e) => setNewTask(e.target.value)} />
        <button aria-label="할 일 추가">
          <Plus size={17} />
        </button>
      </form>
    </>
  );

  const actionLine = (a: ActionResult, i: number) => {
    if (a.type === "save_conversation") return null;
    const q = (a.type === "create_quote" || a.type === "update_quote") && a.id ? data.quotes.find((x) => x.id === a.id) : undefined;
    return (
      <div key={i} className={"act-line " + (a.ok ? "" : "fail")}>
        {a.ok ? <Check size={14} /> : <X size={14} />}
        {q ? (
          <button className="row-link" onClick={() => openQuote(q.id)}>
            {a.text}
          </button>
        ) : (
          <span>{a.text}</span>
        )}
      </div>
    );
  };
  const messages: Message[] = data.conversation.messages;
  const last = messages[messages.length - 1];

  const statusRows: [string, string, boolean][] = [
    ["API GATEWAY", connected ? "연결됨" : server === "auth" ? "토큰 필요" : "끊김", connected],
    ["AGENT CORE", codexOk ? "GPT 로그인됨" : health.codex ? "로그인 필요" : "확인 중", codexOk],
    ["VOICE ENGINE", stt?.available ? (stt.status === "ready" ? "준비됨" : "대기") : "없음", !!stt?.available],
    ["GOOGLE CALENDAR", data.google.connected ? "연결됨" : data.google.configured ? "연결 안 됨" : "설정 전", data.google.connected],
  ];

  let workspace: React.ReactNode = null;
  if (page === "stock") workspace = <StockPage data={data} act={act} setToast={setToast} />;
  else if (page === "deposits") workspace = <DepositsPage data={data} act={act} />;
  else if (page !== "home")
    workspace = (
      <div className="workspace">
        <div className="workspace-main">
          {page === "chat" ? (
            <Panel
              title={data.conversation.title || "자비스와 대화"}
              subtitle="COMMUNICATION CHANNEL"
              action={
                <button className="secondary small" onClick={newConversation}>
                  <Plus size={14} />새 대화
                </button>
              }
            >
              <div className="chat-list" aria-live="polite">
                {!messages.length && !pending ? (
                  <div className="chat-empty">
                    <AudioLines size={44} />
                    <h2>말씀하세요, 사장님.</h2>
                    <p>
                      “샘플테크로 OO시청 컴퓨터 조립 견적 써줘”, “RTX 5070 2개 입고”,
                      <br />
                      “내일 오후 3시 OO상사 미팅”처럼 말하면 됩니다.
                    </p>
                  </div>
                ) : (
                  messages.map((m) => (
                    <div key={m.id} className={"message " + m.role + (m.meta?.error ? " error" : "")}>
                      <span>{m.role === "user" ? "YOU" : "J.A.R.V.I.S"}</span>
                      <p>{m.text}</p>
                      {m.meta?.actions?.some((a) => a.type !== "save_conversation") && <div className="acts">{m.meta.actions.map(actionLine)}</div>}
                      {m === last && !thinking && !!m.meta?.choices?.length && (
                        <div className="hud-chips choice">
                          {m.meta.choices.map((c) => (
                            <button key={c} onClick={() => send(c)}>
                              {c}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  ))
                )}
                {pending && (
                  <div className="message user">
                    <span>YOU</span>
                    <p>{pending}</p>
                  </div>
                )}
                {thinking && (
                  <div className="message assistant thinking">
                    <span>J.A.R.V.I.S</span>
                    <p>
                      <Loader2 size={15} className="spin" /> {thinking}…
                    </p>
                  </div>
                )}
                <div ref={chatEnd} />
              </div>
              {composer}
              <div className="chat-footer">
                <span>
                  {health.model ? `GPT · ${health.model}` : "GPT"} · 실행한 작업은 서버에 기록됩니다
                </span>
                <span>{data.saved.length ? `저장한 대화 ${data.saved.length}개` : ""}</span>
              </div>
            </Panel>
          ) : page === "calendar" ? (
            <Panel
              title={`${month.getFullYear()}년 ${month.getMonth() + 1}월`}
              subtitle="SCHEDULE MANAGEMENT"
              action={
                <div className="month-controls">
                  <button
                    aria-label="이전 달"
                    onClick={() => {
                      setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1));
                      setSelected(1);
                    }}
                  >
                    <ChevronLeft size={20} />
                  </button>
                  <button
                    aria-label="다음 달"
                    onClick={() => {
                      setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1));
                      setSelected(1);
                    }}
                  >
                    <ChevronRight size={20} />
                  </button>
                </div>
              }
            >
              <div className="calendar">
                {["일", "월", "화", "수", "목", "금", "토"].map((d) => (
                  <span className="weekday" key={d}>
                    {d}
                  </span>
                ))}
                {Array.from({ length: month.getDay() }, (_, i) => (
                  <span key={"blank" + i} />
                ))}
                {Array.from({ length: new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate() }, (_, i) => {
                  const k = `${month.getFullYear()}-${pad2(month.getMonth() + 1)}-${pad2(i + 1)}`;
                  return (
                    <button key={i} className={(selected === i + 1 ? "selected " : "") + (k === today ? "today" : "")} onClick={() => setSelected(i + 1)}>
                      {i + 1}
                      {data.events.some((e) => e.date === k) && <i />}
                    </button>
                  );
                })}
              </div>
              <h3>
                {month.getMonth() + 1}월 {selected}일 일정
              </h3>
              {data.events
                .filter((e) => e.date === dateKey)
                .sort(byTime)
                .map((e) => (
                  <div className="event-row" key={e.id}>
                    <time>{e.time || "종일"}</time>
                    <strong>
                      {e.title}
                      {(e.place || e.origin === "google") && <small>{[e.place, e.origin === "google" ? "구글 캘린더" : ""].filter(Boolean).join(" · ")}</small>}
                    </strong>
                    <button aria-label={`${e.title} 삭제`} onClick={() => act(() => call(`/events/${e.id}`, "DELETE"), "일정을 삭제했습니다.")}>
                      <X size={17} />
                    </button>
                  </div>
                ))}
              <form
                className="event-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!eventTitle.trim()) return;
                  act(() => call("/events", "POST", { date: dateKey, time: eventTime, title: eventTitle.trim() }), "일정을 저장했습니다.").then((ok) => ok && setEventTitle(""));
                }}
              >
                <input type="time" required aria-label="일정 시간" value={eventTime} onChange={(e) => setEventTime(e.target.value)} />
                <input required aria-label="일정 이름" placeholder="새 일정 입력" value={eventTitle} onChange={(e) => setEventTitle(e.target.value)} />
                <button className="primary">
                  <Plus size={17} />
                  일정 추가
                </button>
              </form>
            </Panel>
          ) : page === "quotes" ? (
            <Panel title="견적서" subtitle="QUOTATION">
              {quote ? (
                <QuoteView q={quote} data={data} act={act} onEdit={editByChat} onApprove={setConfirm} setToast={setToast} />
              ) : (
                <div className="chat-empty">
                  <FileText size={44} />
                  <h2>아직 견적이 없습니다.</h2>
                  <p>대화창에 “샘플정보기술로 OO상사 i5-14400F, B760M 보드, DDR5 16GB 2개 견적”처럼 말해 보세요.</p>
                  <button className="primary" onClick={() => setPage("chat")}>
                    대화로 견적 요청
                  </button>
                </div>
              )}
            </Panel>
          ) : page === "approvals" ? (
            <Panel title="승인 대기함" subtitle="APPROVAL QUEUE">
              {pendingQuotes.length ? (
                <>
                  <p className="muted">승인해야 견적서 파일을 받을 수 있습니다. 눌러서 품목과 금액을 확인하세요.</p>
                  <QuoteList quotes={pendingQuotes} onSelect={openQuote} />
                </>
              ) : (
                <div className="chat-empty">
                  <CheckCheck size={48} />
                  <h2>검토할 항목이 없습니다.</h2>
                  <p>대기 중인 견적이 모두 처리되었습니다.</p>
                  <button className="primary" onClick={() => setPage("quotes")}>
                    견적서 보기
                  </button>
                </div>
              )}
            </Panel>
          ) : (
            <Panel title="워크스페이스 설정" subtitle="SYSTEM CONFIGURATION">
              <div className="setting-row">
                <div>
                  <h3>화면 테마</h3>
                  <p>HUD 인터페이스 밝기를 선택하세요.</p>
                </div>
                <button className="secondary" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
                  {theme === "dark" ? "라이트 모드로" : "다크 모드로"}
                </button>
              </div>
              <div className="setting-row">
                <div>
                  <h3>자비스 서버</h3>
                  <p>
                    {connected ? "연결됨" : server === "auth" ? "접속 토큰이 필요합니다." : "연결할 수 없습니다. 서버가 켜져 있는지 확인하세요."}
                    {health.codex && ` · GPT ${codexOk ? "로그인됨" : "로그인 필요 (서버에서 codex login)"}`}
                    {stt && ` · 음성 인식 ${stt.available ? `${stt.engine || ""} ${stt.model || ""}` : "없음"}`}
                  </p>
                </div>
                <span className={"badge " + (connected ? "success" : "")}>{connected ? "ONLINE" : "OFFLINE"}</span>
              </div>
              {server === "auth" && (
                <form
                  className="event-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!tokenDraft.trim()) return;
                    localStorage.setItem("jarvis.token", tokenDraft.trim());
                    setTokenDraft("");
                    refresh();
                  }}
                >
                  <input type="password" aria-label="접속 토큰" placeholder="접속 토큰 (JARVIS_TOKEN)" value={tokenDraft} onChange={(e) => setTokenDraft(e.target.value)} />
                  <button className="primary">저장</button>
                </form>
              )}
              <div className="setting-row">
                <div>
                  <h3>구글 캘린더</h3>
                  <p>
                    {data.google.connected
                      ? `${data.google.account || "연결됨"}${data.google.last_sync ? ` · 마지막 동기화 ${data.google.last_sync.slice(5, 16).replace("T", " ")}` : ""}`
                      : data.google.configured
                        ? "아직 연결하지 않았습니다."
                        : "서버에 구글 설정 파일(google_client.json)이 없습니다."}
                    {data.google.error && ` · ${data.google.error}`}
                  </p>
                </div>
                {data.google.connected ? (
                  <button className="secondary" onClick={() => act(() => call("/google/sync", "POST"), "구글 캘린더와 맞췄습니다.")}>
                    지금 동기화
                  </button>
                ) : (
                  data.google.configured && (
                    <button
                      className="primary"
                      onClick={() =>
                        act(async () => {
                          const r = await call<{ url: string }>("/google/connect", "POST", { origin: location.origin });
                          localStorage.setItem("jarvis.return", "/pc/");
                          location.href = r.url;
                        })
                      }
                    >
                      연결하기
                    </button>
                  )
                )}
              </div>
              <div className="setting-row">
                <div>
                  <h3>휴대폰 앱</h3>
                  <p>같은 서버의 첫 화면(/)이 휴대폰용입니다. 데이터는 이 화면과 같이 씁니다.</p>
                </div>
                <a className="secondary" href="/">
                  휴대폰 화면 열기
                </a>
              </div>
              <div className="setting-row">
                <div>
                  <h3>저장 위치</h3>
                  <p>일정·할 일·견적·재고·입금·대화는 모두 서버 컴퓨터의 데이터베이스에 저장됩니다. 견적서 파일은 서버의 data/quotes 폴더에 보관됩니다.</p>
                </div>
                <ShieldCheck size={23} />
              </div>
              <div className="reference-setting">
                <img src={`${import.meta.env.BASE_URL}assets/reference.webp`} alt="자비스 HUD 디자인 레퍼런스" />
                <div>
                  <h3>디자인 레퍼런스</h3>
                  <p>원형 코어, 청록색 패널과 하단 탐색을 바탕으로 구성했습니다. 배경은 Arwes 에셋을 사용합니다.</p>
                </div>
              </div>
            </Panel>
          )}
        </div>
        <aside className="workspace-aside">
          {page === "quotes" ? (
            <Panel title="견적 목록" subtitle="QUOTATION INDEX" action={<span className="count">{data.quotes.length}</span>}>
              <QuoteList quotes={data.quotes} selected={quote?.id} onSelect={setQuoteId} />
            </Panel>
          ) : (
            <>
              <Panel title="오늘의 할 일" subtitle="TASK PROTOCOL">
                {taskContent}
              </Panel>
              <div className="workspace-note">
                <Radio size={20} />
                <h3>개인 업무를 위한 하나의 창구.</h3>
                <p>휴대폰에서 한 일도 이 화면에 바로 보입니다.</p>
                <span>JARVIS SERVER / V.01</span>
              </div>
            </>
          )}
        </aside>
      </div>
    );

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">
            <AudioLines size={23} />
          </div>
          <div>
            J.A.R.V.I.S<span>PERSONAL ASSISTANT SYSTEM</span>
          </div>
        </div>
        <div className="top-center">
          <span className="line" />
          COMMAND CENTER
          <span className="line" />
        </div>
        <div className="top-actions">
          <span className={"demo " + (connected ? "live" : "")}>
            <Radio size={14} /> {connected ? "ONLINE" : server === "auth" ? "TOKEN REQUIRED" : server === "loading" ? "CONNECTING" : "OFFLINE"}
          </span>
          <button aria-label="화면 테마 전환" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            <Sun size={19} />
          </button>
          <button aria-label="설정 열기" onClick={() => setPage("settings")}>
            <Settings size={19} />
          </button>
        </div>
      </header>
      {(!online || server === "down" || server === "auth") && (
        <div className="offline" role="alert">
          {!online
            ? "네트워크 연결이 끊겼습니다."
            : server === "auth"
              ? "접속 토큰이 필요합니다. 설정에서 토큰을 넣거나 주소 끝에 ?token=토큰 을 붙여 여세요."
              : "자비스 서버에 연결할 수 없습니다. 서버 컴퓨터에서 자비스가 켜져 있는지 확인하세요."}
        </div>
      )}
      <main>
        <div className="page-intro">
          <div>
            <span className="eyebrow">YOUR PERSONAL INTELLIGENCE</span>
            <h1>
              {page === "home" ? "반갑습니다, 사장님." : nav.find((n) => n.id === page)?.label}
              <span className="intro-dot">/</span>
            </h1>
            <p>{page === "home" ? "오늘의 업무를 한눈에. 자비스가 준비되어 있습니다." : "JARVIS WORKSPACE · 개인 업무 비서"}</p>
          </div>
          <div className="clock">
            <strong>
              {now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}
              <small>{pad2(now.getSeconds())}</small>
            </strong>
            <span>{now.toLocaleDateString("en-US", { weekday: "long", month: "short", day: "2-digit", year: "numeric" }).toUpperCase()}</span>
          </div>
        </div>
        {page === "home" ? (
          <div className="dashboard">
            <div className="side-column">
              <Panel title="시스템 상태" subtitle="SYSTEM DIAGNOSTICS">
                <div className="system-label">
                  <span className={connected ? "" : "down"}>
                    <Circle size={8} fill="currentColor" /> {connected ? "SERVER ONLINE" : "SERVER OFFLINE"}
                  </span>
                  <small>{health.busy ? "요청 처리 중" : connected ? "대기" : "확인 필요"}</small>
                </div>
                {statusRows.map(([n, s, ok]) => (
                  <div className="metric" key={n}>
                    <div>
                      <span>{n}</span>
                      <small>{s}</small>
                    </div>
                    <div className={"meter " + (ok ? "" : "off")}>
                      <span style={{ width: ok ? "100%" : "18%" }} />
                    </div>
                  </div>
                ))}
                <div className="system-footer">
                  <Terminal size={14} /> {health.model ? `GPT · ${health.model}` : "LOCAL SERVER"} <span>V 0.1</span>
                </div>
              </Panel>
              <Panel
                title="오늘의 일정"
                subtitle="DAILY BRIEFING"
                action={
                  <button aria-label="일정 열기" onClick={() => setPage("calendar")}>
                    <ChevronRight size={18} />
                  </button>
                }
              >
                <div className="schedule-date">
                  <CalendarDays size={18} />
                  {now.getMonth() + 1}월 {now.getDate()}일<span>{todayEvents.length}개의 일정</span>
                </div>
                {todayEvents.length ? (
                  todayEvents.map((e) => (
                    <div className="event-row" key={e.id}>
                      <time>{e.time || "종일"}</time>
                      <div>
                        <strong>{e.title}</strong>
                        <small>{e.place || (e.origin === "google" ? "구글 캘린더" : "자비스")}</small>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="empty-mini">
                    <Clock3 size={24} />
                    <p>오늘은 등록된 일정이 없습니다.</p>
                    <button onClick={() => setPage("calendar")}>
                      일정 등록하기 <Plus size={13} />
                    </button>
                  </div>
                )}
              </Panel>
              <div className="voice-card">
                <AudioLines size={24} />
                <div>
                  <span>VOICE INTERFACE</span>
                  <p>{dictation.listening ? "듣고 있습니다. 다시 누르면 받아씁니다." : "당신의 한마디로 시작됩니다."}</p>
                </div>
                <button aria-label="음성 입력" disabled={dictation.mode === "none" || dictation.busy} onClick={dictation.toggle} className={dictation.listening ? "listening" : ""}>
                  {dictation.listening ? <Square size={15} /> : <Mic size={18} />}
                </button>
              </div>
            </div>
            <section className="center-stage">
              <div className="stage-top">
                <span>
                  <i /> {thinking ? "ASSISTANT WORKING" : "ASSISTANT STANDBY"}
                </span>
                <span>SECURE LOCAL WORKSPACE</span>
              </div>
              <div className="radar-area">
                <div className="radar-coordinate coord-left">
                  SYS / 01
                  <br />N 35.0160
                  <br />E 126.7108
                </div>
                <Radar />
                <div className="radar-coordinate coord-right">
                  {connected ? "CORE READY" : "CORE OFFLINE"}
                  <br />
                  INTERFACE
                  <br />
                  INITIALIZED
                </div>
              </div>
              <div className="core-caption">
                <span>{connected ? "JARVIS IS READY" : "JARVIS IS OFFLINE"}</span>
                <h2>무엇을 도와드릴까요?</h2>
                <p>일정부터 견적서·재고까지, 필요한 일을 말씀해 주세요.</p>
              </div>
              <div className="quick-commands">
                <button onClick={() => setPage("calendar")}>
                  <CalendarDays size={16} />
                  오늘 일정 {todayEvents.length}
                </button>
                <button onClick={() => setPage("quotes")}>
                  <FileText size={16} />
                  견적 검토
                </button>
                <button onClick={() => setPage("approvals")}>
                  <ShieldCheck size={16} />
                  승인 대기 {pendingQuotes.length}
                </button>
                <button onClick={() => setPage("stock")}>
                  <Boxes size={16} />
                  재고 부족 {lowCount}
                </button>
              </div>
              {composer}
              <div className="input-hint">
                <ShieldCheck size={12} /> 개인 전용 워크스페이스 <span>{thinking ? `${thinking}…` : "음성은 이 서버 밖으로 나가지 않습니다"}</span>
              </div>
            </section>
            <div className="side-column">
              <Panel title="업무 현황" subtitle="MISSION CONTROL">
                <div className="work-stats">
                  <button onClick={() => setPage("approvals")}>
                    <strong>{pad2(pendingQuotes.length)}</strong>
                    <span>승인 대기</span>
                  </button>
                  <button onClick={() => setPage("deposits")}>
                    <strong>{pad2(data.deposits.filter((d) => !d.paid_at).length)}</strong>
                    <span>미입금</span>
                  </button>
                </div>
                {pendingQuotes.slice(0, 2).map((q) => (
                  <button key={q.id} className="approval-card" onClick={() => openQuote(q.id)}>
                    <FileText size={19} />
                    <span>
                      {q.title || `${q.customer} 견적`}
                      <small>
                        {q.customer} · {q.missing ? `단가 확인 ${q.missing}개` : `${money(q.totals.total)} · 검토가 필요합니다.`}
                      </small>
                    </span>
                    <ChevronRight size={16} />
                  </button>
                ))}
                {!pendingQuotes.length && <p className="muted">승인할 견적이 없습니다.</p>}
              </Panel>
              <Panel title="오늘의 할 일" subtitle="TASK PROTOCOL" action={<span className="count">{tasks.filter((t) => t.done).length}/{tasks.length}</span>}>
                {taskContent}
              </Panel>
              <Panel title="재고 알림" subtitle="INVENTORY WATCH" action={<button aria-label="재고 열기" onClick={() => setPage("stock")}><ChevronRight size={18} /></button>}>
                {data.inventory.parts
                  .filter((p) => p.status !== "ok")
                  .slice(0, 4)
                  .map((p) => (
                    <div className="activity" key={p.id}>
                      <span className="alert">{p.qty}개</span>
                      <p>
                        {p.name}
                        <small>
                          {p.status === "out" ? "재고 없음" : `${data.inventory.low}개 이하 · 부족`}
                          {p.location ? ` · ${p.location}` : ""}
                        </small>
                      </p>
                    </div>
                  ))}
                {!lowCount && (
                  <div className="activity">
                    <span>OK</span>
                    <p>
                      재고 정상<small>부족한 부품이 없습니다.</small>
                    </p>
                  </div>
                )}
                <div className="signal-bars" aria-hidden="true">
                  {Array.from({ length: 42 }, (_, i) => (
                    <i key={i} style={{ height: 8 + ((i * 17) % 30) }} />
                  ))}
                </div>
              </Panel>
            </div>
          </div>
        ) : (
          workspace
        )}
      </main>
      <footer className="bottom">
        <div className="footer-status">
          <Wifi size={14} />
          <span>{online ? "BROWSER ONLINE" : "OFFLINE"}</span>
          <small>{connected ? "API CONNECTED" : "API DISCONNECTED"}</small>
        </div>
        <nav aria-label="주 메뉴">
          {nav.map((n) => (
            <button key={n.id} className={page === n.id ? "active" : ""} onClick={() => setPage(n.id)} aria-current={page === n.id ? "page" : undefined}>
              <n.icon size={21} />
              <span>{n.label}</span>
              <small>{n.en}</small>
              {n.id === "approvals" && pendingQuotes.length > 0 && <b>{pendingQuotes.length}</b>}
              {n.id === "stock" && lowCount > 0 && <b>{lowCount}</b>}
            </button>
          ))}
        </nav>
        <div className="footer-version">
          JARVIS INTERFACE<span>BUILD 0.1 / SERVER</span>
        </div>
      </footer>
      {toast && (
        <div className="toast" role="status">
          <Activity size={16} />
          {toast}
          <button aria-label="안내 닫기" onClick={() => setToast("")}>
            <X size={16} />
          </button>
        </div>
      )}
      {confirm && (
        <dialog ref={modalRef} className="modal" aria-labelledby="confirm-title" onCancel={() => setConfirm(null)} onClose={() => setConfirm(null)}>
          <ShieldCheck size={32} />
          <h2 id="confirm-title">견적을 승인할까요?</h2>
          <p>
            {confirm.title || confirm.customer} · {data.issuers.find((i) => i.id === confirm.issuer)?.name}
            <br />
            최종 금액 <strong>{money(confirm.totals.total)}</strong>
          </p>
          <p>
            {confirm.lines.some((l) => l.warn) ? `경고가 있는 품목 ${confirm.lines.filter((l) => l.warn).length}개를 확인했는지 보세요. ` : ""}
            {confirm.compat.length ? "호환 경고가 있습니다. " : ""}승인하면 견적서 파일을 받을 수 있습니다.
          </p>
          <div>
            <button autoFocus className="secondary" onClick={() => setConfirm(null)}>
              취소
            </button>
            <button
              className="primary"
              onClick={() => {
                const q = confirm;
                setConfirm(null);
                act(() => call(`/quotes/${q.id}/approve`, "POST"), "승인했습니다. 견적서를 받을 수 있습니다.");
              }}
            >
              <Check size={17} />
              승인
            </button>
          </div>
        </dialog>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
