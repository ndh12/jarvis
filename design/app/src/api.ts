export type Subtask = { title: string; done: boolean };
export type Task = {
  id: string;
  title: string;
  done: boolean;
  created_at: string;
  due: string | null;
  reminder: string | null;
  routine: "daily" | "weekdays" | "weekly" | null;
  note: string | null;
  subtasks: Subtask[];
  archived: boolean;
  deleted_at: string | null;
  done_at: string | null;
};
/** time이 ""이면 종일 일정. origin: 자비스에서 만들었는지, 구글 캘린더에서 가져왔는지 */
export type CalEvent = { id: string; date: string; time: string; title: string; place: string | null; origin: "jarvis" | "google" };
export type GoogleStatus = {
  configured: boolean;
  connected: boolean;
  account: string | null;
  needs_reconnect: boolean;
  last_sync: string | null;
  error: string | null;
};
export type Deposit = {
  id: string;
  name: string;
  note: string;
  amount: number | null;
  due: string | null;
  paid_at: string | null;
  created_at: string;
};
export type PriceItem = { name: string; price: number | null; in_stock: boolean; url: string };
export type ActionResult = {
  type: string;
  ok: boolean;
  text: string;
  id?: string;
  pending?: boolean;
  items?: PriceItem[];
  fetched_at?: string;
};
export type Product = { product_no: string; name: string; price: number | null; in_stock: boolean; url: string; spec: string };
export type PriceSearch = { products: Product[]; fetched_at: string; cached: boolean };
export type Message = {
  id: number | string;
  role: "user" | "assistant";
  text: string;
  meta?: { actions?: ActionResult[]; elapsed?: number; error?: boolean; choices?: string[] } | null;
};
export type Conversation = { id: string; title: string; saved: boolean; messages: Message[] };
export type SavedConversation = { id: string; title: string; updated_at: string; preview: string };
export type QuoteLine = {
  id: string;
  name: string;
  qty: number;
  cost_price: number | null;
  unit_price: number | null;
  amount: number | null;
  source: string | null;
  flag: string | null;
  warn: string | null;
  product_no: string | null;
  product_name: string | null;
  product_url: string | null;
  kind_label: string | null;
  price_at: string | null;
  stock?: { part_id: string; qty: number } | null;
};
export type Quote = {
  id: string;
  code: string;
  title: string | null;
  customer: string;
  margin_pct: string;
  shipping: number;
  status: "pending" | "approved" | "rejected";
  created_at: string;
  lines: QuoteLine[];
  totals: { subtotal: number; labor: number; shipping: number; supply: number; vat: number; total: number };
  missing: number;
  ready: boolean;
  vat_rate: number;
  issuer: string | null;
  valid_days: number;
  reference: string | null;
  labor: { name: string; qty: number; unit_price: number; amount: number }[];
  compat: string[];
  problems: string[];
  file_name: string | null;
};
export type Issuer = { id: string; name: string; full_name: string };
export type Part = {
  id: string;
  name: string;
  model: string;
  category: string;
  brand: string;
  location: string;
  target: number;
  sale_price: number | null;
  archived: boolean;
  created_at: string;
  qty: number;
  avg_cost: number;
  status: "ok" | "low" | "out";
};
export type Customer = { id: string; name: string; phone: string; memo: string; created_at: string };
export type MoveKind = "입고" | "조립 사용" | "수리 사용" | "고객 반품" | "구매처 반품" | "불량" | "분실" | "실사 증가" | "실사 감소" | "단가 조정";
export type StockMove = {
  id: string;
  part_id: string;
  part_name: string;
  part_model: string;
  kind: MoveKind;
  qty: number;
  unit_cost: number | null;
  supplier: string;
  customer_id: string | null;
  customer_name: string | null;
  note: string;
  date: string;
  created_at: string;
  updated_at: string | null;
  voided_at: string | null;
  by: string;
  edited: boolean;
};
export type Inventory = { parts: Part[]; customers: Customer[]; moves: StockMove[]; low: number };
export type HistoryEntry = { id: number; ts: string; action: "edit" | "void" | "price"; before: Record<string, unknown> | null; after: Record<string, unknown> | null };
export type ImportItem = { row: number; name: string; model: string; qty?: number; cost?: number | null; ok: boolean; error: string | null };

