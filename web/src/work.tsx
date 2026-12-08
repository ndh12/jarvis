import React, { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCheck, Download, FileText, MessageSquare, Plus, RefreshCw, Search, ShieldCheck, Trash2, Upload, X } from "lucide-react";
import { call, download, downloadXlsx, uploadXlsx, type Customer, type MoveKind, type Part, type Quote, type QuoteLine, type State } from "./shared";
import { Chips, Panel, dot, money, num, parseMoney, type Act } from "./ui";

const STATUS: Record<Quote["status"], string> = { pending: "승인 대기", approved: "승인됨", rejected: "반려" };

// ---------------------------------------------------------------- 견적

export function QuoteList({ quotes, selected, onSelect, only }: { quotes: Quote[]; selected?: string; onSelect: (id: string) => void; only?: "pending" }) {
  const list = only ? quotes.filter((q) => q.status === only) : quotes;
  if (!list.length) return <p className="muted">{only ? "승인 대기 중인 견적이 없습니다." : "아직 견적이 없습니다. 대화로 요청해 보세요."}</p>;
  return (
    <div className="quote-list">
      {list.map((q) => (
        <button key={q.id} className={"approval-card " + (q.id === selected ? "selected" : "")} onClick={() => onSelect(q.id)}>
          <FileText size={18} />
          <span>
            {q.title || `${q.customer} 견적`}
            <small>
              {q.customer} · {STATUS[q.status]} · {q.missing ? `단가 확인 ${q.missing}개` : money(q.totals.total)}
            </small>
          </span>
        </button>
      ))}
    </div>
  );
}

function LineRow({ q, l, i, act, locked }: { q: Quote; l: QuoteLine; i: number; act: Act; locked: boolean }) {
  const [qty, setQty] = useState(String(l.qty));
  const [cost, setCost] = useState(l.cost_price == null ? "" : num(l.cost_price));
  useEffect(() => {
    setQty(String(l.qty));
    setCost(l.cost_price == null ? "" : num(l.cost_price));
  }, [l.qty, l.cost_price]);
  const save = () => {
    const body: Record<string, unknown> = {};
    const n = parseInt(qty.replace(/\D/g, ""), 10);
    if (n && n !== l.qty) body.qty = n;
    const c = parseMoney(cost);
    if (c == null && l.cost_price != null) body.clear_cost = true;
    else if (c != null && c !== l.cost_price) body.cost_price = c;
    if (Object.keys(body).length) act(() => call(`/quotes/${q.id}/lines/${l.id}`, "PATCH", body), "품목을 고쳤습니다. 다시 승인이 필요합니다.");
  };
  const note = l.unit_price == null ? (l.cost_price != null && l.cost_price < 1000 ? "1,000원 미만 단가는 쓸 수 없습니다" : "단가 확인 필요") : l.warn || l.flag;
  const enter = (e: React.KeyboardEvent<HTMLInputElement>) => e.key === "Enter" && (e.target as HTMLInputElement).blur();
  return (
    <tr className={note ? "warning-row" : ""}>
      <td>{i + 1}</td>
      <td className="cell-left">{l.kind_label || "-"}</td>
      <td className="cell-left">
        {l.name}
        {l.product_name && l.product_name !== l.name && <small className="spec">{l.product_name}</small>}
        {note && <small>{note}</small>}
      </td>
      <td>
        <input className="cell-input qty" aria-label={`${l.name} 수량`} value={qty} disabled={locked} inputMode="numeric" onChange={(e) => setQty(e.target.value)} onBlur={save} onKeyDown={enter} />
      </td>
      <td>
        <input className="cell-input" aria-label={`${l.name} 단가`} value={cost} disabled={locked} inputMode="numeric" placeholder="단가" onChange={(e) => setCost(e.target.value)} onBlur={save} onKeyDown={enter} />
        {l.unit_price != null && l.cost_price != null && l.unit_price !== l.cost_price && <small className="spec">판매 {num(l.unit_price)}</small>}
      </td>
      <td>{num(l.amount)}</td>
      <td>
        {!locked && (
          <button className="icon-btn" aria-label={`${l.name} 빼기`} onClick={() => act(() => call(`/quotes/${q.id}/lines/${l.id}`, "DELETE"), `${l.name}을(를) 뺐습니다.`)}>
            <X size={15} />
          </button>
        )}
      </td>
    </tr>
  );
}

