// 부품 재고 화면 (ERP 기획서 1차 범위). 자비스 디자인(UI 04)의 목록·시트·버튼을 그대로 쓴다.
import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  call,
  download,
  uploadXlsx,
  type Customer,
  type HistoryEntry,
  type ImportItem,
  type Inventory,
  type MoveKind,
  type Part,
  type StockMove,
} from "./api";
import { Icon } from "./icons";
import { Sheet, type Act } from "./sheets";
import { dot, longDate } from "./util";

export type StockTab = "parts" | "moves" | "customers";
type Go = (s: { name: "part"; id: string } | { name: "customer"; id: string } | { name: "stock"; tab?: StockTab }) => void;

const SIGN: Record<MoveKind, number> = {
  입고: 1,
  "조립 사용": -1,
  "수리 사용": -1,
  "고객 반품": 1,
  "구매처 반품": -1,
  불량: -1,
  분실: -1,
  "실사 증가": 1,
  "실사 감소": -1,
  "단가 조정": 0,
};
const ADJUST: MoveKind[] = ["고객 반품", "구매처 반품", "불량", "분실", "실사 증가", "실사 감소"];
const CATEGORIES = ["컴퓨터 부품", "복사기 부품", "기타"];
const won = (n: number | null | undefined) => (n == null || n === 0 ? "—" : n.toLocaleString("ko-KR") + "원");
const num = (s: string) => {
  const n = parseInt(s.replace(/[^\d]/g, ""));
  return Number.isFinite(n) ? n : null;
};
const has = (text: string, q: string) => text.toLowerCase().replace(/\s/g, "").includes(q.toLowerCase().replace(/\s/g, ""));

function qtyLabel(m: StockMove) {
  if (m.kind === "단가 조정") return won(m.unit_cost);
  const s = SIGN[m.kind];
  return `${s > 0 ? "+" : "−"}${m.qty}`;
}
function moveDetail(m: StockMove) {
  return [m.kind, m.customer_name, m.supplier, m.note].filter(Boolean).join(" · ");
}

// ---------- 재고 화면 (부품 · 기록 · 고객) ----------

