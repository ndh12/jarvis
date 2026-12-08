import React, { useEffect, useRef, useState } from "react";
import { call, type CalEvent, type GoogleStatus, type Deposit, type PriceSearch, type Quote, type QuoteLine, type Task } from "./api";
import { SettingIcon, type SettingIconName } from "./icons";
import { addDays, dot, longDate, money, ROUTINE } from "./util";

export type Act = (fn: () => Promise<unknown>, ok?: string) => Promise<boolean>;

export function Sheet({
  title,
  onClose,
  tone = "base",
  children,
}: {
  title: string;
  onClose: () => void;
  tone?: "base" | "task";
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const first = ref.current?.querySelector<HTMLElement>("input, textarea, select, button:not(.sheet-x)");
    first?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      prev?.focus?.();
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="scrim" onClick={onClose}>
      <div
        ref={ref}
        className={"sheet " + tone}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(e) => e.stopPropagation()}
      >
        <i className="handle" />
        <div className="sheet-head">
          <h2>{title}</h2>
          {tone === "task" && (
            <button className="sheet-x" aria-label="닫기" onClick={onClose}>
              <SettingIcon name="close" size={22} />
            </button>
          )}
        </div>
        {children}
      </div>
    </div>
  );
}

function FormButtons({ onCancel, label = "저장", disabled }: { onCancel: () => void; label?: string; disabled?: boolean }) {
  return (
    <>
      <button className="btn-primary" type="submit" disabled={disabled}>
        {label}
      </button>
      <button className="btn-text" type="button" onClick={onCancel}>
        취소
      </button>
    </>
  );
}

// ---------- 대화 저장 ----------

export function SaveSheet({
  initial,
  saved,
  onSave,
  onUnsave,
  onClose,
}: {
  initial: string;
  saved: boolean;
  onSave: (title: string) => void;
  onUnsave: () => void;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(initial);
  return (
    <Sheet title="대화 저장" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSave(title.trim() || "새 대화");
        }}
      >
        <label className="field">
          <span>제목</span>
          <input value={title} maxLength={60} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <button className="btn-primary" type="submit">
          저장
        </button>
        {saved ? (
          <button className="btn-text danger" type="button" onClick={onUnsave}>
            기록에서 빼기
          </button>
        ) : (
          <button className="btn-text" type="button" onClick={onClose}>
            취소
          </button>
        )}
      </form>
    </Sheet>
  );
}

// ---------- 할 일 ----------

export function TaskForm({
  task,
  due,
  act,
  onClose,
}: {
  task?: Task;
  due?: string | null;
  act: Act;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(task?.title || "");
  return (
    <Sheet title={task ? "할 일 수정" : "할 일 추가"} onClose={onClose}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const ok = await act(
            () => (task ? call(`/tasks/${task.id}`, "PATCH", { title: title.trim() }) : call("/tasks", "POST", { title: title.trim(), due: due || null })),
            task ? "수정했어요." : "할 일을 추가했어요.",
          );
          if (ok) onClose();
        }}
      >
        <label className="field">
          <span>내용{!task && due ? ` · ${longDate(due)}` : ""}</span>
          <input value={title} maxLength={120} required onChange={(e) => setTitle(e.target.value)} />
        </label>
        <FormButtons onCancel={onClose} disabled={!title.trim()} />
      </form>
    </Sheet>
  );
}

const ACTIONS: [SettingIconName, string, string][] = [
  ["tomorrow", "내일 하기", "#6B68F5"],
  ["reschedule", "다른 날 하기", "#6B68F5"],
  ["archive", "보관함으로 이동", "#6B68F5"],
  ["routine", "루틴 등록하기", "#6B68F5"],
  ["clock", "시간 알림", "#E459DE"],
  ["timer", "타이머 열기", "#E459DE"],
  ["subtasks", "하위 할 일", "#38A38F"],
  ["memo", "메모", "#F5CD35"],
  ["info", "정보 보기", "#3A3A3C"],
];

type TaskMode = "menu" | "reschedule" | "routine" | "clock" | "timer" | "subtasks" | "memo" | "info" | "edit" | "delete";

