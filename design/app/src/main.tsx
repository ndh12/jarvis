import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { ApiError, call, chat, downloadXlsx, type ActionResult, type CalEvent, type Deposit, type Message, type State, type Task } from "./api";
import { Icon } from "./icons";
import {
  ArchiveSheet,
  DepositForm,
  DepositSheet,
  EventForm,
  EventSheet,
  GoogleSheet,
  googleLabel,
  ProductPicker,
  QuoteEditSheet,
  SaveSheet,
  TaskForm,
  TaskSheet,
  type Act,
} from "./sheets";
import { CustomerScreen, PartRow, PartScreen, StockScreen, type StockTab } from "./inventory";
import { useDictation } from "./speech";
import { addDays, dot, longDate, money, pad, parse, taskDetail, tasksFor, WEEK, ymd } from "./util";
import "./style.css";

type Screen =
  | { name: "home" }
  | { name: "chat" }
  | { name: "deposits" }
  | { name: "ledger" }
  | { name: "calendar" }
  | { name: "quotes" }
  | { name: "quote"; id: string }
  | { name: "stock"; tab?: StockTab }
  | { name: "part"; id: string; from?: Screen }
  | { name: "customer"; id: string };

type Sheet =
  | { kind: "save"; title: string }
  | { kind: "task"; id: string }
  | { kind: "taskAdd"; due: string | null }
  | { kind: "archive" }
  | { kind: "depositAdd" }
  | { kind: "deposit"; id: string }
  | { kind: "eventAdd"; date: string }
  | { kind: "event"; id: string }
  | { kind: "quoteEdit"; id: string }
  | { kind: "pick"; quoteId: string; lineId: string }
  | { kind: "google" };

const emptyState: State = {
  today: ymd(new Date()),
  tasks: [],
  events: [],
  deposits: [],
  quotes: [],
  issuers: [],
  inventory: { parts: [], customers: [], moves: [], low: 3 },
  conversation: { id: "", title: "새 대화", saved: false, messages: [] },
  saved: [],
  google: { configured: false, connected: false, account: null, needs_reconnect: false, last_sync: null, error: null },
};
const NOTIFIED = "jarvis.notified";