export function StockScreen({
  inv,
  today,
  tab,
  setTab,
  go,
  act,
  toast,
  nav,
}: {
  inv: Inventory;
  today: string;
  tab: StockTab;
  setTab: (t: StockTab) => void;
  go: Go;
  act: Act;
  toast: (m: string) => void;
  nav: React.ReactNode;
}) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"전체" | "부족" | string>("전체");
  const [sheet, setSheet] = useState<null | "part" | "move" | "customer" | "import" | { move: StockMove }>(null);

  const parts = inv.parts.filter(
    (p) =>
      !p.archived &&
      (!query.trim() || has(`${p.name} ${p.model} ${p.brand}`, query.trim())) &&
      (filter === "전체" || (filter === "부족" ? p.status !== "ok" : p.category === filter)),
  );
  const low = inv.parts.filter((p) => !p.archived && p.status !== "ok").length;
  const customers = inv.customers.filter((c) => !query.trim() || has(`${c.name} ${c.phone}`, query.trim()));
  const uses = (cid: string) => inv.moves.filter((m) => m.customer_id === cid && !m.voided_at).length;

  const groups: [string, StockMove[]][] = [];
  for (const m of inv.moves) {
    if (query.trim() && !has(`${m.part_name} ${m.part_model} ${m.customer_name || ""} ${m.note} ${m.supplier}`, query.trim())) continue;
    const g = groups.find(([d]) => d === m.date);
    g ? g[1].push(m) : groups.push([m.date, [m]]);
  }

  const addLabel = { parts: "부품 등록", moves: "입고·출고 기록", customers: "고객 등록" }[tab];
  return (
    <main className="screen has-nav">
      <header className="title-head">
        <h1>재고</h1>
        <button className="icon-btn muted" aria-label={addLabel} onClick={() => setSheet(tab === "parts" ? "part" : tab === "moves" ? "move" : "customer")}>
          <Icon name="plus" />
        </button>
      </header>
      <div className="tabs" role="tablist">
        {(
          [
            ["parts", "부품"],
            ["moves", "기록"],
            ["customers", "고객"],
          ] as const
        ).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>
            {label}
          </button>
        ))}
      </div>
      <input
        className="search stock-search"
        aria-label="검색"
        placeholder={{ parts: "부품명·모델명 검색", moves: "부품·고객·내용 검색", customers: "고객명·연락처 검색" }[tab]}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />

      {tab === "parts" && (
        <>
          <div className="chips" role="group" aria-label="분류">
            {["전체", "부족", ...CATEGORIES.filter((c) => inv.parts.some((p) => p.category === c))].map((f) => (
              <button key={f} className={filter === f ? "on" : ""} aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {f}
                {f === "부족" && low > 0 && ` ${low}`}
              </button>
            ))}
          </div>
          <div className="list">
            {parts.map((p) => (
              <PartRow key={p.id} p={p} onClick={() => go({ name: "part", id: p.id })} />
            ))}
            {!parts.length && (
              <p className="empty">
                {inv.parts.length ? "조건에 맞는 부품이 없어요." : "등록된 부품이 없어요. + 로 등록하거나 엑셀로 한꺼번에 올려 보세요."}
              </p>
            )}
          </div>
          <p className="source stock-foot">
            {inv.low}개 이하는 부족으로 표시해요 ·{" "}
            <button className="inline-link" onClick={() => setSheet("import")}>
              엑셀로 등록
            </button>{" "}
            ·{" "}
            <button className="inline-link" onClick={() => download("/inventory/xlsx?kind=parts", "부품재고.xlsx").catch((e) => toast(e.message))}>
              엑셀 받기
            </button>
          </p>
        </>
      )}

      {tab === "moves" && (
        <>
          {groups.map(([date, items]) => (
            <section key={date} className="list stock-day">
              <p className="label">{date === today ? "오늘" : longDate(date)}</p>
              {items.map((m) => (
                <MoveRow key={m.id} m={m} onClick={() => setSheet({ move: m })} />
              ))}
            </section>
          ))}
          {!groups.length && <p className="empty">{inv.moves.length ? "검색 결과가 없어요." : "아직 입출고 기록이 없어요."}</p>}
          <p className="source stock-foot">
            <button className="inline-link" onClick={() => download("/inventory/xlsx?kind=moves", "입출고기록.xlsx").catch((e) => toast(e.message))}>
              전체 기록 엑셀 받기
            </button>
          </p>
        </>
      )}

      {tab === "customers" && (
        <div className="list">
          {customers.map((c) => (
            <button key={c.id} className="entry" onClick={() => go({ name: "customer", id: c.id })}>
              <span>
                {c.name}
                <small>{c.phone || "연락처 없음"}</small>
              </span>
              <em className="muted">{uses(c.id) ? `사용 ${uses(c.id)}건` : ""}</em>
            </button>
          ))}
          {!customers.length && <p className="empty">{inv.customers.length ? "검색 결과가 없어요." : "등록된 고객이 없어요."}</p>}
        </div>
      )}

      <div className="dock">{nav}</div>
      {sheet === "part" && <PartForm act={act} onClose={() => setSheet(null)} onSaved={(p) => go({ name: "part", id: p.id })} />}
      {sheet === "move" && <MoveForm inv={inv} today={today} act={act} onClose={() => setSheet(null)} />}
      {sheet === "customer" && <CustomerForm act={act} onClose={() => setSheet(null)} />}
      {sheet === "import" && <ImportSheet act={act} toast={toast} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === "object" && (
        <MoveSheet m={inv.moves.find((x) => x.id === sheet.move.id) || sheet.move} inv={inv} today={today} act={act} onClose={() => setSheet(null)} />
      )}
    </main>
  );
}

export function PartRow({ p, onClick }: { p: Part; onClick: () => void }) {
  return (
    <button className="entry stock-row" onClick={onClick}>
      <span>
        {p.name}
        <small>{[p.model, p.location].filter(Boolean).join(" · ") || p.category}</small>
      </span>
      <em className={p.status !== "ok" ? "warn" : ""}>
        {p.qty}
        <span className="of"> / {p.target}개</span>
        {p.status !== "ok" && <small>{p.status === "out" ? "없음" : "부족"}</small>}
      </em>
    </button>
  );
}

function MoveRow({ m, onClick, showPart = true }: { m: StockMove; onClick: () => void; showPart?: boolean }) {
  return (
    <button className={"entry stock-move" + (m.voided_at ? " voided" : "")} onClick={onClick}>
      <span>
        {showPart ? m.part_name : m.kind}
        <small>
          {(showPart ? moveDetail(m) : [m.customer_name, m.supplier, m.note].filter(Boolean).join(" · ")) || "—"}
          {m.voided_at ? " · 취소됨" : m.edited ? " · 수정됨" : ""}
        </small>
      </span>
      <em className={SIGN[m.kind] > 0 ? "plus" : ""}>{qtyLabel(m)}</em>
    </button>
  );
}

// ---------- 부품 상세 ----------