export function TaskSheet({ task, today, act, onClose }: { task: Task; today: string; act: Act; onClose: () => void }) {
  const [mode, setMode] = useState<TaskMode>("menu");
  const patch = async (fields: Record<string, unknown>, ok: string, close = true) => {
    const done = await act(() => call(`/tasks/${task.id}`, "PATCH", fields), ok);
    if (done && close) onClose();
    return done;
  };
  const back = () => setMode("menu");

  if (mode === "edit") return <TaskForm task={task} act={act} onClose={onClose} />;
  if (mode === "reschedule")
    return (
      <ValueSheet
        title="다른 날 하기"
        type="date"
        initial={task.due || today}
        onCancel={back}
        onSave={(v) => patch({ due: v || null }, v ? `${longDate(v)}로 옮겼어요.` : "날짜를 지웠어요.")}
        clearLabel={task.due ? "날짜 지우기" : undefined}
      />
    );
  if (mode === "clock")
    return (
      <ValueSheet
        title="시간 알림"
        type="datetime-local"
        initial={task.reminder || `${task.due || today}T09:00`}
        hint="앱이 열려 있을 때 알림을 띄워요. 휴대폰 푸시는 서버 이전 후 연결합니다."
        onCancel={back}
        onSave={(v) => {
          if (v && "Notification" in window && Notification.permission === "default") Notification.requestPermission();
          return patch({ reminder: v || null }, v ? "알림을 설정했어요." : "알림을 지웠어요.");
        }}
        clearLabel={task.reminder ? "알림 지우기" : undefined}
      />
    );
  if (mode === "memo")
    return <ValueSheet title="메모" type="textarea" initial={task.note || ""} onCancel={back} onSave={(v) => patch({ note: v }, "메모를 저장했어요.")} />;
  if (mode === "routine")
    return (
      <Sheet title="루틴 등록" onClose={back}>
        <div className="choice-list">
          {(["", "daily", "weekdays", "weekly"] as const).map((r) => (
            <button
              key={r}
              className={"choice " + ((task.routine || "") === r ? "on" : "")}
              onClick={() => patch({ routine: r, ...(r && !task.due ? { due: today } : {}) }, r ? `${ROUTINE[r]} 반복으로 등록했어요.` : "반복을 해제했어요.")}
            >
              {r ? ROUTINE[r] : "반복 없음"}
            </button>
          ))}
        </div>
        <p className="hint">완료로 체크하면 다음 회차가 자동으로 만들어져요.</p>
        <button className="btn-text" onClick={back}>
          취소
        </button>
      </Sheet>
    );
  if (mode === "subtasks") return <SubtaskSheet task={task} act={act} onClose={back} />;
  if (mode === "timer") return <TimerSheet title={task.title} onClose={back} />;
  if (mode === "info")
    return (
      <Sheet title="할 일 정보" onClose={back}>
        <dl className="info">
          <dt>내용</dt>
          <dd>{task.title}</dd>
          <dt>등록일</dt>
          <dd>{dot(task.created_at)}</dd>
          <dt>상태</dt>
          <dd>{task.done ? "완료" : "진행 중"}</dd>
          <dt>날짜</dt>
          <dd>{task.due ? longDate(task.due) : "미지정"}</dd>
          {task.routine && (
            <>
              <dt>반복</dt>
              <dd>{ROUTINE[task.routine]}</dd>
            </>
          )}
          {task.reminder && (
            <>
              <dt>알림</dt>
              <dd>{task.reminder.replace("T", " ")}</dd>
            </>
          )}
          {task.note && (
            <>
              <dt>메모</dt>
              <dd className="pre">{task.note}</dd>
            </>
          )}
        </dl>
        <button className="btn-text" onClick={back}>
          닫기
        </button>
      </Sheet>
    );
  if (mode === "delete")
    return (
      <Sheet title="할 일을 삭제할까요?" onClose={back}>
        <p className="hint">{task.title} · 보관함에서 복원할 수 있어요.</p>
        <button className="btn-primary danger" onClick={() => patch({ deleted: true }, "삭제했어요. 보관함에서 복원할 수 있어요.")}>
          삭제
        </button>
        <button className="btn-text" onClick={back}>
          취소
        </button>
      </Sheet>
    );

  const run: Record<string, () => void> = {
    tomorrow: () => patch({ due: addDays(today, 1) }, "내일 할 일로 옮겼어요."),
    reschedule: () => setMode("reschedule"),
    archive: () => patch({ archived: true }, "보관함으로 이동했어요."),
    routine: () => setMode("routine"),
    clock: () => setMode("clock"),
    timer: () => setMode("timer"),
    subtasks: () => setMode("subtasks"),
    memo: () => setMode("memo"),
    info: () => setMode("info"),
  };
  return (
    <Sheet title={task.title} onClose={onClose} tone="task">
      <div className="action-grid">
        {ACTIONS.map(([icon, label, color]) => (
          <button key={icon} onClick={run[icon]}>
            <span className="dot" style={{ background: color }}>
              <SettingIcon name={icon} />
            </span>
            {label}
          </button>
        ))}
      </div>
      <div className="sheet-pair">
        <button onClick={() => setMode("edit")}>수정하기</button>
        <button className="danger" onClick={() => setMode("delete")}>
          삭제하기
        </button>
      </div>
    </Sheet>
  );
}