export function QuoteView({ q, data, act, onEdit, onApprove, setToast }: { q: Quote; data: State; act: Act; onEdit: (text: string) => void; onApprove: (q: Quote) => void; setToast: (s: string) => void }) {
  const [add, setAdd] = useState({ name: "", qty: "1", cost: "" });
  const issuerName = data.issuers.find((i) => i.id === q.issuer)?.name;
  const approved = q.status === "approved";
  return (
    <>
      <div className="quote-title">
        <div>
          <span className="eyebrow">
            {q.code} · {issuerName || "발행 회사 미정"}
          </span>
          <h2>{q.title || `${q.customer} 견적`}</h2>
          <p>
            {q.customer} · 견적일 {dot(q.created_at)} · 유효기간 {q.valid_days}일{q.reference ? ` · 참조 ${q.reference}` : ""}
          </p>
        </div>
        <span className={"badge " + (approved ? "success" : "")}>{STATUS[q.status]}</span>
      </div>
      <div className="quote-meta">
        <span>발행 회사</span>
        <Chips
          label="발행 회사"
          value={(q.issuer || "") as string}
          options={data.issuers.map((i) => ({ id: i.id, label: i.name }))}
          onChange={(id) => id !== q.issuer && act(() => call(`/quotes/${q.id}`, "PATCH", { issuer: id }), "발행 회사를 바꿨습니다.")}
        />
      </div>
      <div className="table-scroll">
        <table className="quote-table">
          <thead>
            <tr>
              <th>순번</th>
              <th className="cell-left">분류</th>
              <th className="cell-left">품목 / 규격</th>
              <th>수량</th>
              <th>단가</th>
              <th>금액</th>
              <th aria-label="빼기" />
            </tr>
          </thead>
          <tbody>
            {q.lines.map((l, i) => (
              <LineRow key={l.id} q={q} l={l} i={i} act={act} locked={false} />
            ))}
            {q.shipping > 0 && (
              <tr className="fixed-row">
                <td>{q.lines.length + 1}</td>
                <td className="cell-left">배송비</td>
                <td className="cell-left">배송비</td>
                <td>1</td>
                <td>{num(q.shipping)}</td>
                <td>{num(q.shipping)}</td>
                <td />
              </tr>
            )}
            {q.labor.map((l) => (
              <tr key={l.name} className="labor-row">
                <td>-</td>
                <td className="cell-left">인건비</td>
                <td className="cell-left">
                  {l.name}
                  <small className="spec">CPU 쿨러 수량대로 자동</small>
                </td>
                <td>{l.qty}</td>
                <td>{num(l.unit_price)}</td>
                <td>{num(l.amount)}</td>
                <td />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form
        className="event-form line-add"
        onSubmit={(e) => {
          e.preventDefault();
          if (!add.name.trim()) return;
          act(() => call(`/quotes/${q.id}/lines`, "POST", { name: add.name.trim(), qty: Math.max(1, Number(add.qty) || 1), cost_price: parseMoney(add.cost) }), "품목을 추가했습니다.").then(
            (ok) => ok && setAdd({ name: "", qty: "1", cost: "" }),
          );
        }}
      >
        <input aria-label="추가할 품목" placeholder="품목 추가 (예: RTX 5070)" value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} />
        <input aria-label="수량" className="short" inputMode="numeric" value={add.qty} onChange={(e) => setAdd({ ...add, qty: e.target.value })} />
        <input aria-label="단가" className="mid" inputMode="numeric" placeholder="단가 (비우면 컴퓨존)" value={add.cost} onChange={(e) => setAdd({ ...add, cost: e.target.value })} />
        <button className="secondary">
          <Plus size={16} />
          추가
        </button>
      </form>
      {[...q.problems, ...q.compat.map((c) => `호환 확인 · ${c}`)].map((p) => (
        <p key={p} className="hud-warn">
          <AlertTriangle size={14} /> {p}
        </p>
      ))}
      <div className="quote-totals">
        <p>
          자재 소계<span>{money(q.totals.subtotal + q.totals.shipping)}</span>
        </p>
        <p>
          인건비<span>{money(q.totals.labor)}</span>
        </p>
        <p>
          공급가액<span>{money(q.totals.supply)}</span>
        </p>
        <p>
          부가세 (10%)<span>{money(q.totals.vat)}</span>
        </p>
        <p className="grand-total">
          최종 합계<strong>{money(q.totals.total)}</strong>
        </p>
      </div>
      <div className="quote-actions">
        <button className="secondary" onClick={() => onEdit(`${q.code} 견적에서 `)}>
          <MessageSquare size={16} />
          수정 지시
        </button>
        <button className="secondary" onClick={() => act(() => call(`/quotes/${q.id}/reprice`, "POST"), "컴퓨존 가격을 다시 조회했습니다.")}>
          <RefreshCw size={16} />
          가격 다시 조회
        </button>
        {q.status === "pending" && (
          <button className="secondary" onClick={() => act(() => call(`/quotes/${q.id}/reject`, "POST"), "반려했습니다.")}>
            반려
          </button>
        )}
        {approved ? (
          <button className="primary" onClick={() => downloadXlsx(q).then(() => setToast("견적서를 받았습니다."), (e) => setToast(e.message))}>
            <Download size={17} />
            견적서 받기 (엑셀)
          </button>
        ) : (
          <button className="primary" disabled={!q.ready} onClick={() => onApprove(q)}>
            <ShieldCheck size={17} />
            {q.ready ? "견적 승인" : q.missing ? `단가 확인 필요 ${q.missing}개` : q.problems[0] || "승인할 수 없음"}
          </button>
        )}
      </div>
      <p className="muted">
        단가는 그대로 견적서에 들어갑니다(마진 없음). 수량·단가 칸을 고치고 Enter 하면 저장되고, 고치면 다시 승인해야 합니다. 품목이 10줄을 넘으면 견적서 양식 줄이 자동으로 늘어납니다.
      </p>
    </>
  );
}

// ---------------------------------------------------------------- 재고

const KIND_GROUPS: { id: MoveKind; label: string }[] = [
  { id: "입고", label: "입고" },
  { id: "조립 사용", label: "조립 사용" },
  { id: "수리 사용", label: "수리 사용" },
  { id: "고객 반품", label: "고객 반품" },
  { id: "구매처 반품", label: "구매처 반품" },
  { id: "불량", label: "불량" },
  { id: "분실", label: "분실" },
  { id: "실사 증가", label: "실사 +" },
  { id: "실사 감소", label: "실사 -" },
];
const PLUS: MoveKind[] = ["입고", "고객 반품", "실사 증가"];
const NEEDS_CUSTOMER: MoveKind[] = ["조립 사용", "수리 사용"];
const STOCK_STATUS: Record<Part["status"], string> = { ok: "정상", low: "부족", out: "없음" };

async function customerId(name: string, customers: Customer[]): Promise<string | null> {
  const n = name.trim();
  if (!n) return null;
  const hit = customers.find((c) => c.name === n);
  if (hit) return hit.id;
  const c = await call<Customer>("/customers", "POST", { name: n });
  return c.id;
}

function MoveForm({ part, data, act }: { part: Part | null; data: State; act: Act }) {
  const [kind, setKind] = useState<MoveKind>("입고");
  const [f, setF] = useState({ qty: "1", cost: "", supplier: "", customer: "", note: "" });
  if (!part) return <p className="muted">왼쪽 표에서 부품을 고르면 입고·사용을 기록할 수 있습니다.</p>;
  const qty = Math.max(0, Number(f.qty) || 0);
  const after = part.qty + (PLUS.includes(kind) ? qty : -qty);
  const over = after < 0;
  return (
    <form
      className="hud-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!qty || over) return;
        if (NEEDS_CUSTOMER.includes(kind) && !f.customer.trim()) return;
        act(async () => {
          const cid = NEEDS_CUSTOMER.includes(kind) || kind === "고객 반품" ? await customerId(f.customer, data.inventory.customers) : null;
          await call("/moves", "POST", {
            part_id: part.id,
            kind,
            qty,
            unit_cost: kind === "입고" ? parseMoney(f.cost) : null,
            supplier: kind === "입고" || kind === "구매처 반품" ? f.supplier.trim() : "",
            customer_id: cid,
            note: f.note.trim(),
          });
        }, `${part.name} ${kind} ${qty}개 · 재고 ${part.qty} → ${after}개`).then((ok) => ok && setF({ qty: "1", cost: "", supplier: "", customer: f.customer, note: "" }));
      }}
    >
      <p className="form-target">
        {part.name}
        <small>
          {part.model || "모델명 없음"} · 현재 {part.qty}개 · 평균 매입가 {money(part.avg_cost || null)}
        </small>
      </p>
      <Chips label="기록 종류" value={kind} options={KIND_GROUPS} onChange={setKind} />
      <label>
        수량
        <input inputMode="numeric" value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} />
      </label>
      {kind === "입고" && (
        <>
          <label>
            입고 단가
            <input inputMode="numeric" placeholder="원" value={f.cost} onChange={(e) => setF({ ...f, cost: e.target.value })} />
          </label>
          <label>
            구매처
            <input value={f.supplier} onChange={(e) => setF({ ...f, supplier: e.target.value })} />
          </label>
        </>
      )}
      {kind === "구매처 반품" && (
        <label>
          구매처
          <input value={f.supplier} onChange={(e) => setF({ ...f, supplier: e.target.value })} />
        </label>
      )}
      {(NEEDS_CUSTOMER.includes(kind) || kind === "고객 반품") && (
        <label>
          고객{NEEDS_CUSTOMER.includes(kind) ? " (필수)" : ""}
          <input list="hud-customers" placeholder="이름 (없으면 새로 등록)" value={f.customer} onChange={(e) => setF({ ...f, customer: e.target.value })} />
          <datalist id="hud-customers">
            {data.inventory.customers.map((c) => (
              <option key={c.id} value={c.name} />
            ))}
          </datalist>
        </label>
      )}
      <label>
        메모
        <input placeholder="작업 내용·사유" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
      </label>
      <p className={over ? "hud-warn" : "muted"}>{over ? `재고가 ${part.qty}개라 ${qty}개를 뺄 수 없습니다.` : `기록 후 재고 ${part.qty} → ${after}개`}</p>
      <button className="primary" disabled={!qty || over || (NEEDS_CUSTOMER.includes(kind) && !f.customer.trim())}>
        <Plus size={16} />
        {kind} 기록
      </button>
    </form>
  );
}