export function PartScreen({ part, inv, today, act, back }: { part: Part | undefined; inv: Inventory; today: string; act: Act; back: () => void }) {
  const [sheet, setSheet] = useState<null | "edit" | "price" | { kind: "in" | "out" | "adjust" } | { move: StockMove }>(null);
  const head = (
    <header className="bar left">
      <button className="icon-btn" aria-label="뒤로" onClick={back}>
        <Icon name="back" />
      </button>
      <h1>재고</h1>
    </header>
  );
  if (!part)
    return (
      <main className="screen">
        {head}
        <p className="empty">부품을 찾을 수 없어요.</p>
      </main>
    );
  const moves = inv.moves.filter((m) => m.part_id === part.id);
  return (
    <main className="screen">
      {head}
      <h2 className="quote-title">{part.name}</h2>
      <p className="sub">{[part.model, part.category, part.brand].filter(Boolean).join(" · ")}</p>
      <p className="label vat">현재 재고 · 목표 {part.target}개</p>
      <p className={"amount big" + (part.status !== "ok" ? " warn" : "")}>
        {part.qty}개{part.status !== "ok" && <small className="amount-note">{part.status === "out" ? "재고 없음" : "부족"}</small>}
      </p>
      <dl className="info stock-info">
        <dt>위치</dt>
        <dd>{part.location || "—"}</dd>
        <dt>평균 매입가</dt>
        <dd>{won(part.avg_cost)}</dd>
        <dt>판매가</dt>
        <dd>
          {won(part.sale_price)}
          {part.sale_price && part.avg_cost ? <small className="muted"> · 매입가 대비 {Math.round(((part.sale_price - part.avg_cost) / part.avg_cost) * 100)}%</small> : null}
        </dd>
      </dl>
      <button className="inline-link price-link" onClick={() => setSheet("price")}>
        가격 수정
      </button>
      {part.archived && <p className="hint warn">보관한 부품이에요. 정보 수정에서 다시 꺼낼 수 있어요.</p>}
      <div className="stock-actions">
        <button className="btn-primary" onClick={() => setSheet({ kind: "in" })}>
          입고
        </button>
        <div className="sheet-pair">
          <button onClick={() => setSheet({ kind: "out" })} disabled={part.qty <= 0}>
            출고
          </button>
          <button onClick={() => setSheet({ kind: "adjust" })}>조정</button>
        </div>
      </div>
      <section>
        <h2>기록</h2>
        <div className="list">
          {moves.map((m) => (
            <MoveRow key={m.id} m={m} showPart={false} onClick={() => setSheet({ move: m })} />
          ))}
          {!moves.length && <p className="empty">아직 기록이 없어요.</p>}
        </div>
      </section>
      <button className="btn-text" onClick={() => setSheet("edit")}>
        부품 정보 수정
      </button>
      {sheet === "edit" && <PartForm part={part} act={act} onClose={() => setSheet(null)} />}
      {sheet === "price" && <PriceSheet part={part} act={act} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === "object" && "kind" in sheet && (
        <MoveForm inv={inv} today={today} part={part} initialKind={sheet.kind === "in" ? "입고" : sheet.kind === "out" ? "조립 사용" : "실사 감소"} act={act} onClose={() => setSheet(null)} />
      )}
      {sheet && typeof sheet === "object" && "move" in sheet && (
        <MoveSheet m={inv.moves.find((x) => x.id === sheet.move.id) || sheet.move} inv={inv} today={today} act={act} onClose={() => setSheet(null)} />
      )}
    </main>
  );
}

// ---------- 고객 상세 ----------

export function CustomerScreen({ c, inv, today, act, toast, back }: { c: Customer | undefined; inv: Inventory; today: string; act: Act; toast: (m: string) => void; back: () => void }) {
  const [sheet, setSheet] = useState<null | "edit" | "out" | { move: StockMove }>(null);
  const head = (
    <header className="bar left">
      <button className="icon-btn" aria-label="뒤로" onClick={back}>
        <Icon name="back" />
      </button>
      <h1>고객</h1>
    </header>
  );
  if (!c)
    return (
      <main className="screen">
        {head}
        <p className="empty">고객을 찾을 수 없어요.</p>
      </main>
    );
  const used = inv.moves.filter((m) => m.customer_id === c.id);
  return (
    <main className="screen">
      {head}
      <h2 className="quote-title">{c.name}</h2>
      <p className="sub">{c.phone || "연락처 없음"}</p>
      {c.memo && <p className="hint pre top-gap">{c.memo}</p>}
      <section>
        <div className="section-head">
          <h2>사용 이력</h2>
          <button className="icon-btn muted" aria-label="이 고객에게 출고" onClick={() => setSheet("out")}>
            <Icon name="plus" />
          </button>
        </div>
        <div className="list">
          {used.map((m) => (
            <button key={m.id} className={"entry stock-move" + (m.voided_at ? " voided" : "")} onClick={() => setSheet({ move: m })}>
              <span>
                {m.part_name}
                <small>{[dot(m.date), m.kind, m.note].filter(Boolean).join(" · ")}{m.voided_at ? " · 취소됨" : ""}</small>
              </span>
              <em className={SIGN[m.kind] > 0 ? "plus" : ""}>{qtyLabel(m)}</em>
            </button>
          ))}
          {!used.length && <p className="empty">아직 사용 이력이 없어요.</p>}
        </div>
      </section>
      <p className="source stock-foot">
        <button className="inline-link" onClick={() => download(`/inventory/xlsx?kind=customer&customer=${c.id}`, "사용이력.xlsx").catch((e) => toast(e.message))}>
          사용 이력 엑셀 받기
        </button>
      </p>
      <button className="btn-text" onClick={() => setSheet("edit")}>
        고객 정보 수정
      </button>
      {sheet === "edit" && <CustomerForm c={c} act={act} onClose={() => setSheet(null)} />}
      {sheet === "out" && <MoveForm inv={inv} today={today} initialKind="조립 사용" customer={c} act={act} onClose={() => setSheet(null)} />}
      {sheet && typeof sheet === "object" && <MoveSheet m={inv.moves.find((x) => x.id === sheet.move.id) || sheet.move} inv={inv} today={today} act={act} onClose={() => setSheet(null)} />}
    </main>
  );
}