function ValueSheet({
  title,
  type,
  initial,
  hint,
  clearLabel,
  onSave,
  onCancel,
}: {
  title: string;
  type: "date" | "datetime-local" | "textarea";
  initial: string;
  hint?: string;
  clearLabel?: string;
  onSave: (v: string) => unknown;
  onCancel: () => void;
}) {
  const [v, setV] = useState(initial);
  return (
    <Sheet title={title} onClose={onCancel}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSave(v);
        }}
      >
        <label className="field">
          <span>{title}</span>
          {type === "textarea" ? (
            <textarea value={v} maxLength={4000} rows={5} onChange={(e) => setV(e.target.value)} />
          ) : (
            <input type={type} value={v} required onChange={(e) => setV(e.target.value)} />
          )}
        </label>
        {hint && <p className="hint">{hint}</p>}
        <FormButtons onCancel={onCancel} />
        {clearLabel && (
          <button className="btn-text danger" type="button" onClick={() => onSave("")}>
            {clearLabel}
          </button>
        )}
      </form>
    </Sheet>
  );
}

function SubtaskSheet({ task, act, onClose }: { task: Task; act: Act; onClose: () => void }) {
  const [text, setText] = useState("");
  const save = (subtasks: Task["subtasks"]) => act(() => call(`/tasks/${task.id}`, "PATCH", { subtasks }));
  return (
    <Sheet title="하위 할 일" onClose={onClose}>
      <div className="sub-list">
        {task.subtasks.map((s, i) => (
          <div className={"row-check " + (s.done ? "done" : "")} key={i}>
            <button
              className="check"
              role="checkbox"
              aria-checked={s.done}
              aria-label={`${s.title} 완료`}
              onClick={() => save(task.subtasks.map((x, j) => (j === i ? { ...x, done: !x.done } : x)))}
            />
            <span>{s.title}</span>
            <button className="row-x" aria-label={`${s.title} 삭제`} onClick={() => save(task.subtasks.filter((_, j) => j !== i))}>
              <SettingIcon name="close" size={16} />
            </button>
          </div>
        ))}
        {!task.subtasks.length && <p className="hint">아직 하위 할 일이 없어요.</p>}
      </div>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (!text.trim()) return;
          if (await save([...task.subtasks, { title: text.trim(), done: false }])) setText("");
        }}
      >
        <label className="field">
          <span>추가할 내용</span>
          <input value={text} maxLength={120} onChange={(e) => setText(e.target.value)} />
        </label>
        <button className="btn-primary" type="submit" disabled={!text.trim()}>
          추가
        </button>
        <button className="btn-text" type="button" onClick={onClose}>
          닫기
        </button>
      </form>
    </Sheet>
  );
}

function TimerSheet({ title, onClose }: { title: string; onClose: () => void }) {
  const [minutes, setMinutes] = useState(25);
  const [end, setEnd] = useState<number | null>(null);
  const [left, setLeft] = useState(25 * 60);
  useEffect(() => {
    if (!end) return;
    const t = setInterval(() => {
      const s = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      setLeft(s);
      if (s === 0) {
        setEnd(null);
        if ("Notification" in window && Notification.permission === "granted") new Notification("타이머 종료", { body: title });
      }
    }, 250);
    return () => clearInterval(t);
  }, [end, title]);
  return (
    <Sheet title="집중 타이머" onClose={onClose}>
      <div className="timer">{`${String(Math.floor(left / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")}`}</div>
      {!end && (
        <div className="choice-list row">
          {[15, 25, 50].map((m) => (
            <button
              key={m}
              className={"choice " + (minutes === m ? "on" : "")}
              onClick={() => {
                setMinutes(m);
                setLeft(m * 60);
              }}
            >
              {m}분
            </button>
          ))}
        </div>
      )}
      <button className="btn-primary" onClick={() => (end ? (setEnd(null), undefined) : setEnd(Date.now() + left * 1000))}>
        {end ? "일시정지" : left === 0 ? "끝났어요" : "시작"}
      </button>
      <button
        className="btn-text"
        onClick={() => {
          setEnd(null);
          setLeft(minutes * 60);
        }}
      >
        초기화
      </button>
    </Sheet>
  );
}