function App() {
  const [data, setData] = useState<State>(emptyState);
  const [server, setServer] = useState<"wait" | "up" | "down" | "auth">("wait");
  const [screen, setScreen] = useState<Screen>({ name: "home" });
  const [drawer, setDrawer] = useState(false);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [toast, setToast] = useState("");
  const [pending, setPending] = useState<Message | null>(null);
  const [thinking, setThinking] = useState("");
  const [draft, setDraft] = useState("");
  const [repricing, setRepricing] = useState(false);
  const [stockTab, setStockTab] = useState<StockTab>("parts");
  const [selected, setSelected] = useState(ymd(new Date()));
  const [month, setMonth] = useState(() => {
    const d = new Date();
    return new Date(d.getFullYear(), d.getMonth(), 1);
  });
  const conversationId = useRef<string>("");
  const today = data.today;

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

  useEffect(() => {
    refresh();
    const t = setInterval(() => document.visibilityState === "visible" && refresh(), 30000);
    const onFocus = () => refresh();
    window.addEventListener("focus", onFocus);
    return () => {
      clearInterval(t);
      window.removeEventListener("focus", onFocus);
    };
  }, [refresh]);

  // 구글 로그인 후 돌아왔을 때
  useEffect(() => {
    const p = new URLSearchParams(location.search);
    if (p.get("google") === "connected") {
      // 서버 컴퓨터 화면(/pc/)에서 연결을 시작했으면 그쪽으로 돌려보낸다
      const back = localStorage.getItem("jarvis.return");
      if (back) {
        localStorage.removeItem("jarvis.return");
        location.replace(back + "?google=connected");
        return;
      }
      setToast("구글 캘린더를 연결했어요 · 일정을 맞추는 중");
      setScreen({ name: "calendar" });
      p.delete("google");
      history.replaceState(null, "", location.pathname + (p.toString() ? `?${p}` : ""));
      setTimeout(() => refresh(), 4000);
    }
  }, [refresh]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 2300);
    return () => clearTimeout(t);
  }, [toast]);

  // 시간 알림: 앱이 열려 있는 동안 확인
  useEffect(() => {
    const check = () => {
      const now = new Date();
      const stamp = `${ymd(now)}T${pad(now.getHours())}:${pad(now.getMinutes())}`;
      let seen: string[] = [];
      try {
        seen = JSON.parse(localStorage.getItem(NOTIFIED) || "[]");
      } catch {
        /* ignore */
      }
      for (const t of data.tasks) {
        if (!t.reminder || t.done || t.archived || t.deleted_at || t.reminder > stamp) continue;
        const key = t.id + t.reminder;
        if (seen.includes(key)) continue;
        seen.push(key);
        setToast(`알림 · ${t.title}`);
        if ("Notification" in window && Notification.permission === "granted") new Notification("Jarvis", { body: t.title });
      }
      localStorage.setItem(NOTIFIED, JSON.stringify(seen.slice(-200)));
    };
    check();
    const t = setInterval(check, 30000);
    return () => clearInterval(t);
  }, [data.tasks]);

  const act: Act = async (fn, ok) => {
    try {
      await fn();
      await refresh();
      if (ok) setToast(ok);
      return true;
    } catch (e) {
      setToast(e instanceof Error ? e.message : "서버에 연결할 수 없어요.");
      return false;
    }
  };

  const go = (s: Screen) => {
    setDrawer(false);
    if (s.name === "stock" && s.tab) setStockTab(s.tab);
    setScreen(s);
    window.scrollTo(0, 0);
  };

  async function send(text: string) {
    text = text.trim();
    if (!text || thinking) return;
    if (server !== "up") {
      setToast("자비스 서버에 연결할 수 없어요.");
      return;
    }
    go({ name: "chat" });
    setDraft("");
    setPending({ id: "pending", role: "user", text });
    setThinking("생각 중");
    let saveTitle = "";
    try {
      await chat(text, conversationId.current, (event, d) => {
        if (event === "conversation") conversationId.current = d.id;
        else if (event === "status") setThinking(d.text || "생각 중");
        else if (event === "reply") {
          const s = (d.meta?.actions || []).find((a: ActionResult) => a.type === "save_conversation" && a.ok);
          if (s) saveTitle = s.text;
        } else if (event === "error") setToast(d.text || "요청을 처리하지 못했어요.");
      });
    } catch (e) {
      setToast(e instanceof Error ? e.message : "서버에 연결할 수 없어요.");
    } finally {
      await refresh();
      setThinking("");
      setPending(null);
      if (saveTitle) setSheet({ kind: "save", title: saveTitle });
    }
  }

  async function newConversation() {
    try {
      const c = await call<{ id: string }>("/conversations", "POST");
      conversationId.current = c.id;
      await refresh(c.id);
      go({ name: "chat" });
    } catch (e) {
      setToast(e instanceof Error ? e.message : "새 대화를 만들지 못했어요.");
    }
  }

  async function openConversation(id: string) {
    conversationId.current = id;
    await refresh(id);
    go({ name: "chat" });
  }

  const toggleTask = (t: Task) => act(() => call(`/tasks/${t.id}`, "PATCH", { done: !t.done }), !t.done && t.routine ? "다음 회차를 만들었어요." : undefined);
  const togglePaid = (d: Deposit) => act(() => call(`/deposits/${d.id}`, "PATCH", { paid: !d.paid_at }), d.paid_at ? "미입금으로 되돌렸어요." : "입금 완료로 체크했어요.");
  const openDay = (day: string) => {
    setSelected(day);
    const d = parse(day);
    setMonth(new Date(d.getFullYear(), d.getMonth(), 1));
    go({ name: "calendar" });
  };

  // 받아쓴 글자는 바로 보내지 않고 입력창에 넣는다(확인·수정 후 보내기). 브라우저 인식은 기존처럼 바로 보냄.
  const dictation = useDictation(
    (t) => (dictation.mode === "whisper" ? setDraft((d) => (d.trim() ? `${d.trim()} ${t}` : t)) : send(t)),
    (m) => setToast(m),
  );
  const clock = `${Math.floor(dictation.seconds / 60)}:${String(dictation.seconds % 60).padStart(2, "0")}`;

  const composer = (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        send(draft);
      }}
    >
      <input
        aria-label="메시지"
        placeholder={
          dictation.listening
            ? dictation.mode === "whisper"
              ? `듣고 있어요 ${clock} · 다시 누르면 끝`
              : "듣고 있어요…"
            : dictation.busy
              ? "받아쓰는 중…"
              : thinking
                ? "답변을 기다리는 중…"
                : "메시지"
        }
        value={dictation.listening && dictation.mode === "browser" ? dictation.interim : dictation.listening || dictation.busy ? "" : draft}
        readOnly={dictation.listening || dictation.busy}
        onChange={(e) => setDraft(e.target.value)}
        enterKeyHint="send"
      />
      {draft.trim() && !dictation.listening && !dictation.busy ? (
        <button className="composer-btn send" aria-label="보내기" disabled={!!thinking}>
          <Icon name="send" size={20} />
        </button>
      ) : (
        <button
          type="button"
          className={"composer-btn " + (dictation.listening ? "listening" : "") + (dictation.busy ? " busy" : "")}
          aria-label={dictation.listening ? "음성 입력 중지" : dictation.busy ? "받아쓰는 중" : "음성으로 말하기"}
          disabled={dictation.busy}
          onClick={dictation.toggle}
        >
          <Icon name={dictation.listening ? "stop" : "mic"} size={dictation.listening ? 16 : 24} />
        </button>
      )}
    </form>
  );

  const nav = (active: number) => (
    <nav className="tabbar" aria-label="주 메뉴">
      {(
        [
          ["home", "홈", { name: "home" }],
          ["calendar", "일정", { name: "calendar" }],
          ["box", "재고", { name: "stock" }],
          ["book", "입금", { name: "deposits" }],
        ] as const
      ).map(([icon, label, s], i) => (
        <button key={label} className={i === active ? "on" : ""} aria-current={i === active ? "page" : undefined} onClick={() => go(s as Screen)}>
          <Icon name={icon} />
          <span>{label}</span>
        </button>
      ))}
    </nav>
  );

  const taskList = (list: Task[]) => (
    <div className="list">
      {list.map((t) => (
        <div className={"row-check " + (t.done ? "done" : "")} key={t.id}>
          <button className="check" role="checkbox" aria-checked={t.done} aria-label={`${t.title} 완료`} onClick={() => toggleTask(t)} />
          <button className="row-label" onClick={() => setSheet({ kind: "task", id: t.id })}>
            {t.title}
            {taskDetail(t, today) && <small>{taskDetail(t, today)}</small>}
          </button>
        </div>
      ))}
      {!list.length && <p className="empty">등록된 할 일이 없어요.</p>}
    </div>
  );

  const eventRows = (list: CalEvent[], big = false) =>
    list.map((e) => (
      <button key={e.id} className={big ? "event big" : "event"} onClick={() => setSheet({ kind: "event", id: e.id })}>
        <time>{e.time || "종일"}</time>
        <span>
          {e.title}
          {big && e.place && <small>{e.place}</small>}
        </span>
      </button>
    ));

  const dayHasEvent = (day: string) => data.events.some((e) => e.date === day);
  const sheetTask = sheet?.kind === "task" ? data.tasks.find((t) => t.id === sheet.id) : undefined;

  let body: React.ReactNode;
  const s = screen;
  if (s.name === "home") {
    const now = parse(today);
    const monday = addDays(today, -((now.getDay() + 6) % 7));
    const week = Array.from({ length: 7 }, (_, i) => addDays(monday, i));
    const todays = data.events.filter((e) => e.date === today);
    const pendingQuotes = data.quotes.filter((q) => q.status === "pending");
    const lowParts = data.inventory.parts.filter((p) => !p.archived && p.status !== "ok").sort((a, b) => a.qty - b.qty);
    body = (
      <main className="screen has-nav has-composer">
        <header className="home-head">
          <h1>Jarvis</h1>
          <button className="icon-btn muted" aria-label="대화 기록 메뉴" onClick={() => setDrawer(true)}>
            <Icon name="menu" />
          </button>
        </header>
        <p className="sub">{longDate(today)}</p>
        <div className="week" role="group" aria-label="이번 주">
          {week.map((d, i) => (
            <button key={d} className={d === today ? "today" : ""} onClick={() => openDay(d)} aria-label={longDate(d)}>
              <span>{["월", "화", "수", "목", "금", "토", "일"][i]}</span>
              <b>{parse(d).getDate()}</b>
              <i className={dayHasEvent(d) ? "on" : ""} />
            </button>
          ))}
        </div>
        <section>
          <h2>오늘</h2>
          {todays.length ? eventRows(todays, true) : <p className="empty">오늘은 일정이 없어요.</p>}
        </section>
        {pendingQuotes.length > 0 && (
          <section>
            <h2>승인 대기</h2>
            {pendingQuotes.slice(0, 3).map((q) => (
              <button key={q.id} className="entry" onClick={() => go({ name: "quote", id: q.id })}>
                <span>
                  {q.title || `${q.customer} 견적`}
                  <small>{q.missing ? `단가 확인 필요 ${q.missing}개` : `${q.customer} · 부가세 포함`}</small>
                </span>
                <em>{q.missing ? "" : money(q.totals.total)}</em>
              </button>
            ))}
          </section>
        )}
        {lowParts.length > 0 && (
          <section>
            <div className="section-head">
              <h2>재고 부족</h2>
              <button className="link" onClick={() => go({ name: "stock", tab: "parts" })}>
                {lowParts.length > 3 ? `전체 ${lowParts.length}개 ›` : "재고 ›"}
              </button>
            </div>
            {lowParts.slice(0, 3).map((p) => (
              <PartRow key={p.id} p={p} onClick={() => go({ name: "part", id: p.id, from: { name: "home" } })} />
            ))}
          </section>
        )}
        <section>
          <div className="section-head">
            <h2>할 일</h2>
            <button className="link" onClick={() => setSheet({ kind: "archive" })}>
              보관함
            </button>
            <button className="icon-btn muted" aria-label="할 일 추가" onClick={() => setSheet({ kind: "taskAdd", due: null })}>
              <Icon name="plus" />
            </button>
          </div>
          {taskList(tasksFor(data.tasks, today, today))}
        </section>
        <div className="dock">
          {composer}
          {nav(0)}
        </div>
      </main>
    );
  } else if (s.name === "chat") {
    const conv = data.conversation;
    const messages = pending ? [...conv.messages, pending] : conv.messages;
    body = (
      <main className="screen chat has-composer">
        <header className="bar">
          <button className="icon-btn" aria-label="대화 기록 메뉴" onClick={() => setDrawer(true)}>
            <Icon name="menu" />
          </button>
          <h1>자비스</h1>
          <button
            className={"icon-btn " + (conv.saved ? "" : "muted")}
            aria-label={conv.saved ? "저장한 대화" : "대화 저장"}
            onClick={() => (conv.messages.length ? setSheet({ kind: "save", title: conv.saved ? conv.title : conv.messages[0].text.slice(0, 30) }) : setToast("대화를 시작한 후 저장하세요."))}
          >
            <Icon name="save" className={conv.saved ? "filled" : ""} />
          </button>
        </header>
        {!messages.length && !thinking ? (
          <p className="chat-empty">무엇을 도와드릴까요?</p>
        ) : (
          <ChatList
            messages={messages}
            thinking={thinking}
            data={data}
            onTask={toggleTask}
            onPaid={togglePaid}
            onDay={openDay}
            onQuote={(id) => go({ name: "quote", id })}
            onPart={(id) => go({ name: "part", id, from: { name: "chat" } })}
            onChoice={(t) => send(t)}
          />
        )}
        <div className="dock">{composer}</div>
      </main>
    );
  } else if (s.name === "deposits") {
    const open = data.deposits.filter((d) => !d.paid_at);
    body = (
      <main className="screen has-nav">
        <header className="title-head">
          <h1>입금</h1>
          <button className="icon-btn muted" aria-label="받을 입금 추가" onClick={() => setSheet({ kind: "depositAdd" })}>
            <Icon name="plus" />
          </button>
        </header>
        <p className="label">받을 금액</p>
        <p className="amount">{money(open.reduce((n, d) => n + (d.amount || 0), 0))}</p>
        <div className="right">
          <button className="link" onClick={() => go({ name: "ledger" })}>
            거래내역 ›
          </button>
        </div>
        <div className="list deposits">
          {open.map((d) => (
            <div className="row-check" key={d.id}>
              <button className="check" role="checkbox" aria-checked={false} aria-label={`${d.name} 입금 완료`} onClick={() => togglePaid(d)} />
              <button className="row-label" onClick={() => setSheet({ kind: "deposit", id: d.id })}>
                {d.name}
                <small>{[d.note, d.due && `${dot(d.due)} 예정`].filter(Boolean).join(" · ") || "예정일 미정"}</small>
              </button>
              <em>{money(d.amount)}</em>
            </div>
          ))}
          {!open.length && <p className="empty">받을 입금을 모두 확인했어요.</p>}
        </div>
        <div className="dock">{nav(3)}</div>
      </main>
    );
  } else if (s.name === "ledger") {
    body = <Ledger deposits={data.deposits} onBack={() => go({ name: "deposits" })} onOpen={(id) => setSheet({ kind: "deposit", id })} nav={nav(3)} />;
  } else if (s.name === "stock") {
    body = <StockScreen inv={data.inventory} today={today} tab={stockTab} setTab={setStockTab} go={go} act={act} toast={setToast} nav={nav(2)} />;
  } else if (s.name === "part") {
    body = (
      <PartScreen
        part={data.inventory.parts.find((p) => p.id === s.id)}
        inv={data.inventory}
        today={today}
        act={act}
        back={() => go(s.from || { name: "stock" })}
      />
    );
  } else if (s.name === "customer") {
    body = (
      <CustomerScreen
        c={data.inventory.customers.find((c) => c.id === s.id)}
        inv={data.inventory}
        today={today}
        act={act}
        toast={setToast}
        back={() => go({ name: "stock", tab: "customers" })}
      />
    );
  } else if (s.name === "calendar") {
    const first = month.getDay();
    const count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
    const dayEvents = data.events.filter((e) => e.date === selected);
    const shift = (n: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));
    body = (
      <main className="screen has-nav">
        <header className="title-head">
          <h1 className="big">
            {month.getFullYear() !== parse(today).getFullYear() && `${month.getFullYear()}년 `}
            {month.getMonth() + 1}월
          </h1>
          <div className="pair">
            <button className="icon-btn muted" aria-label="이전 달" onClick={() => shift(-1)}>
              <Icon name="back" />
            </button>
            <button className="icon-btn muted" aria-label="다음 달" onClick={() => shift(1)}>
              <Icon name="arrow" />
            </button>
          </div>
        </header>
        <div className="month">
          {WEEK.map((d) => (
            <span key={d} className="wd">
              {d}
            </span>
          ))}
          <hr />
          {Array.from({ length: first }, (_, i) => (
            <span key={"b" + i} />
          ))}
          {Array.from({ length: count }, (_, i) => {
            const day = `${month.getFullYear()}-${pad(month.getMonth() + 1)}-${pad(i + 1)}`;
            return (
              <button
                key={day}
                className={(day === today ? "today " : "") + (day === selected ? "sel" : "")}
                aria-label={longDate(day)}
                aria-pressed={day === selected}
                onClick={() => setSelected(day)}
              >
                {i + 1}
                <i className={dayHasEvent(day) ? "on" : ""} />
              </button>
            );
          })}
        </div>
        <section className="ruled">
          <div className="section-head">
            <h2 className="small">{longDate(selected)}</h2>
            <button className="icon-btn muted" aria-label="일정 추가" onClick={() => setSheet({ kind: "eventAdd", date: selected })}>
              <Icon name="plus" />
            </button>
          </div>
          {dayEvents.length ? eventRows(dayEvents) : <p className="empty">일정이 없어요.</p>}
          <button className={"sync-line" + (data.google.error || data.google.needs_reconnect ? " warn" : "")} onClick={() => setSheet({ kind: "google" })}>
            구글 캘린더 · {data.google.connected ? googleLabel(data.google) : "연결하기"}
          </button>
        </section>
        <section className="ruled">
          <div className="section-head">
            <h2 className="small">할 일</h2>
            <button className="link" onClick={() => setSheet({ kind: "archive" })}>
              보관함
            </button>
            <button className="icon-btn muted" aria-label="할 일 추가" onClick={() => setSheet({ kind: "taskAdd", due: selected === today ? null : selected })}>
              <Icon name="plus" />
            </button>
          </div>
          {taskList(tasksFor(data.tasks, selected, today))}
        </section>
        <div className="dock">{nav(1)}</div>
      </main>
    );
  } else if (s.name === "quotes") {
    body = (
      <main className="screen">
        <header className="bar left">
          <button className="icon-btn" aria-label="뒤로" onClick={() => go({ name: "home" })}>
            <Icon name="back" />
          </button>
          <h1>견적</h1>
        </header>
        <div className="list ledger">
          {data.quotes.map((q) => (
            <button key={q.id} className="ledger-row" onClick={() => go({ name: "quote", id: q.id })}>
              <span className="name">{q.title || `${q.customer} 견적`}</span>
              <span className="amt">{q.missing ? "—" : money(q.totals.total)}</span>
              <small>
                {q.customer} · {dot(q.created_at)}
              </small>
              <small className="state">{{ pending: q.missing ? "단가 확인" : "승인 대기", approved: "승인", rejected: "반려" }[q.status]}</small>
            </button>
          ))}
          {!data.quotes.length && <p className="empty">아직 견적이 없어요. 자비스에게 견적을 요청해 보세요.</p>}
        </div>
      </main>
    );
  } else {
    const q = data.quotes.find((x) => x.id === s.id);
    body = !q ? (
      <main className="screen">
        <header className="bar left">
          <button className="icon-btn" aria-label="뒤로" onClick={() => go({ name: "quotes" })}>
            <Icon name="back" />
          </button>
          <h1>견적</h1>
        </header>
        <p className="empty">견적을 찾을 수 없어요.</p>
      </main>
    ) : (
      <main className="screen">
        <header className="bar left">
          <button className="icon-btn" aria-label="뒤로" onClick={() => go({ name: "quotes" })}>
            <Icon name="back" />
          </button>
          <h1>견적</h1>
        </header>
        <h2 className="quote-title">{q.title || `${q.customer} 견적`}</h2>
        <p className="sub">
          {q.customer} · {q.code}
          {q.status !== "pending" && ` · ${q.status === "approved" ? "승인됨" : "반려됨"}`}
        </p>
        <div className="issuer-row">
          <span className="label">발행</span>
          <div className="chips" role="group" aria-label="발행 회사">
            {data.issuers.map((i) => (
              <button
                key={i.id}
                className={q.issuer === i.id ? "on" : ""}
                aria-pressed={q.issuer === i.id}
                onClick={() => q.issuer !== i.id && act(() => call(`/quotes/${q.id}`, "PATCH", { issuer: i.id }), `${i.name}로 바꿨어요.`)}
              >
                {i.name}
              </button>
            ))}
          </div>
        </div>
        <p className="source">
          견적일 {dot(q.created_at)} · 유효기간 {q.valid_days}일{q.reference ? ` · 참조 ${q.reference}` : ""}
        </p>
        <div className="list quote-lines">
          {q.lines.map((l) => (
            <button key={l.id} className="quote-line" onClick={() => setSheet({ kind: "pick", quoteId: q.id, lineId: l.id })} aria-label={`${l.name} 상품 바꾸기`}>
              <span className="name">{l.product_name || l.name}</span>
              <small className={l.unit_price == null ? "warn" : ""}>
                {l.unit_price == null ? `${l.qty}개 × ${l.flag || "단가 확인 필요"}` : `${l.qty}개 × ${money(l.unit_price)}`}
              </small>
              <span className="amt">{l.amount == null ? "—" : money(l.amount)}</span>
              {l.unit_price != null && l.warn && <small className="warn full">{l.warn}</small>}
              {l.kind_label && l.unit_price != null && !l.warn && !l.stock && <small className="full">{l.kind_label}</small>}
              {l.stock && (
                <small className={"full" + (l.stock.qty < l.qty ? " warn" : "")}>
                  보유 재고 {l.stock.qty}개{l.stock.qty < l.qty ? ` · ${l.qty - l.stock.qty}개 부족` : ""}
                </small>
              )}
            </button>
          ))}
        </div>
        {q.labor.map((l) => (
          <div key={l.name} className="quote-line labor">
            <span className="name">{l.name}</span>
            <small>
              {l.qty}대 × {money(l.unit_price)} · 쿨러 수량대로 자동
            </small>
            <span className="amt">{money(l.amount)}</span>
          </div>
        ))}
        <p className="source">
          {Array.from(new Set(q.lines.map((l) => l.source).filter(Boolean))).join(", ") || "단가 미입력"}
          {Number(q.margin_pct) ? ` · 마진 ${Number(q.margin_pct)}%` : ""}
          {q.shipping ? ` · 배송비 ${money(q.shipping)}` : ""} · 품목 {q.lines.length + (q.shipping ? 1 : 0)}줄
          <br />
          품목을 누르면 컴퓨존 상품을 바꿀 수 있어요 ·{" "}
          <button
            className="inline-link"
            disabled={repricing}
            onClick={async () => {
              setRepricing(true);
              await act(() => call(`/quotes/${q.id}/reprice`, "POST"), "컴퓨존 가격을 다시 확인했어요.");
              setRepricing(false);
            }}
          >
            {repricing ? "확인 중…" : "가격 다시 조회"}
          </button>
        </p>
        <p className="label vat">부가세 포함{q.missing ? " · 확인된 품목만" : ""}</p>
        <p className="amount big">{money(q.totals.total)}</p>
        <div className="quote-actions">
          {q.compat.map((c) => (
            <p key={c} className="approve-note">
              호환 확인 · {c}
            </p>
          ))}
          {q.ready && q.lines.some((l) => l.warn) && q.status !== "approved" && (
            <p className="approve-note">경고 {q.lines.filter((l) => l.warn).length}개를 확인하고 승인하세요.</p>
          )}
          {q.status === "approved" ? (
            <button className="btn-primary" onClick={() => downloadXlsx(q).then(() => setToast("견적서를 받았어요."), (e) => setToast(e.message))}>
              견적서 받기 (엑셀)
            </button>
          ) : (
            <button
              className="btn-primary"
              disabled={!q.ready}
              onClick={() => act(() => call(`/quotes/${q.id}/approve`, "POST"), "견적을 승인했어요.")}
            >
              {q.ready ? "승인" : q.missing ? `단가 확인 필요 ${q.missing}개` : q.problems[0] || "승인할 수 없어요"}
            </button>
          )}
          <button className="btn-text" onClick={() => setSheet({ kind: "quoteEdit", id: q.id })}>
            수정
          </button>
        </div>
      </main>
    );
  }

  return (
    <div className="phone">
      {server === "auth" && (
        <div className="banner" role="alert">
          접속 토큰이 필요해요 · 주소 끝에 <code>?token=토큰</code>을 붙여 열어 주세요
        </div>
      )}
      {server === "down" && (
        <div className="banner" role="alert">
          자비스 서버에 연결할 수 없어요 · <code>./dev.sh</code>
        </div>
      )}
      {body}
      {drawer && (
        <Drawer
          saved={data.saved}
          onClose={() => setDrawer(false)}
          go={go}
          onOpen={openConversation}
          onNew={newConversation}
          google={googleLabel(data.google)}
          onGoogle={() => {
            setDrawer(false);
            setSheet({ kind: "google" });
          }}
        />
      )}
      {sheet?.kind === "google" && <GoogleSheet g={data.google} act={act} onClose={() => setSheet(null)} />}
      {sheet?.kind === "save" && (
        <SaveSheet
          initial={sheet.title}
          saved={data.conversation.saved}
          onClose={() => setSheet(null)}
          onSave={async (title) => (await act(() => call(`/conversations/${data.conversation.id}`, "PATCH", { title, saved: true }), "대화 기록에 저장했어요.")) && setSheet(null)}
          onUnsave={async () => (await act(() => call(`/conversations/${data.conversation.id}`, "PATCH", { saved: false }), "기록에서 뺐어요.")) && setSheet(null)}
        />
      )}
      {sheet?.kind === "task" && sheetTask && <TaskSheet key={sheetTask.id} task={sheetTask} today={today} act={act} onClose={() => setSheet(null)} />}
      {sheet?.kind === "taskAdd" && <TaskForm due={sheet.due} act={act} onClose={() => setSheet(null)} />}
      {sheet?.kind === "archive" && <ArchiveSheet tasks={data.tasks} act={act} onClose={() => setSheet(null)} />}
      {sheet?.kind === "depositAdd" && <DepositForm today={today} act={act} onClose={() => setSheet(null)} />}
      {sheet?.kind === "deposit" &&
        (() => {
          const d = data.deposits.find((x) => x.id === sheet.id);
          return d ? <DepositSheet d={d} act={act} onClose={() => setSheet(null)} /> : null;
        })()}
      {sheet?.kind === "eventAdd" && <EventForm date={sheet.date} events={data.events} google={data.google.connected} act={act} onClose={() => setSheet(null)} />}
      {sheet?.kind === "event" &&
        (() => {
          const e = data.events.find((x) => x.id === sheet.id);
          return e ? <EventSheet e={e} act={act} onClose={() => setSheet(null)} /> : null;
        })()}
      {sheet?.kind === "quoteEdit" &&
        (() => {
          const q = data.quotes.find((x) => x.id === sheet.id);
          return q ? <QuoteEditSheet q={q} act={act} onClose={() => setSheet(null)} /> : null;
        })()}
      {sheet?.kind === "pick" &&
        (() => {
          const q = data.quotes.find((x) => x.id === sheet.quoteId);
          const l = q?.lines.find((x) => x.id === sheet.lineId);
          return q && l ? <ProductPicker q={q} line={l} act={act} onClose={() => setSheet(null)} /> : null;
        })()}
      {toast && (
        <div className="toast" role="status">
          {toast}
        </div>
      )}
    </div>
  );
}