// ---------- 부품 등록 / 수정 ----------

function PartForm({ part, act, onClose, onSaved }: { part?: Part; act: Act; onClose: () => void; onSaved?: (p: Part) => void }) {
  const [f, setF] = useState({
    name: part?.name || "",
    model: part?.model || "",
    category: part?.category || "컴퓨터 부품",
    brand: part?.brand || "",
    location: part?.location || "",
    target: String(part?.target ?? ""),
    sale: part?.sale_price ? String(part.sale_price) : "",
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Sheet title={part ? "부품 정보 수정" : "부품 등록"} onClose={onClose}>
      <form
        className="scroll-form"
        onSubmit={async (e) => {
          e.preventDefault();
          let saved: Part | null = null;
          const body = { name: f.name.trim(), model: f.model.trim(), category: f.category, brand: f.brand.trim(), location: f.location.trim(), target: num(f.target) || 0 };
          const ok = await act(async () => {
            saved = part ? await call<Part>(`/parts/${part.id}`, "PATCH", body) : await call<Part>("/parts", "POST", { ...body, sale_price: num(f.sale) });
          }, part ? "부품 정보를 수정했어요." : "부품을 등록했어요. 입고로 수량을 넣어 주세요.");
          if (ok) {
            onClose();
            if (saved && onSaved) onSaved(saved);
          }
        }}
      >
        <label className="field">
          <span>부품명</span>
          <input value={f.name} required maxLength={120} placeholder="예: SSD 500GB" onChange={set("name")} />
        </label>
        <div className="field-row">
          <label className="field">
            <span>모델명</span>
            <input value={f.model} maxLength={120} placeholder="예: 980 PRO" onChange={set("model")} />
          </label>
          <label className="field">
            <span>제조사</span>
            <input value={f.brand} maxLength={60} onChange={set("brand")} />
          </label>
        </div>
        <div className="field-row">
          <label className="field">
            <span>분류</span>
            <select value={f.category} onChange={set("category")}>
              {CATEGORIES.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>위치 (선반·칸)</span>
            <input value={f.location} maxLength={60} placeholder="예: A선반 1칸" onChange={set("location")} />
          </label>
        </div>
        <div className="field-row">
          <label className="field">
            <span>목표 수량</span>
            <input value={f.target} inputMode="numeric" placeholder="0" onChange={set("target")} />
          </label>
          {!part && (
            <label className="field">
              <span>판매가</span>
              <input value={f.sale} inputMode="numeric" placeholder="원" onChange={set("sale")} />
            </label>
          )}
        </div>
        <p className="hint">목표 수량은 보충할 때 참고용으로 함께 보여줘요. 가격은 부품 화면의 가격 수정에서 바꿀 수 있어요.</p>
        <button className="btn-primary" type="submit" disabled={!f.name.trim()}>
          저장
        </button>
        {part && (
          <button
            className={"btn-text" + (part.archived ? "" : " danger")}
            type="button"
            onClick={async () => (await act(() => call(`/parts/${part.id}`, "PATCH", { archived: !part.archived }), part.archived ? "다시 꺼냈어요." : "보관했어요. 목록에서 숨겨져요.")) && onClose()}
          >
            {part.archived ? "보관 해제" : "더 이상 안 쓰는 부품 · 보관"}
          </button>
        )}
        <button className="btn-text" type="button" onClick={onClose}>
          취소
        </button>
      </form>
    </Sheet>
  );
}

// ---------- 가격 수정 ----------

function PriceSheet({ part, act, onClose }: { part: Part; act: Act; onClose: () => void }) {
  const [avg, setAvg] = useState(part.avg_cost ? String(part.avg_cost) : "");
  const [sale, setSale] = useState(part.sale_price ? String(part.sale_price) : "");
  const [pct, setPct] = useState("");
  const [hist, setHist] = useState<HistoryEntry[]>([]);
  useEffect(() => {
    call<HistoryEntry[]>(`/parts/${part.id}/history`).then((h) => setHist(h.filter((x) => x.action === "price").slice(0, 5)), () => {});
  }, [part.id]);
  const base = num(avg) || 0;
  return (
    <Sheet title="가격 수정" onClose={onClose}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const ok = await act(() => call(`/parts/${part.id}/prices`, "POST", { avg_cost: num(avg) ?? 0, sale_price: num(sale) ?? 0 }), "가격을 수정했어요.");
          if (ok) onClose();
        }}
      >
        <div className="field-row">
          <label className="field">
            <span>평균 매입가</span>
            <input value={avg} inputMode="numeric" placeholder="원" onChange={(e) => setAvg(e.target.value)} />
          </label>
          <label className="field">
            <span>판매가</span>
            <input value={sale} inputMode="numeric" placeholder="원" onChange={(e) => setSale(e.target.value)} />
          </label>
        </div>
        <div className="picker-search">
          <input aria-label="가산율(%)" inputMode="decimal" placeholder="가산율 %" value={pct} onChange={(e) => setPct(e.target.value)} />
          <button
            type="button"
            className="btn-small"
            disabled={!base || !pct.trim() || !Number.isFinite(Number(pct))}
            onClick={() => setSale(String(Math.round(base * (1 + Number(pct) / 100))))}
          >
            %로 판매가 계산
          </button>
        </div>
        <p className="hint">
          판매가 = 평균 매입가 × (1 + 가산율), 원 단위 반올림. 저장해야 반영돼요. 평균 매입가를 바꾸면 지금부터 적용되고, 지난 입출고 단가는 그대로예요.
        </p>
        {hist.length > 0 && (
          <div className="sub-list hist">
            <p className="field-label">최근 변경</p>
            {hist.map((h) => (
              <p key={h.id} className="hint">
                {dot(h.ts)} {h.ts.slice(11, 16)} · 매입 {won(h.before?.avg_cost as number)} → {won(h.after?.avg_cost as number)} · 판매 {won(h.before?.sale_price as number)} →{" "}
                {won(h.after?.sale_price as number)}
              </p>
            ))}
          </div>
        )}
        <button className="btn-primary" type="submit">
          저장
        </button>
        <button className="btn-text" type="button" onClick={onClose}>
          취소
        </button>
      </form>
    </Sheet>
  );
}