export function ArchiveSheet({ tasks, act, onClose }: { tasks: Task[]; act: Act; onClose: () => void }) {
  const items = tasks.filter((t) => t.archived || t.deleted_at);
  return (
    <Sheet title="보관함" onClose={onClose}>
      <div className="sub-list">
        {items.map((t) => (
          <div className="row-entry" key={t.id}>
            <span>
              {t.title}
              <small>{t.deleted_at ? "삭제됨" : "보관됨"}</small>
            </span>
            <button onClick={() => act(() => call(`/tasks/${t.id}`, "PATCH", { archived: false, deleted: false }), "복원했어요.")}>복원</button>
            <button className="danger" onClick={() => act(() => call(`/tasks/${t.id}`, "DELETE"), "완전히 삭제했어요.")}>
              삭제
            </button>
          </div>
        ))}
        {!items.length && <p className="hint">보관한 할 일이 없어요.</p>}
      </div>
      <button className="btn-text" onClick={onClose}>
        닫기
      </button>
    </Sheet>
  );
}

// ---------- 입금 ----------

export function DepositForm({ act, onClose, today }: { act: Act; onClose: () => void; today: string }) {
  const [f, setF] = useState({ name: "", note: "", amount: "", due: addDays(today, 7) });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Sheet title="받을 입금 추가" onClose={onClose}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const amount = parseInt(f.amount.replace(/[^\d]/g, ""));
          const ok = await act(
            () => call("/deposits", "POST", { name: f.name.trim(), note: f.note.trim(), amount: amount > 0 ? amount : null, due: f.due || null }),
            "입금 체크리스트에 추가했어요.",
          );
          if (ok) onClose();
        }}
      >
        <label className="field">
          <span>거래처</span>
          <input value={f.name} required maxLength={30} autoComplete="off" onChange={set("name")} />
        </label>
        <label className="field">
          <span>내용</span>
          <input value={f.note} maxLength={60} placeholder="예: PC 납품" onChange={set("note")} />
        </label>
        <div className="field-row">
          <label className="field">
            <span>금액</span>
            <input value={f.amount} inputMode="numeric" placeholder="원" onChange={set("amount")} />
          </label>
          <label className="field">
            <span>예정일</span>
            <input type="date" value={f.due} onChange={set("due")} />
          </label>
        </div>
        <FormButtons onCancel={onClose} disabled={!f.name.trim()} />
      </form>
    </Sheet>
  );
}

export function DepositSheet({ d, act, onClose }: { d: Deposit; act: Act; onClose: () => void }) {
  return (
    <Sheet title={d.name} onClose={onClose}>
      <dl className="info">
        <dt>내용</dt>
        <dd>{d.note || "—"}</dd>
        <dt>금액</dt>
        <dd>{money(d.amount)}</dd>
        <dt>예정일</dt>
        <dd>{d.due ? longDate(d.due) : "미정"}</dd>
        <dt>상태</dt>
        <dd>{d.paid_at ? `입금 완료 · ${dot(d.paid_at)}` : "미입금"}</dd>
      </dl>
      <button
        className="btn-primary"
        onClick={async () => (await act(() => call(`/deposits/${d.id}`, "PATCH", { paid: !d.paid_at }), d.paid_at ? "미입금으로 되돌렸어요." : "입금 완료로 체크했어요.")) && onClose()}
      >
        {d.paid_at ? "미입금으로 되돌리기" : "입금 완료로 체크"}
      </button>
      <button className="btn-text danger" onClick={async () => (await act(() => call(`/deposits/${d.id}`, "DELETE"), "삭제했어요.")) && onClose()}>
        삭제
      </button>
    </Sheet>
  );
}

// ---------- 일정 ----------

/** 같은 날 시작 시각이 1시간 안쪽인 일정 (서버 store.overlaps와 같은 규칙) */
export function clashes(events: CalEvent[], date: string, time: string) {
  const mins = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
  if (!time) return [];
  return events.filter((e) => e.date === date && e.time && Math.abs(mins(e.time) - mins(time)) < 60);
}