function ChatList({
  messages,
  thinking,
  data,
  onTask,
  onPaid,
  onDay,
  onQuote,
  onPart,
  onChoice,
}: {
  messages: Message[];
  thinking: string;
  data: State;
  onTask: (t: Task) => void;
  onPaid: (d: Deposit) => void;
  onDay: (day: string) => void;
  onQuote: (id: string) => void;
  onPart: (id: string) => void;
  onChoice: (text: string) => void;
}) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, thinking]);

  const actionRow = (a: ActionResult, key: number) => {
    if (a.type === "save_conversation") return null;
    if (!a.ok)
      return (
        <p key={key} className="act-fail">
          {a.text}
        </p>
      );
    if ((a.type === "add_task" || a.type === "complete_task") && a.id) {
      const t = data.tasks.find((x) => x.id === a.id);
      if (t)
        return (
          <div key={key} className={"row-check " + (t.done ? "done" : "")}>
            <button className="check" role="checkbox" aria-checked={t.done} aria-label={`${t.title} 완료`} onClick={() => onTask(t)} />
            <span>{t.title}</span>
          </div>
        );
    }
    if ((a.type === "add_deposit" || a.type === "mark_deposit_paid") && a.id) {
      const d = data.deposits.find((x) => x.id === a.id);
      if (d)
        return (
          <div key={key} className={"row-check " + (d.paid_at ? "done" : "")}>
            <button className="check" role="checkbox" aria-checked={!!d.paid_at} aria-label={`${d.name} 입금 완료`} onClick={() => onPaid(d)} />
            <span>{a.text}</span>
          </div>
        );
    }
    if (a.type === "add_event" && a.id) {
      const e = data.events.find((x) => x.id === a.id);
      if (e)
        return (
          <button key={key} className="act-link" onClick={() => onDay(e.date)}>
            <Icon name="calendar" size={20} />
            <span>
              {e.title}
              <small>
                {longDate(e.date)} {e.time || "종일"}
              </small>
            </span>
          </button>
        );
    }
    if (a.type === "price_check" && a.items?.length)
      return (
        <div key={key} className="price-check">
          {a.items.map((it, i) => (
            <a key={i} className="price-row" href={it.url} target="_blank" rel="noreferrer">
              <span>{it.name}</span>
              <em>
                {money(it.price)}
                {!it.in_stock && <small className="warn">품절</small>}
              </em>
            </a>
          ))}
          <p className="source">
            컴퓨존 · {dot(a.fetched_at || "")} {(a.fetched_at || "").slice(11, 16)} 기준 · 첫 줄이 가장 잘 맞는 상품
          </p>
        </div>
      );
    if (a.type.startsWith("stock_") && a.id) {
      const p = data.inventory.parts.find((x) => x.id === a.id);
      if (p)
        return (
          <button key={key} className="act-link" onClick={() => onPart(p.id)}>
            <Icon name="box" size={20} />
            <span>
              {a.text}
              <small className={p.status !== "ok" ? "warn" : ""}>
                지금 재고 {p.qty}개 · 목표 {p.target}개{p.status !== "ok" ? " · 부족" : ""}
              </small>
            </span>
          </button>
        );
    }
    const quote = a.type === "create_quote" || a.type === "update_quote" ? data.quotes.find((q) => q.id === a.id) : undefined;
    if (quote)
      return (
        <button key={key} className="act-link" onClick={() => onQuote(quote.id)}>
          <Icon name="doc" size={20} />
          <span>
            {quote.title || `${quote.customer} 견적`} · {quote.missing ? `단가 확인 필요 ${quote.missing}개` : money(quote.totals.total)}
            <small>{{ pending: "눌러서 확인하고 승인", approved: "승인됨 · 엑셀 받기 가능", rejected: "반려됨" }[quote.status]}</small>
          </span>
        </button>
      );
    return (
      <p key={key} className="act-plain">
        {a.text}
      </p>
    );
  };

  return (
    <div className="messages" aria-live="polite">
      {messages.map((m) =>
        m.role === "user" ? (
          <p key={m.id} className="bubble">
            {m.text}
          </p>
        ) : (
          <div key={m.id} className={"answer " + (m.meta?.error ? "error" : "")}>
            <p>{m.text}</p>
            {!!m.meta?.actions?.filter((a) => a.type !== "save_conversation").length && <div className="acts">{m.meta.actions.map(actionRow)}</div>}
            {!!m.meta?.choices?.length && m === messages[messages.length - 1] && !thinking && (
              <div className="chips choice-chips" role="group" aria-label="빠른 답">
                {m.meta.choices.map((c) => (
                  <button key={c} onClick={() => onChoice(c)}>
                    {c}
                  </button>
                ))}
              </div>
            )}
          </div>
        ),
      )}
      {thinking && (
        <div className="answer thinking" aria-label={thinking}>
          <i />
          <i />
          <i />
        </div>
      )}
      <div ref={end} />
    </div>
  );
}