// ---------- 입고·출고·조정 ----------

function PartPick({ parts, value, onChange }: { parts: Part[]; value: Part | null; onChange: (p: Part | null) => void }) {
  const [q, setQ] = useState("");
  if (value)
    return (
      <div className="field">
        <span>부품</span>
        <button type="button" className="picked" onClick={() => onChange(null)}>
          {value.name}
          <small>
            재고 {value.qty}개{value.model ? ` · ${value.model}` : ""} · 바꾸기
          </small>
        </button>
      </div>
    );
  const found = parts.filter((p) => !p.archived && (!q.trim() || has(`${p.name} ${p.model}`, q.trim()))).slice(0, 6);
  return (
    <div className="field">
      <span>부품</span>
      <input autoFocus value={q} placeholder="부품명·모델명 검색" onChange={(e) => setQ(e.target.value)} />
      <div className="pick-list">
        {found.map((p) => (
          <button type="button" key={p.id} onClick={() => onChange(p)}>
            {p.name}
            <small>
              재고 {p.qty}개{p.model ? ` · ${p.model}` : ""}
            </small>
          </button>
        ))}
        {!found.length && <p className="hint">{parts.length ? "찾는 부품이 없어요." : "먼저 부품을 등록해 주세요."}</p>}
      </div>
    </div>
  );
}

type CustomerValue = { id: string | null; name: string };

function CustomerPick({ customers, value, onChange, required }: { customers: Customer[]; value: CustomerValue; onChange: (v: CustomerValue) => void; required: boolean }) {
  if (value.id)
    return (
      <div className="field">
        <span>고객</span>
        <button type="button" className="picked" onClick={() => onChange({ id: null, name: "" })}>
          {value.name}
          <small>바꾸기</small>
        </button>
      </div>
    );
  const q = value.name.trim();
  const found = q ? customers.filter((c) => has(`${c.name} ${c.phone}`, q)).slice(0, 5) : customers.slice(0, 5);
  const exact = customers.some((c) => c.name === q);
  return (
    <div className="field">
      <span>고객{required ? "" : " (선택)"}</span>
      <input value={value.name} maxLength={60} placeholder="고객명 검색 또는 새로 입력" onChange={(e) => onChange({ id: null, name: e.target.value })} />
      <div className="pick-list">
        {found.map((c) => (
          <button type="button" key={c.id} onClick={() => onChange({ id: c.id, name: c.name })}>
            {c.name}
            <small>{c.phone || " "}</small>
          </button>
        ))}
        {q && !exact && <p className="hint">목록에서 고르지 않으면 「{q}」을(를) 새 고객으로 등록해요.</p>}
      </div>
    </div>
  );
}