export function EventForm({ date, events, google, act, onClose }: { date: string; events: CalEvent[]; google: boolean; act: Act; onClose: () => void }) {
  const [f, setF] = useState({ time: "14:00", title: "", place: "" });
  const clash = clashes(events, date, f.time);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Sheet title="일정 추가" onClose={onClose}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const ok = await act(
            () => call("/events", "POST", { date, time: f.time, title: f.title.trim(), place: f.place.trim() || null }),
            google ? "일정을 등록했어요 · 구글 캘린더에도 올려요." : "일정을 등록했어요.",
          );
          if (ok) onClose();
        }}
      >
        <p className="hint top">{longDate(date)}</p>
        <label className="field">
          <span>일정</span>
          <input value={f.title} required maxLength={200} onChange={set("title")} />
        </label>
        <div className="field-row">
          <label className="field">
            <span>시간</span>
            <input type="time" value={f.time} required onChange={set("time")} />
          </label>
          <label className="field">
            <span>장소</span>
            <input value={f.place} maxLength={100} onChange={set("place")} />
          </label>
        </div>
        {clash.length > 0 && (
          <p className="hint warn">
            {clash.map((e) => `${e.time} ${e.title}`).join(", ")} 일정과 겹쳐요.
          </p>
        )}
        <FormButtons onCancel={onClose} disabled={!f.title.trim()} />
      </form>
    </Sheet>
  );
}

export function EventSheet({ e, act, onClose }: { e: CalEvent; act: Act; onClose: () => void }) {
  return (
    <Sheet title={e.title} onClose={onClose}>
      <dl className="info">
        <dt>날짜</dt>
        <dd>{longDate(e.date)}</dd>
        <dt>시간</dt>
        <dd>{e.time || "종일"}</dd>
        {e.place && (
          <>
            <dt>장소</dt>
            <dd>{e.place}</dd>
          </>
        )}
        {e.origin === "google" && (
          <>
            <dt>출처</dt>
            <dd>구글 캘린더</dd>
          </>
        )}
      </dl>
      <button
        className="btn-primary danger"
        onClick={async () =>
          (await act(() => call(`/events/${e.id}`, "DELETE"), e.origin === "google" ? "일정을 삭제했어요 · 구글 캘린더에서도 지워요." : "일정을 삭제했어요.")) && onClose()
        }
      >
        일정 삭제
      </button>
      <button className="btn-text" onClick={onClose}>
        닫기
      </button>
    </Sheet>
  );
}

// ---------- 견적 수정 ----------