function PartForm({ act, onDone }: { act: Act; onDone: () => void }) {
  const [f, setF] = useState({ name: "", model: "", category: "컴퓨터 부품", location: "", target: "" });
  return (
    <form
      className="hud-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!f.name.trim()) return;
        act(() => call("/parts", "POST", { ...f, name: f.name.trim(), model: f.model.trim(), target: Number(f.target) || 0 }), `${f.name.trim()}을(를) 등록했습니다.`).then((ok) => ok && onDone());
      }}
    >
      <label>
        부품명
        <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      </label>
      <label>
        모델명
        <input value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} />
      </label>
      <label>
        분류
        <input value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} />
      </label>
      <label>
        위치
        <input placeholder="예: A선반 2칸" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} />
      </label>
      <label>
        목표 수량
        <input inputMode="numeric" placeholder="보충할 때 맞출 수량 (참고)" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} />
      </label>
      <div className="form-row">
        <button type="button" className="secondary" onClick={onDone}>
          취소
        </button>
        <button className="primary">등록</button>
      </div>
    </form>
  );
}

export function StockPage({ data, act, setToast }: { data: State; act: Act; setToast: (s: string) => void }) {
  const inv = data.inventory;
  const [tab, setTab] = useState<"parts" | "moves">("parts");
  const [filter, setFilter] = useState<"all" | "low">("all");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<string>("");
  const [adding, setAdding] = useState(false);
  const [imp, setImp] = useState<{ file: File; ok: number; errors: number } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const parts = useMemo(() => {
    const s = q.trim().toLowerCase();
    return inv.parts.filter((p) => (filter === "all" || p.status !== "ok") && (!s || `${p.name} ${p.model} ${p.category} ${p.location}`.toLowerCase().includes(s)));
  }, [inv.parts, q, filter]);
  const part = inv.parts.find((p) => p.id === sel) || null;
  const moves = inv.moves.filter((m) => !sel || m.part_id === sel);
  const lowCount = inv.parts.filter((p) => p.status !== "ok").length;
  const value = inv.parts.reduce((s, p) => s + p.qty * (p.avg_cost || 0), 0);
  const dl = (path: string, name: string) => download(path, name).catch((e) => setToast(e.message));

  return (
    <div className="workspace">
      <div className="workspace-main">
        <Panel
          title={tab === "parts" ? "부품 재고" : "입출고 기록"}
          subtitle="INVENTORY CONTROL"
          action={<Chips label="재고 보기" value={tab} options={[{ id: "parts", label: "부품" }, { id: "moves", label: "기록" }]} onChange={setTab} />}
        >
          <div className="stock-summary">
            <p>
              <strong>{inv.parts.length}</strong>
              <span>부품 종류</span>
            </p>
            <p>
              <strong className={lowCount ? "alert" : ""}>{lowCount}</strong>
              <span>부족·없음 ({inv.low}개 이하)</span>
            </p>
            <p>
              <strong>{num(value)}</strong>
              <span>재고 금액 (평균 매입가)</span>
            </p>
          </div>
          <div className="toolbar">
            <label className="search">
              <Search size={15} />
              <input aria-label="부품 검색" placeholder="부품명·모델명·위치 검색" value={q} onChange={(e) => setQ(e.target.value)} />
            </label>
            {tab === "parts" && <Chips label="필터" value={filter} options={[{ id: "all", label: "전체" }, { id: "low", label: "부족" }]} onChange={setFilter} />}
            {sel && tab === "moves" && (
              <button className="secondary small" onClick={() => setSel("")}>
                {part?.name} 기록만 · 해제
              </button>
            )}
          </div>
          <div className="table-scroll">
            {tab === "parts" ? (
              <table className="stock-table">
                <thead>
                  <tr>
                    <th className="cell-left">부품</th>
                    <th className="cell-left">분류</th>
                    <th className="cell-left">위치</th>
                    <th>수량</th>
                    <th>목표</th>
                    <th>평균 매입가</th>
                    <th>판매가</th>
                    <th>상태</th>
                  </tr>
                </thead>
                <tbody>
                  {parts.map((p) => (
                    <tr key={p.id} className={(p.id === sel ? "selected " : "") + (p.status !== "ok" ? "warning-row" : "")} onClick={() => setSel(p.id)}>
                      <td className="cell-left">
                        <button className="row-link" onClick={() => setSel(p.id)}>
                          {p.name}
                        </button>
                        <small className="spec">{p.model}</small>
                      </td>
                      <td className="cell-left">{p.category}</td>
                      <td className="cell-left">{p.location || "-"}</td>
                      <td className={p.status !== "ok" ? "alert" : ""}>{p.qty}</td>
                      <td>{p.target || "-"}</td>
                      <td>{num(p.avg_cost || null)}</td>
                      <td>{num(p.sale_price)}</td>
                      <td>{STOCK_STATUS[p.status]}</td>
                    </tr>
                  ))}
                  {!parts.length && (
                    <tr>
                      <td colSpan={8} className="cell-left muted">
                        {inv.parts.length ? "조건에 맞는 부품이 없습니다." : "등록된 부품이 없습니다. 오른쪽에서 등록하거나 엑셀로 한 번에 올리세요."}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            ) : (
              <table className="stock-table">
                <thead>
                  <tr>
                    <th className="cell-left">날짜</th>
                    <th className="cell-left">부품</th>
                    <th className="cell-left">종류</th>
                    <th>수량</th>
                    <th>단가</th>
                    <th className="cell-left">고객 / 구매처</th>
                    <th className="cell-left">메모</th>
                  </tr>
                </thead>
                <tbody>
                  {moves.map((m) => (
                    <tr key={m.id} className={m.voided_at ? "voided" : ""}>
                      <td className="cell-left">{dot(m.date)}</td>
                      <td className="cell-left">{m.part_name}</td>
                      <td className="cell-left">
                        {m.kind}
                        {m.voided_at ? " (취소)" : m.edited ? " (수정됨)" : ""}
                      </td>
                      <td className={PLUS.includes(m.kind) ? "plus" : ""}>{m.kind === "단가 조정" ? "-" : (PLUS.includes(m.kind) ? "+" : "-") + m.qty}</td>
                      <td>{num(m.unit_cost)}</td>
                      <td className="cell-left">{m.customer_name || m.supplier || "-"}</td>
                      <td className="cell-left">{m.note || "-"}</td>
                    </tr>
                  ))}
                  {!moves.length && (
                    <tr>
                      <td colSpan={7} className="cell-left muted">
                        기록이 없습니다.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            )}
          </div>
          <div className="quote-actions stock-actions">
            <button className="secondary" onClick={() => dl("/inventory/xlsx?kind=template", "재고_등록양식.xlsx")}>
              <Download size={16} />
              등록 양식
            </button>
            <button className="secondary" onClick={() => fileRef.current?.click()}>
              <Upload size={16} />
              엑셀로 등록
            </button>
            <button className="secondary" onClick={() => dl("/inventory/xlsx?kind=moves", "입출고기록.xlsx")}>
              <Download size={16} />
              기록 받기
            </button>
            <button className="primary" onClick={() => dl("/inventory/xlsx?kind=parts", "재고현황.xlsx")}>
              <Download size={16} />
              재고 엑셀 받기
            </button>
            <input
              ref={fileRef}
              type="file"
              accept=".xlsx"
              hidden
              onChange={async (e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (!file) return;
                try {
                  const r = await uploadXlsx<{ ok: number; errors: number }>("/inventory/import", file);
                  setImp({ file, ok: r.ok, errors: r.errors });
                } catch (err) {
                  setToast(err instanceof Error ? err.message : "파일을 읽지 못했습니다.");
                }
              }}
            />
          </div>
          {imp && (
            <div className="import-bar">
              <span>
                {imp.file.name} · 등록 가능 {imp.ok}줄{imp.errors ? ` · 오류 ${imp.errors}줄(건너뜀)` : ""}
              </span>
              <button className="secondary small" onClick={() => setImp(null)}>
                취소
              </button>
              <button
                className="primary small"
                disabled={!imp.ok}
                onClick={() =>
                  act(async () => {
                    const r = await uploadXlsx<{ added: number }>("/inventory/import?commit=true", imp.file);
                    setToast(`${r.added}개 부품을 등록했습니다.`);
                  }).then((ok) => ok && setImp(null))
                }
              >
                {imp.ok}줄 등록
              </button>
            </div>
          )}
        </Panel>
      </div>
      <aside className="workspace-aside">
        <Panel
          title={adding ? "부품 등록" : "입출고 등록"}
          subtitle={adding ? "NEW PART" : "STOCK MOVEMENT"}
          action={
            !adding && (
              <button className="secondary small" onClick={() => setAdding(true)}>
                <Plus size={14} />
                부품 등록
              </button>
            )
          }
        >
          {adding ? <PartForm act={act} onDone={() => setAdding(false)} /> : <MoveForm part={part} data={data} act={act} />}
        </Panel>
        {part && !adding && (
          <button className="secondary" onClick={() => setTab("moves")}>
            {part.name} 기록 보기
          </button>
        )}
      </aside>
    </div>
  );
}

// ---------------------------------------------------------------- 입금

export function DepositsPage({ data, act }: { data: State; act: Act }) {
  const [f, setF] = useState({ name: "", note: "", amount: "", due: "" });
  const [show, setShow] = useState<"open" | "all">("open");
  const list = data.deposits.filter((d) => show === "all" || !d.paid_at);
  const unpaid = data.deposits.filter((d) => !d.paid_at);
  const sum = unpaid.reduce((s, d) => s + (d.amount || 0), 0);
  return (
    <div className="workspace">
      <div className="workspace-main">
        <Panel
          title="입금 확인"
          subtitle="RECEIVABLES"
          action={<Chips label="보기" value={show} options={[{ id: "open", label: "미입금" }, { id: "all", label: "전체" }]} onChange={setShow} />}
        >
          <div className="table-scroll">
            <table className="stock-table">
              <thead>
                <tr>
                  <th className="cell-left">거래처</th>
                  <th className="cell-left">내용</th>
                  <th>금액</th>
                  <th>입금 예정</th>
                  <th>상태</th>
                  <th aria-label="삭제" />
                </tr>
              </thead>
              <tbody>
                {list.map((d) => (
                  <tr key={d.id} className={!d.paid_at && d.due && d.due < data.today ? "warning-row" : ""}>
                    <td className="cell-left">{d.name}</td>
                    <td className="cell-left">{d.note || "-"}</td>
                    <td>{num(d.amount)}</td>
                    <td>{d.due ? dot(d.due) + (!d.paid_at && d.due < data.today ? " 지남" : "") : "-"}</td>
                    <td>
                      <button
                        className={"secondary small " + (d.paid_at ? "done" : "")}
                        onClick={() => act(() => call(`/deposits/${d.id}`, "PATCH", { paid: !d.paid_at }), d.paid_at ? "미입금으로 되돌렸습니다." : "입금 완료로 체크했습니다.")}
                      >
                        {d.paid_at ? (
                          <>
                            <CheckCheck size={14} /> {dot(d.paid_at)} 입금
                          </>
                        ) : (
                          "입금 확인"
                        )}
                      </button>
                    </td>
                    <td>
                      <button className="icon-btn" aria-label={`${d.name} 삭제`} onClick={() => act(() => call(`/deposits/${d.id}`, "DELETE"), "삭제했습니다.")}>
                        <Trash2 size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
                {!list.length && (
                  <tr>
                    <td colSpan={6} className="cell-left muted">
                      {show === "open" ? "미입금 건이 없습니다." : "기록이 없습니다."}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <form
            className="event-form line-add"
            onSubmit={(e) => {
              e.preventDefault();
              if (!f.name.trim()) return;
              act(() => call("/deposits", "POST", { name: f.name.trim(), note: f.note.trim(), amount: parseMoney(f.amount), due: f.due || null }), "입금 확인 목록에 추가했습니다.").then(
                (ok) => ok && setF({ name: "", note: "", amount: "", due: "" }),
              );
            }}
          >
            <input aria-label="거래처" placeholder="거래처" value={f.name} maxLength={30} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <input aria-label="내용" placeholder="내용" value={f.note} maxLength={60} onChange={(e) => setF({ ...f, note: e.target.value })} />
            <input aria-label="금액" className="mid" inputMode="numeric" placeholder="금액" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} />
            <input aria-label="입금 예정일" className="mid" type="date" value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} />
            <button className="primary">
              <Plus size={16} />
              추가
            </button>
          </form>
        </Panel>
      </div>
      <aside className="workspace-aside">
        <Panel title="미입금 요약" subtitle="OUTSTANDING">
          <div className="work-stats">
            <div>
              <strong>{String(unpaid.length).padStart(2, "0")}</strong>
              <span>미입금 건수</span>
            </div>
            <div>
              <strong className="small-num">{num(sum)}</strong>
              <span>미입금 합계 (원)</span>
            </div>
          </div>
          <p className="muted">대화로도 됩니다: “OO상사 120만원 금요일 입금 예정”, “OO상사 입금 확인”.</p>
        </Panel>
      </aside>
    </div>
  );
}