function MoveForm({
  inv,
  today,
  part: fixedPart,
  initialKind = "입고",
  customer,
  edit,
  act,
  onClose,
}: {
  inv: Inventory;
  today: string;
  part?: Part;
  initialKind?: MoveKind;
  customer?: Customer;
  edit?: StockMove;
  act: Act;
  onClose: () => void;
}) {
  const [part, setPart] = useState<Part | null>(fixedPart || (edit ? inv.parts.find((p) => p.id === edit.part_id) || null : null));
  const [kind, setKind] = useState<MoveKind>(edit?.kind || initialKind);
  const [more, setMore] = useState(ADJUST.includes(edit?.kind || initialKind));
  const [qty, setQty] = useState(edit ? String(edit.qty) : "1");
  const [cost, setCost] = useState(edit?.unit_cost ? String(edit.unit_cost) : "");
  const [supplier, setSupplier] = useState(edit?.supplier || "");
  const [note, setNote] = useState(edit?.note || "");
  const [date, setDate] = useState(edit?.date || today);
  const [cust, setCust] = useState<CustomerValue>(
    edit?.customer_id ? { id: edit.customer_id, name: edit.customer_name || "" } : customer ? { id: customer.id, name: customer.name } : { id: null, name: "" },
  );
  const sign = SIGN[kind];
  const n = num(qty) || 0;
  const needCustomer = kind === "조립 사용" || kind === "수리 사용";
  const showCustomer = needCustomer || kind === "고객 반품";
  // 수정이면 원래 기록의 영향은 빼고 계산
  const base = part ? part.qty - (edit && !edit.voided_at ? SIGN[edit.kind] * edit.qty : 0) : 0;
  const after = base + sign * n;
  const over = after < 0;
  const valid = !!part && n >= 1 && !over && (!needCustomer || !!cust.name.trim());
  const pick = (k: MoveKind) => {
    setKind(k);
    if (k === "실사 증가" || k === "실사 감소") setNote((v) => v || "실제 수량과 맞춤");
  };

  return (
    <Sheet title={edit ? "기록 수정" : "입고 · 출고"} onClose={onClose}>
      <form
        className="scroll-form"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!valid || !part) return;
          const ok = await act(async () => {
            let customerId = showCustomer ? cust.id : null;
            if (showCustomer && !customerId && cust.name.trim()) customerId = (await call<Customer>("/customers", "POST", { name: cust.name.trim() })).id;
            const body = {
              kind,
              qty: n,
              unit_cost: kind === "입고" ? num(cost) : null,
              supplier: kind === "입고" || kind === "구매처 반품" ? supplier.trim() : "",
              customer_id: customerId,
              note: note.trim(),
              date,
            };
            if (edit) await call(`/moves/${edit.id}`, "PATCH", body);
            else await call("/moves", "POST", { ...body, part_id: part.id });
          }, edit ? "기록을 수정했어요. 이전 내용은 이력에 남아요." : `${part.name} ${kind} ${n}개 · 재고 ${after}개${after <= inv.low && sign < 0 ? " (부족)" : ""}`);
          if (ok) onClose();
        }}
      >
        {fixedPart || edit ? (
          <p className="hint top">
            {part?.name} · 지금 재고 {part?.qty ?? 0}개
          </p>
        ) : (
          <PartPick parts={inv.parts} value={part} onChange={setPart} />
        )}
        <div className="chips form-chips" role="group" aria-label="처리">
          {(["입고", "조립 사용", "수리 사용"] as MoveKind[]).map((k) => (
            <button
              type="button"
              key={k}
              className={kind === k ? "on" : ""}
              aria-pressed={kind === k}
              onClick={() => {
                setMore(false);
                pick(k);
              }}
            >
              {k}
            </button>
          ))}
          <button
            type="button"
            className={more ? "on" : ""}
            aria-pressed={more}
            onClick={() => {
              setMore(true);
              if (!ADJUST.includes(kind)) pick("실사 감소");
            }}
          >
            반품·조정
          </button>
        </div>
        {more && (
          <div className="chips form-chips sub" role="group" aria-label="조정 사유">
            {ADJUST.map((k) => (
              <button type="button" key={k} className={kind === k ? "on" : ""} aria-pressed={kind === k} onClick={() => pick(k)}>
                {k}
              </button>
            ))}
          </div>
        )}
        <div className="field-row">
          <label className="field">
            <span>수량</span>
            <input value={qty} inputMode="numeric" required onChange={(e) => setQty(e.target.value)} />
          </label>
          <label className="field">
            <span>날짜</span>
            <input type="date" value={date} max={today} required onChange={(e) => setDate(e.target.value)} />
          </label>
        </div>
        {kind === "입고" && (
          <div className="field-row">
            <label className="field">
              <span>개당 매입 단가</span>
              <input value={cost} inputMode="numeric" placeholder="원" onChange={(e) => setCost(e.target.value)} />
            </label>
            <label className="field">
              <span>구매처</span>
              <input value={supplier} maxLength={60} placeholder="예: 컴퓨존" onChange={(e) => setSupplier(e.target.value)} />
            </label>
          </div>
        )}
        {kind === "구매처 반품" && (
          <label className="field">
            <span>구매처</span>
            <input value={supplier} maxLength={60} onChange={(e) => setSupplier(e.target.value)} />
          </label>
        )}
        {showCustomer && <CustomerPick customers={inv.customers} value={cust} onChange={setCust} required={needCustomer} />}
        <label className="field">
          <span>{needCustomer ? "작업 내용" : kind === "입고" ? "메모" : "사유"}</span>
          <input value={note} maxLength={500} placeholder={needCustomer ? "예: 사무실 PC 조립" : ""} onChange={(e) => setNote(e.target.value)} />
        </label>
        {part && n >= 1 && (
          <p className={"hint" + (over || (sign < 0 && after <= inv.low) ? " warn" : "")}>
            {edit
              ? over
                ? `이렇게 고치면 재고가 ${after}개가 돼요. 다른 기록과 함께 확인해 주세요.`
                : `수정 후 재고 ${part.qty}개 → ${after}개`
              : over
                ? `재고가 ${base}개라 ${n}개를 뺄 수 없어요. 재고를 확인해 주세요.`
                : `재고 ${base}개 → ${after}개` + (sign < 0 && after === 0 ? " · 마지막 재고예요" : sign < 0 && after <= inv.low ? " · 부족 경고" : "")}
          </p>
        )}
        <button className="btn-primary" type="submit" disabled={!valid}>
          {edit ? "수정 저장" : "기록"}
        </button>
        <button className="btn-text" type="button" onClick={onClose}>
          취소
        </button>
      </form>
    </Sheet>
  );
}