export function QuoteEditSheet({ q, act, onClose }: { q: Quote; act: Act; onClose: () => void }) {
  const [head, setHead] = useState({
    title: q.title || "",
    customer: q.customer,
    margin: String(Number(q.margin_pct)),
    shipping: String(q.shipping || ""),
    valid: String(q.valid_days || 3),
    reference: q.reference || "",
  });
  const [lines, setLines] = useState(q.lines.map((l) => ({ id: l.id, name: l.name, qty: String(l.qty), cost: l.cost_price ? String(l.cost_price) : "" })));
  const [add, setAdd] = useState({ name: "", qty: "1", cost: "" });
  const n = (s: string) => parseInt(s.replace(/[^\d]/g, "")) || 0;
  const base = `/quotes/${q.id}`;

  async function save() {
    const ok = await act(async () => {
      await call(base, "PATCH", {
        title: head.title,
        customer: head.customer,
        margin_pct: head.margin || "0",
        shipping: n(head.shipping),
        valid_days: Math.max(1, n(head.valid) || 3),
        reference: head.reference,
      });
      for (const l of lines) {
        const orig = q.lines.find((x) => x.id === l.id)!;
        const cost = n(l.cost);
        if (l.name.trim() !== orig.name || n(l.qty) !== orig.qty || (cost || null) !== orig.cost_price)
          await call(`${base}/lines/${l.id}`, "PATCH", { name: l.name.trim() || orig.name, qty: Math.max(1, n(l.qty)), ...(cost ? { cost_price: cost } : { clear_cost: true }) });
      }
      for (const orig of q.lines) if (!lines.some((l) => l.id === orig.id)) await call(`${base}/lines/${orig.id}`, "DELETE");
      if (add.name.trim()) await call(`${base}/lines`, "POST", { name: add.name.trim(), qty: Math.max(1, n(add.qty)), cost_price: n(add.cost) || null });
    }, "견적을 수정했어요.");
    if (ok) onClose();
  }

  return (
    <Sheet title="견적 수정" onClose={onClose}>
      <form
        className="scroll-form"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <div className="field-row">
          <label className="field">
            <span>사업명</span>
            <input value={head.title} maxLength={60} placeholder="예: 컴퓨터 조립" onChange={(e) => setHead({ ...head, title: e.target.value })} />
          </label>
          <label className="field">
            <span>거래처</span>
            <input value={head.customer} maxLength={100} onChange={(e) => setHead({ ...head, customer: e.target.value })} />
          </label>
        </div>
        <div className="field-row">
          <label className="field">
            <span>마진 (%)</span>
            <input value={head.margin} inputMode="decimal" onChange={(e) => setHead({ ...head, margin: e.target.value })} />
          </label>
          <label className="field">
            <span>배송비</span>
            <input value={head.shipping} inputMode="numeric" placeholder="0" onChange={(e) => setHead({ ...head, shipping: e.target.value })} />
          </label>
        </div>
        <div className="field-row">
          <label className="field">
            <span>유효기간 (일)</span>
            <input value={head.valid} inputMode="numeric" onChange={(e) => setHead({ ...head, valid: e.target.value })} />
          </label>
          <label className="field">
            <span>참조</span>
            <input value={head.reference} maxLength={60} onChange={(e) => setHead({ ...head, reference: e.target.value })} />
          </label>
        </div>
        <p className="field-label">품목 · 수량 · 단가</p>
        {lines.map((l, i) => (
          <div className="line-edit" key={l.id}>
            <input aria-label="품목" value={l.name} onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
            <input aria-label="수량" className="qty" inputMode="numeric" value={l.qty} onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, qty: e.target.value } : x)))} />
            <input
              aria-label="매입가"
              className={"cost " + (l.cost ? "" : "missing")}
              inputMode="numeric"
              placeholder="단가"
              value={l.cost}
              onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, cost: e.target.value } : x)))}
            />
            <button type="button" className="row-x" aria-label={`${l.name} 삭제`} onClick={() => setLines(lines.filter((_, j) => j !== i))}>
              <SettingIcon name="close" size={16} />
            </button>
          </div>
        ))}
        <div className="line-edit add">
          <input aria-label="추가할 품목" placeholder="품목 추가" value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} />
          <input aria-label="수량" className="qty" inputMode="numeric" value={add.qty} onChange={(e) => setAdd({ ...add, qty: e.target.value })} />
          <input aria-label="단가" className="cost" inputMode="numeric" placeholder="단가" value={add.cost} onChange={(e) => setAdd({ ...add, cost: e.target.value })} />
          <span className="row-x" />
        </div>
        <p className="hint">
          단가는 그대로 견적서에 들어가요(1,000원 이상). 마진을 넣으면 단가 × (1 + 마진), 100원 단위 반올림. 조립 공임은 CPU 쿨러 수량대로 자동 계산돼요. 수정하면 다시 승인이 필요해요.
        </p>
        <FormButtons onCancel={onClose} />
      </form>
    </Sheet>
  );
}

// ---------- 컴퓨존 상품 고르기 ----------