function Ledger({ deposits, onBack, onOpen, nav }: { deposits: Deposit[]; onBack: () => void; onOpen: (id: string) => void; nav: React.ReactNode }) {
  const [filter, setFilter] = useState<"전체" | "미입금" | "입금 완료">("전체");
  const list = deposits
    .filter((d) => filter === "전체" || (filter === "미입금" ? !d.paid_at : !!d.paid_at))
    .sort((a, b) => ((b.paid_at || b.due || b.created_at) > (a.paid_at || a.due || a.created_at) ? 1 : -1));
  const groups: [string, Deposit[]][] = [];
  for (const d of list) {
    const key = (d.paid_at || d.due || d.created_at).slice(0, 7);
    const g = groups.find(([k]) => k === key);
    g ? g[1].push(d) : groups.push([key, [d]]);
  }
  return (
    <main className="screen has-nav">
      <header className="bar left">
        <button className="icon-btn" aria-label="뒤로" onClick={onBack}>
          <Icon name="back" />
        </button>
        <h1>거래내역</h1>
      </header>
      <div className="tabs" role="tablist">
        {(["전체", "미입금", "입금 완료"] as const).map((f) => (
          <button key={f} role="tab" aria-selected={filter === f} className={filter === f ? "on" : ""} onClick={() => setFilter(f)}>
            {f}
          </button>
        ))}
      </div>
      {groups.map(([month, items]) => (
        <section key={month} className="list ledger">
          <p className="label">{`${month.slice(0, 4)}년 ${Number(month.slice(5))}월`}</p>
          {items.map((d) => (
            <button key={d.id} className="ledger-row" onClick={() => onOpen(d.id)}>
              <span className="name">{d.name}</span>
              <span className="amt">{money(d.amount)}</span>
              <small>{[d.note, d.paid_at ? `${dot(d.paid_at)} 입금` : d.due ? `${dot(d.due)} 예정` : ""].filter(Boolean).join(" · ")}</small>
              <small className="state">{d.paid_at ? "입금 완료" : "미입금"}</small>
            </button>
          ))}
        </section>
      ))}
      {!list.length && <p className="empty">내역이 없어요.</p>}
      <div className="dock">{nav}</div>
    </main>
  );
}