export type State = {
  today: string;
  tasks: Task[];
  events: CalEvent[];
  deposits: Deposit[];
  quotes: Quote[];
  issuers: Issuer[];
  inventory: Inventory;
  conversation: Conversation;
  saved: SavedConversation[];
  google: GoogleStatus;
};

const TOKEN_KEY = "jarvis.token";
// 주소에 ?token=... 으로 처음 들어오면 저장하고 주소에서는 지운다(구글 연결 후 돌아와도 유지, 화면에 노출 안 됨).
{
  const p = new URLSearchParams(location.search);
  const t = p.get("token");
  if (t) {
    localStorage.setItem(TOKEN_KEY, t);
    p.delete("token");
    history.replaceState(null, "", location.pathname + (p.toString() ? `?${p}` : ""));
  }
}
const token = () => localStorage.getItem(TOKEN_KEY) || "";

function headers(json = false): Record<string, string> {
  const h: Record<string, string> = {};
  if (json) h["Content-Type"] = "application/json";
  const t = token();
  if (t) h.Authorization = `Bearer ${t}`;
  return h;
}

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function fail(res: Response): Promise<never> {
  let msg = `요청 실패 (${res.status})`;
  try {
    const j = await res.json();
    if (typeof j.detail === "string") msg = j.detail;
  } catch {
    /* 본문이 JSON이 아님 */
  }
  throw new ApiError(msg, res.status);
}

export async function call<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch("/api" + path, {
    method,
    headers: headers(body !== undefined),
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) await fail(res);
  return res.json() as Promise<T>;
}

/** /api/chat SSE 스트림을 읽어 이벤트마다 콜백을 부른다. */
export async function chat(text: string, conversationId: string, on: (event: string, data: any) => void) {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: headers(true),
    body: JSON.stringify({ text, conversation_id: conversationId }),
  });
  if (!res.ok || !res.body) await fail(res);
  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      let event = "message";
      let data = "";
      for (const line of chunk.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      try {
        on(event, data ? JSON.parse(data) : {});
      } catch {
        on(event, {});
      }
    }
  }
}

export type SttResult = { text: string; raw: string; elapsed: number };
export type SttStatus = { available: boolean; status: string; error: string | null; model: string };

/** 녹음 파일을 로컬 Whisper로 받아쓴다. 실행은 하지 않는다. */
export async function transcribe(blob: Blob): Promise<SttResult> {
  const res = await fetch("/api/stt", {
    method: "POST",
    headers: { ...headers(), "Content-Type": blob.type.split(";")[0] || "audio/webm" },
    body: blob,
  });
  if (!res.ok) await fail(res);
  return res.json();
}

/** 인증 헤더를 붙여 파일을 받는다. 파일 이름은 서버가 정한 것(Content-Disposition)을 우선 쓴다. */
export async function download(path: string, fallbackName: string) {
  const res = await fetch("/api" + path, { headers: headers() });
  if (!res.ok) await fail(res);
  const cd = res.headers.get("content-disposition") || "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = m ? decodeURIComponent(m[1]) : fallbackName;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const downloadXlsx = (q: Quote) => download(`/quotes/${q.id}/xlsx`, `견적서_${q.customer}_${q.code}.xlsx`);

/** 엑셀 파일을 그대로 올린다 (재고 일괄 등록). */
export async function uploadXlsx<T>(path: string, file: File): Promise<T> {
  const res = await fetch("/api" + path, { method: "POST", headers: { ...headers(), "Content-Type": "application/octet-stream" }, body: file });
  if (!res.ok) await fail(res);
  return res.json();
}