export function ProductPicker({ q, line, act, onClose }: { q: Quote; line: QuoteLine; act: Act; onClose: () => void }) {
  const [query, setQuery] = useState(line.name);
  const [res, setRes] = useState<PriceSearch | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function search(force = false) {
    if (!query.trim()) return;
    setLoading(true);
    setError("");
    try {
      setRes(await call<PriceSearch>(`/prices/search?q=${encodeURIComponent(query.trim())}${force ? "&force=true" : ""}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "검색하지 못했어요.");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    search();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Sheet title="컴퓨존 상품 고르기" onClose={onClose}>
      <form
        className="picker-search"
        onSubmit={(e) => {
          e.preventDefault();
          search();
        }}
      >
        <input aria-label="컴퓨존 검색어" value={query} onChange={(e) => setQuery(e.target.value)} />
        <button className="btn-small" disabled={loading || !query.trim()}>
          검색
        </button>
      </form>
      {line.product_name && <p className="hint">지금 선택: {line.product_name}</p>}
      {loading && <p className="hint">컴퓨존에서 찾는 중…</p>}
      {error && <p className="hint warn">{error}</p>}
      {res && !loading && (
        <>
          <div className="picker-list">
            {res.products
              .filter((p) => p.price)
              .map((p) => (
                <button
                  key={p.product_no}
                  className={"picker-item " + (p.product_no === line.product_no ? "on" : "")}
                  onClick={async () =>
                    (await act(
                      () => call(`/quotes/${q.id}/lines/${line.id}`, "PATCH", { product: { ...p, fetched_at: res.fetched_at } }),
                      "상품을 바꿨어요.",
                    )) && onClose()
                  }
                >
                  <span>
                    {p.name}
                    <small>{p.spec}</small>
                  </span>
                  <em>
                    {money(p.price)}
                    {!p.in_stock && <small className="warn">품절</small>}
                  </em>
                </button>
              ))}
            {!res.products.length && <p className="hint">검색 결과가 없어요. 검색어를 바꿔 보세요.</p>}
          </div>
          <p className="hint">
            {res.cached ? "저장된 결과" : "방금 조회"} · {dot(res.fetched_at)} {res.fetched_at.slice(11, 16)} 기준 ·{" "}
            <button className="inline-link" onClick={() => search(true)}>
              새로 조회
            </button>
          </p>
        </>
      )}
      <button className="btn-text" onClick={onClose}>
        닫기
      </button>
    </Sheet>
  );
}

// ---------- 구글 캘린더 ----------

export function googleLabel(g: GoogleStatus) {
  if (!g.connected) return "연결 안 됨";
  if (g.needs_reconnect) return "다시 연결 필요";
  if (g.error) return "동기화 오류";
  return g.last_sync ? `${dot(g.last_sync)} ${g.last_sync.slice(11, 16)} 동기화` : "연결됨";
}

export function GoogleSheet({ g, act, onClose }: { g: GoogleStatus; act: Act; onClose: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const connect = () =>
    act(async () => {
      const { url } = await call<{ url: string }>("/google/connect", "POST", { origin: location.origin });
      location.href = url;
    });

  return (
    <Sheet title="구글 캘린더" onClose={onClose}>
      {!g.configured ? (
        <>
          <p className="hint top">
            구글 연결 정보 파일이 아직 없어요. 구글 클라우드 콘솔에서 받은 OAuth 클라이언트 JSON을 <code>server/google_client.json</code>으로
            저장한 뒤 이 화면을 다시 열어 주세요. 자세한 순서는 README의 「구글 캘린더 설정」에 있어요.
          </p>
          <button className="btn-text" onClick={onClose}>
            닫기
          </button>
        </>
      ) : !g.connected || g.needs_reconnect ? (
        <>
          <p className="hint top">
            {g.needs_reconnect
              ? "구글 연결이 만료됐어요. 다시 연결하면 그대로 이어서 동기화해요."
              : "연결하면 자비스 일정이 구글 캘린더에 올라가고, 휴대폰 캘린더에서 만든 일정도 5분마다 자비스로 들어와요."}
          </p>
          <p className="hint">요청하는 권한: 캘린더 일정 보기·추가·수정·삭제</p>
          <button className="btn-primary" onClick={connect}>
            {g.needs_reconnect ? "다시 연결" : "구글 계정 연결"}
          </button>
          <button className="btn-text" onClick={onClose}>
            닫기
          </button>
        </>
      ) : (
        <>
          <dl className="info">
            <dt>계정</dt>
            <dd>{g.account || "연결됨"}</dd>
            <dt>상태</dt>
            <dd className={g.error ? "warn" : ""}>{g.error || googleLabel(g)}</dd>
            <dt>범위</dt>
            <dd>지난 30일 ~ 앞으로 180일, 기본 캘린더</dd>
          </dl>
          <button
            className="btn-primary"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              await act(() => call("/google/sync", "POST"), "구글 캘린더와 맞췄어요.");
              setBusy(false);
            }}
          >
            {busy ? "동기화 중…" : "지금 동기화"}
          </button>
          {confirm ? (
            <>
              <p className="hint warn">구글에서 가져온 일정은 자비스에서 사라지고, 구글 캘린더 쪽 일정은 그대로 남아요.</p>
              <button className="btn-primary danger" onClick={async () => (await act(() => call("/google/disconnect", "POST"), "구글 캘린더 연결을 해제했어요.")) && onClose()}>
                연결 해제
              </button>
            </>
          ) : (
            <button className="btn-text" onClick={() => setConfirm(true)}>
              연결 해제
            </button>
          )}
        </>
      )}
    </Sheet>
  );
}