// ---------- 기록 상세 (수정·취소·이력) ----------

const FIELD_LABEL: Record<string, string> = { kind: "처리", qty: "수량", unit_cost: "단가", supplier: "구매처", customer_id: "고객", note: "내용", date: "날짜" };

function MoveSheet({ m, inv, today, act, onClose }: { m: StockMove; inv: Inventory; today: string; act: Act; onClose: () => void }) {
  const [mode, setMode] = useState<"view" | "edit" | "void">("view");
  const [hist, setHist] = useState<HistoryEntry[]>([]);
  const [reason, setReason] = useState("");
  useEffect(() => {
    call<HistoryEntry[]>(`/moves/${m.id}/history`).then(setHist, () => {});
  }, [m.id, m.updated_at, m.voided_at]);
  const custName = (id: unknown) => inv.customers.find((c) => c.id === id)?.name || (id ? "?" : "없음");
  const show = (k: string, v: unknown) => (k === "customer_id" ? custName(v) : k === "unit_cost" ? won(v as number) : v === "" || v == null ? "없음" : String(v));

  if (mode === "edit") return <MoveForm inv={inv} today={today} edit={m} act={act} onClose={onClose} />;
  if (mode === "void")
    return (
      <Sheet title="이 기록을 취소할까요?" onClose={() => setMode("view")}>
        <p className="hint top">
          {m.part_name} {m.kind} {m.qty}개 · 재고에서 이 기록이 빠지고, 내용은 이력에 남아요.
        </p>
        <label className="field">
          <span>취소 사유 (선택)</span>
          <input value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} />
        </label>
        <button className="btn-primary danger" onClick={async () => (await act(() => call(`/moves/${m.id}?reason=${encodeURIComponent(reason)}`, "DELETE"), "기록을 취소했어요.")) && onClose()}>
          기록 취소
        </button>
        <button className="btn-text" onClick={() => setMode("view")}>
          닫기
        </button>
      </Sheet>
    );
  return (
    <Sheet title={`${m.part_name} · ${m.kind}`} onClose={onClose}>
      <dl className="info wide">
        <dt>날짜</dt>
        <dd>{longDate(m.date)}</dd>
        {m.kind !== "단가 조정" && (
          <>
            <dt>수량</dt>
            <dd>{qtyLabel(m)}개</dd>
          </>
        )}
        {m.unit_cost != null && (
          <>
            <dt>{m.kind === "단가 조정" ? "평균 매입가" : "매입 단가"}</dt>
            <dd>{won(m.unit_cost)}</dd>
          </>
        )}
        {m.customer_name && (
          <>
            <dt>고객</dt>
            <dd>{m.customer_name}</dd>
          </>
        )}
        {m.supplier && (
          <>
            <dt>구매처</dt>
            <dd>{m.supplier}</dd>
          </>
        )}
        {m.note && (
          <>
            <dt>내용</dt>
            <dd className="pre">{m.note}</dd>
          </>
        )}
        <dt>입력</dt>
        <dd>
          {dot(m.created_at)} {m.created_at.slice(11, 16)} · {{ ui: "직접", agent: "자비스 대화", import: "엑셀 등록" }[m.by] || m.by}
        </dd>
        {m.voided_at && (
          <>
            <dt>상태</dt>
            <dd className="warn">취소됨 · {dot(m.voided_at)}</dd>
          </>
        )}
      </dl>
      {hist.length > 0 && (
        <div className="sub-list hist">
          <p className="field-label">변경 이력</p>
          {hist.map((h) => (
            <p key={h.id} className="hint">
              {dot(h.ts)} {h.ts.slice(11, 16)} ·{" "}
              {h.action === "void"
                ? `취소${(h.after?.reason as string) ? ` (${h.after?.reason})` : ""}`
                : Object.keys(h.after || {})
                    .map((k) => `${FIELD_LABEL[k] || k} ${show(k, h.before?.[k])} → ${show(k, h.after?.[k])}`)
                    .join(", ")}
            </p>
          ))}
        </div>
      )}
      {!m.voided_at && m.kind !== "단가 조정" ? (
        <>
          <button className="btn-primary" onClick={() => setMode("edit")}>
            수정
          </button>
          <button className="btn-text danger" onClick={() => setMode("void")}>
            기록 취소
          </button>
        </>
      ) : (
        <button className="btn-text" onClick={onClose}>
          닫기
        </button>
      )}
    </Sheet>
  );
}