function Drawer({
  saved,
  onClose,
  go,
  onOpen,
  onNew,
  google,
  onGoogle,
}: {
  google: string;
  onGoogle: () => void;
  saved: State["saved"];
  onClose: () => void;
  go: (s: Screen) => void;
  onOpen: (id: string) => void;
  onNew: () => void;
}) {
  const [query, setQuery] = useState("");
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const found = saved.filter((c) => !query.trim() || c.title.includes(query.trim()) || c.preview.includes(query.trim()));
  return (
    <div className="drawer" role="dialog" aria-modal="true" aria-label="대화 기록 메뉴">
      <header className="drawer-head">
        <button className="icon-btn muted" aria-label="메뉴 닫기" onClick={onClose}>
          <Icon name="menu" />
        </button>
        <h1>Jarvis</h1>
      </header>
      <nav className="drawer-nav">
        <button onClick={() => go({ name: "home" })}>
          <Icon name="home" />홈
        </button>
        <button onClick={() => go({ name: "calendar" })}>
          <Icon name="calendar" />
          일정
        </button>
        <button onClick={() => go({ name: "deposits" })}>
          <Icon name="book" />
          입금
        </button>
        <button onClick={() => go({ name: "quotes" })}>
          <Icon name="doc" />
          견적
        </button>
        <button onClick={() => go({ name: "stock" })}>
          <Icon name="box" />
          재고
        </button>
        <button onClick={onGoogle}>
          <Icon name="calendar" />
          <span className="nav-sub">
            구글 캘린더
            <small>{google}</small>
          </span>
        </button>
      </nav>
      <input className="search" placeholder="대화 검색" aria-label="대화 검색" value={query} onChange={(e) => setQuery(e.target.value)} />
      <p className="label">저장한 대화</p>
      <div className="saved">
        {found.map((c) => (
          <button key={c.id} onClick={() => onOpen(c.id)}>
            {c.title}
          </button>
        ))}
        {!found.length && <p className="empty">{query ? "검색 결과가 없어요." : "저장한 대화가 없어요."}</p>}
      </div>
      <button className="btn-card" onClick={onNew}>
        새 대화
      </button>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