// ---------- 고객 등록 / 수정 ----------

function CustomerForm({ c, act, onClose }: { c?: Customer; act: Act; onClose: () => void }) {
  const [f, setF] = useState({ name: c?.name || "", phone: c?.phone || "", memo: c?.memo || "" });
  return (
    <Sheet title={c ? "고객 정보 수정" : "고객 등록"} onClose={onClose}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const body = { name: f.name.trim(), phone: f.phone.trim(), memo: f.memo.trim() };
          const ok = await act(() => (c ? call(`/customers/${c.id}`, "PATCH", body) : call("/customers", "POST", body)), c ? "수정했어요." : "고객을 등록했어요.");
          if (ok) onClose();
        }}
      >
        <label className="field">
          <span>고객명</span>
          <input value={f.name} required maxLength={60} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </label>
        <label className="field">
          <span>연락처</span>
          <input value={f.phone} inputMode="tel" maxLength={30} placeholder="010-0000-0000" onChange={(e) => setF({ ...f, phone: e.target.value })} />
        </label>
        <label className="field">
          <span>메모</span>
          <textarea value={f.memo} rows={3} maxLength={500} onChange={(e) => setF({ ...f, memo: e.target.value })} />
        </label>
        <button className="btn-primary" type="submit" disabled={!f.name.trim()}>
          저장
        </button>
        <button className="btn-text" type="button" onClick={onClose}>
          취소
        </button>
      </form>
    </Sheet>
  );
}

// ---------- 엑셀 일괄 등록 ----------

function ImportSheet({ act, toast, onClose }: { act: Act; toast: (m: string) => void; onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<{ items: ImportItem[]; ok: number; errors: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const errors = useMemo(() => preview?.items.filter((i) => !i.ok) || [], [preview]);

  async function choose(f: File | undefined) {
    if (!f) return;
    setFile(f);
    setPreview(null);
    setBusy(true);
    try {
      setPreview(await uploadXlsx("/inventory/import", f));
    } catch (e) {
      toast(e instanceof Error ? e.message : "파일을 읽지 못했어요.");
      setFile(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet title="엑셀로 부품 등록" onClose={onClose}>
      <p className="hint top">
        기존 부품 목록과 현재 수량을 한 번에 올려요. 첫 줄 제목: 부품명 · 모델명 · 분류 · 제조사 · 위치 · 현재 수량 · 매입가 · 판매가 · 목표 수량 ·{" "}
        <button className="inline-link" onClick={() => download("/inventory/xlsx?kind=template", "부품_등록_양식.xlsx").catch((e) => toast(e.message))}>
          양식 받기
        </button>
      </p>
      <input ref={input} type="file" accept=".xlsx" hidden onChange={(e) => choose(e.target.files?.[0])} />
      <button className="btn-card" disabled={busy} onClick={() => input.current?.click()}>
        {busy ? "읽는 중…" : file ? `${file.name} · 다른 파일` : "엑셀 파일 고르기"}
      </button>
      {preview && (
        <>
          <p className="hint import-sum">
            등록할 부품 {preview.ok}개{preview.errors ? ` · 건너뛸 줄 ${preview.errors}개` : ""}. 현재 수량은 「초기 재고」 입고 기록으로 들어가요.
          </p>
          {errors.length > 0 && (
            <div className="sub-list">
              {errors.slice(0, 20).map((i) => (
                <p key={i.row} className="hint warn">
                  {i.row}번째 줄 {i.name || i.model || ""} · {i.error}
                </p>
              ))}
            </div>
          )}
          <button
            className="btn-primary"
            disabled={!preview.ok || busy}
            onClick={async () => {
              if (!file) return;
              setBusy(true);
              const ok = await act(() => uploadXlsx("/inventory/import?commit=true", file), `부품 ${preview.ok}개를 등록했어요.`);
              setBusy(false);
              if (ok) onClose();
            }}
          >
            {preview.ok}개 등록
          </button>
        </>
      )}
      <button className="btn-text" onClick={onClose}>
        닫기
      </button>
    </Sheet>
  );
}
