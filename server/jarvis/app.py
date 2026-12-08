"""jarvis-api: 앱이 접속하는 유일한 진입점."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path
from datetime import date as _date
from typing import Annotated, Any, Literal
from urllib.parse import quote as urlquote

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field

from . import agent, db, gcal, inventory, pricing, quote, quote_form, store, stt

TOKEN = os.environ.get("JARVIS_TOKEN", "")
APP_DIST = Path(os.environ.get("JARVIS_APP_DIST", db.ROOT.parent / "design" / "app" / "dist"))
PC_DIST = Path(os.environ.get("JARVIS_PC_DIST", db.ROOT.parent / "web" / "dist"))  # 서버 컴퓨터용 HUD 화면
DATE = r"^\d{4}-\d{2}-\d{2}$"
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


def real_date(v: str | None) -> str | None:
    """형식(YYYY-MM-DD)뿐 아니라 실제로 있는 날짜인지 확인 (2026-13-45, 2026-02-30 거부)."""
    if v is None:
        return v
    try:
        _date.fromisoformat(v)
    except ValueError:
        raise ValueError("없는 날짜예요.") from None
    return v


Date = Annotated[str, Field(pattern=DATE), AfterValidator(real_date)]


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    agent.ensure_workspace()
    stt.preload()
    sync_task = asyncio.create_task(gcal.run_forever())
    yield
    sync_task.cancel()


app = FastAPI(title="JARVIS API", lifespan=lifespan)
chat_lock = asyncio.Lock()
_codex_cache: dict[str, Any] = {"at": 0.0, "value": None}


def auth(authorization: str = Header(default="")) -> None:
    """JARVIS_TOKEN이 설정된 경우에만 디바이스 토큰을 검사한다(로컬 개발은 생략)."""
    if TOKEN and authorization != f"Bearer {TOKEN}":
        raise HTTPException(401, "인증 토큰이 필요합니다.")


api = Depends(auth)


# ---------- 상태 ----------


@app.get("/api/health")
async def health() -> dict[str, Any]:
    if time.monotonic() - _codex_cache["at"] > 60 or _codex_cache["value"] is None:
        _codex_cache["value"] = await agent.codex_status()
        _codex_cache["at"] = time.monotonic()
    return {
        "ok": True,
        "time": db.now_iso(),
        "codex": _codex_cache["value"],
        "model": agent.CODEX_MODEL or "codex 기본값",
        "effort": agent.CODEX_EFFORT,
        "busy": chat_lock.locked(),
        "auth": bool(TOKEN),
    }


@app.get("/api/state", dependencies=[api])
def state(conversation: str | None = None) -> dict[str, Any]:
    inv = inventory.snapshot()
    quotes = quote.list_all()
    for q in quotes:  # 견적 품목 옆에 '재고 n개' 표시용
        for line in q["lines"]:
            p = inventory.match_stock(f"{line['name']} {line.get('product_name') or ''}", inv["parts"])
            line["stock"] = {"part_id": p["id"], "qty": p["qty"]} if p else None
    return {
        "today": db.now().date().isoformat(),
        "tasks": store.tasks(),
        "events": store.events(),
        "google": gcal.status(),
        "deposits": store.deposits(),
        "quotes": quotes,
        "issuers": quote_form.issuer_list(),
        "inventory": inv,
        "conversation": store.current_conversation(conversation),
        "saved": store.saved_conversations(),
    }


# ---------- 할 일 ----------


class Subtask(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    done: bool = False


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    due: Date | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    done: bool | None = None
    due: str | None = None
    reminder: str | None = None
    routine: Literal["", "daily", "weekdays", "weekly"] | None = None
    note: str | None = Field(default=None, max_length=4000)
    subtasks: list[Subtask] | None = None
    archived: bool | None = None
    deleted: bool | None = None


@app.post("/api/tasks", dependencies=[api])
def add_task(body: TaskIn) -> dict[str, Any]:
    return store.add_task(body.title, body.due)


@app.patch("/api/tasks/{tid}", dependencies=[api])
def patch_task(tid: str, body: TaskPatch) -> dict[str, Any]:
    fields: dict[str, Any] = body.model_dump(exclude_unset=True)
    if "subtasks" in fields:
        fields["subtasks"] = [s.model_dump() for s in body.subtasks or []]
    if "deleted" in fields:
        fields["deleted_at"] = db.now_iso() if fields.pop("deleted") else None
    if fields.get("due"):
        try:
            if not re.match(DATE, fields["due"]):
                raise ValueError
            real_date(fields["due"])
        except ValueError:
            raise HTTPException(422, "날짜가 올바르지 않습니다.")
    t = store.update_task(tid, **fields)
    if not t:
        raise HTTPException(404, "할 일을 찾을 수 없습니다.")
    return t


@app.delete("/api/tasks/{tid}", dependencies=[api])
def purge_task(tid: str) -> dict[str, bool]:
    db.execute("DELETE FROM tasks WHERE id = ?", (tid,))
    return {"ok": True}


# ---------- 일정 ----------


class EventIn(BaseModel):
    date: Date
    time: str = Field(pattern=TIME)
    title: str = Field(min_length=1, max_length=200)
    place: str | None = Field(default=None, max_length=100)


@app.post("/api/events", dependencies=[api])
def add_event(body: EventIn) -> dict[str, Any]:
    clash = store.overlaps(body.date, body.time)
    eid = store.add_event(body.date, body.time, body.title, body.place)
    db.audit("event.add", {"date": body.date, "time": body.time, "title": body.title, "by": "ui"})
    return {"id": eid, "overlaps": clash}


@app.delete("/api/events/{eid}", dependencies=[api])
def delete_event(eid: str) -> dict[str, bool]:
    e = store.delete_event(eid)
    if e:
        db.audit("event.delete", {"id": eid, "title": e["title"], "by": "ui"})
    return {"ok": True}


# ---------- 음성 인식 ----------

AUDIO_SUFFIX = {"audio/webm": ".webm", "audio/mp4": ".m4a", "audio/aac": ".aac", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mpeg": ".mp3"}


@app.get("/api/stt", dependencies=[api])
def stt_status() -> dict[str, Any]:
    return stt.status()


@app.post("/api/stt", dependencies=[api])
async def stt_transcribe(request: Request) -> dict[str, Any]:
    """본문 = 녹음 파일 그대로(Content-Type: audio/webm 등). 받아쓴 글자만 돌려주고 실행은 하지 않는다."""
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    suffix = AUDIO_SUFFIX.get(ctype)
    if not suffix:
        raise HTTPException(415, "지원하지 않는 녹음 형식이에요.")
    if int(request.headers.get("content-length") or 0) > stt.MAX_BYTES:
        raise HTTPException(413, "녹음 파일이 너무 커요.")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > stt.MAX_BYTES:
            raise HTTPException(413, "녹음 파일이 너무 커요.")
    try:
        res = await stt.transcribe(bytes(body), suffix)
    except RuntimeError as exc:
        raise HTTPException(422, str(exc))
    db.audit("stt", {"chars": len(res["text"]), "elapsed": res["elapsed"]})  # 내용은 남기지 않음
    return res


# ---------- 구글 캘린더 ----------


class GoogleConnect(BaseModel):
    origin: str = Field(max_length=100)


@app.get("/api/google", dependencies=[api])
def google_status() -> dict[str, Any]:
    return gcal.status()


@app.post("/api/google/connect", dependencies=[api])
def google_connect(body: GoogleConnect) -> dict[str, str]:
    try:
        return {"url": gcal.start(body.origin)}
    except gcal.GoogleError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/google/callback")  # 구글이 브라우저를 돌려보내는 주소. state(1회용)로 검증.
async def google_callback(state: str = "", code: str = "", error: str = "") -> Response:
    if error or not code:
        msg = "연결을 취소했어요." if error == "access_denied" else f"구글 연결 실패 ({error or '코드 없음'})"
        return HTMLResponse(_callback_page(msg), status_code=400)
    try:
        origin = await gcal.finish(state, code)
    except gcal.GoogleError as exc:
        return HTMLResponse(_callback_page(str(exc)), status_code=400)
    return RedirectResponse(f"{origin}/?google=connected", status_code=303)


def _callback_page(msg: str) -> str:
    from html import escape

    return (
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<body style="background:#000;color:#F5F5F7;font-family:-apple-system,sans-serif;padding:48px 24px">'
        f"<h2>구글 캘린더</h2><p>{escape(msg)}</p><p><a style=\"color:#F5F5F7\" href=\"/\">자비스로 돌아가기</a></p>"
    )


@app.post("/api/google/sync", dependencies=[api])
async def google_sync() -> dict[str, Any]:
    try:
        return await gcal.sync()
    except gcal.GoogleError as exc:
        raise HTTPException(502, str(exc))


@app.post("/api/google/disconnect", dependencies=[api])
async def google_disconnect() -> dict[str, bool]:
    await gcal.disconnect()
    return {"ok": True}


# ---------- 입금 ----------


class DepositIn(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=60)
    amount: int | None = Field(default=None, ge=0, le=999_999_999_999)
    due: Date | None = None


class DepositPatch(BaseModel):
    paid: bool


@app.post("/api/deposits", dependencies=[api])
def add_deposit(body: DepositIn) -> dict[str, Any]:
    return store.add_deposit(body.name, body.note, body.amount, body.due)


@app.patch("/api/deposits/{did}", dependencies=[api])
def patch_deposit(did: str, body: DepositPatch) -> dict[str, Any]:
    d = store.set_paid(did, body.paid)
    if not d:
        raise HTTPException(404, "입금 항목을 찾을 수 없습니다.")
    return d


@app.delete("/api/deposits/{did}", dependencies=[api])
def delete_deposit(did: str) -> dict[str, bool]:
    d = store.get_deposit(did)
    db.execute("DELETE FROM deposits WHERE id = ?", (did,))
    if d:
        db.audit("deposit.delete", {"name": d["name"], "amount": d["amount"]})
    return {"ok": True}


# ---------- 재고 ----------


def _inv(fn, *args, **kwargs):
    """inventory 검증 오류를 422로 바꿔 화면에 그대로 보여준다."""
    try:
        return fn(*args, **kwargs)
    except inventory.InventoryError as exc:
        raise HTTPException(422, str(exc))


Money = Annotated[int, Field(ge=0, le=999_999_999)]


class PartIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    model: str = Field(default="", max_length=120)
    category: str = Field(default="컴퓨터 부품", max_length=30)
    brand: str = Field(default="", max_length=60)
    location: str = Field(default="", max_length=60)
    target: int = Field(default=0, ge=0, le=100000)
    sale_price: Money | None = None


class PartPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=30)
    brand: str | None = Field(default=None, max_length=60)
    location: str | None = Field(default=None, max_length=60)
    target: int | None = Field(default=None, ge=0, le=100000)
    archived: bool | None = None


class PriceIn(BaseModel):
    avg_cost: Money | None = None
    sale_price: Money | None = None


class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    phone: str = Field(default="", max_length=30)
    memo: str = Field(default="", max_length=500)


class CustomerPatch(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    phone: str | None = Field(default=None, max_length=30)
    memo: str | None = Field(default=None, max_length=500)


MoveKind = Literal["입고", "조립 사용", "수리 사용", "고객 반품", "구매처 반품", "불량", "분실", "실사 증가", "실사 감소"]


class MoveIn(BaseModel):
    part_id: str
    kind: MoveKind
    qty: int = Field(ge=1, le=100000)
    unit_cost: Money | None = None
    supplier: str = Field(default="", max_length=60)
    customer_id: str | None = None
    note: str = Field(default="", max_length=500)
    date: Date | None = None


class MovePatch(BaseModel):
    kind: MoveKind | None = None
    qty: int | None = Field(default=None, ge=1, le=100000)
    unit_cost: Money | None = None
    supplier: str | None = Field(default=None, max_length=60)
    customer_id: str | None = None
    note: str | None = Field(default=None, max_length=500)
    date: Date | None = None


@app.post("/api/parts", dependencies=[api])
def add_part(body: PartIn) -> dict[str, Any]:
    return _inv(inventory.add_part, **body.model_dump())


@app.patch("/api/parts/{pid}", dependencies=[api])
def patch_part(pid: str, body: PartPatch) -> dict[str, Any]:
    return _inv(inventory.update_part, pid, **body.model_dump(exclude_unset=True))


@app.post("/api/parts/{pid}/prices", dependencies=[api])
def part_prices(pid: str, body: PriceIn) -> dict[str, Any]:
    return _inv(inventory.set_prices, pid, body.avg_cost, body.sale_price)


@app.get("/api/parts/{pid}/history", dependencies=[api])
def part_history(pid: str) -> list[dict[str, Any]]:
    return inventory.history("part", pid)


@app.post("/api/customers", dependencies=[api])
def add_customer(body: CustomerIn) -> dict[str, Any]:
    return _inv(inventory.add_customer, body.name, body.phone, body.memo)


@app.patch("/api/customers/{cid}", dependencies=[api])
def patch_customer(cid: str, body: CustomerPatch) -> dict[str, Any]:
    return _inv(inventory.update_customer, cid, **body.model_dump(exclude_unset=True))


@app.post("/api/moves", dependencies=[api])
def add_move(body: MoveIn) -> dict[str, Any]:
    d = body.model_dump()
    return _inv(inventory.add_move, d.pop("part_id"), d.pop("kind"), d.pop("qty"), **d)


@app.patch("/api/moves/{mid}", dependencies=[api])
def patch_move(mid: str, body: MovePatch) -> dict[str, Any]:
    return _inv(inventory.update_move, mid, **body.model_dump(exclude_unset=True))


@app.delete("/api/moves/{mid}", dependencies=[api])
def void_move(mid: str, reason: str = "") -> dict[str, bool]:
    _inv(inventory.void_move, mid, reason)
    return {"ok": True}


@app.get("/api/moves/{mid}/history", dependencies=[api])
def move_history(mid: str) -> list[dict[str, Any]]:
    return inventory.history("move", mid)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx(data: bytes, filename: str) -> Response:
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{urlquote(filename)}"})


@app.get("/api/inventory/xlsx", dependencies=[api])
def inventory_xlsx(kind: Literal["parts", "moves", "customer", "template"] = "parts", customer: str | None = None) -> Response:
    day = db.now().strftime("%Y-%m-%d")
    if kind == "template":
        return _xlsx(inventory.import_template(), "부품_등록_양식.xlsx")
    if kind == "moves":
        return _xlsx(inventory.export_moves(), f"입출고기록_{day}.xlsx")
    if kind == "customer":
        c = inventory.get_customer(customer or "")
        if not c:
            raise HTTPException(404, "고객을 찾을 수 없습니다.")
        return _xlsx(inventory.export_moves(c["id"]), f"사용이력_{c['name']}_{day}.xlsx")
    return _xlsx(inventory.export_parts(), f"부품재고_{day}.xlsx")


@app.post("/api/inventory/import", dependencies=[api])
async def inventory_import(request: Request, commit: bool = False) -> dict[str, Any]:
    """본문 = xlsx 파일 그대로. commit=false면 미리보기만."""
    data = await request.body()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "파일이 너무 커요(5MB 이하).")
    if commit:
        return _inv(inventory.commit_import, data)
    items = _inv(inventory.parse_import, data)
    return {"items": items, "ok": sum(1 for i in items if i["ok"]), "errors": sum(1 for i in items if not i["ok"])}


# ---------- 대화 ----------


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=60)
    saved: bool | None = None


@app.post("/api/conversations", dependencies=[api])
def new_conversation() -> dict[str, Any]:
    # 메시지 없는 빈 대화가 쌓이지 않게 정리
    db.execute("DELETE FROM conversations WHERE saved = 0 AND id NOT IN (SELECT DISTINCT conversation_id FROM messages WHERE conversation_id IS NOT NULL)")
    return store.new_conversation()


@app.patch("/api/conversations/{cid}", dependencies=[api])
def patch_conversation(cid: str, body: ConversationPatch) -> dict[str, Any]:
    if not store.conversation(cid):
        raise HTTPException(404, "대화를 찾을 수 없습니다.")
    if body.title is not None:
        db.execute("UPDATE conversations SET title = ? WHERE id = ?", (body.title.strip(), cid))
    if body.saved is not None:
        db.execute("UPDATE conversations SET saved = ? WHERE id = ?", (int(body.saved), cid))
    return store.conversation(cid)  # type: ignore[return-value]


@app.delete("/api/conversations/{cid}", dependencies=[api])
def delete_conversation(cid: str) -> dict[str, bool]:
    db.execute("DELETE FROM messages WHERE conversation_id = ?", (cid,))
    db.execute("DELETE FROM conversations WHERE id = ?", (cid,))
    return {"ok": True}


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/chat", dependencies=[api])
async def chat(body: ChatIn) -> StreamingResponse:
    text = body.text.strip()
    conv = store.current_conversation(body.conversation_id)
    cid = conv["id"]

    async def stream():
        yield sse("conversation", {"id": cid})
        if chat_lock.locked():
            yield sse("status", {"text": "이전 요청을 처리하는 중이에요"})
        async with chat_lock:
            prompt = agent.build_prompt(text, cid)
            store.add_message(cid, "user", text)
            yield sse("status", {"text": "생각 중"})
            started = time.monotonic()
            try:
                result: dict[str, Any] | None = None
                async for ev in agent.run_codex(prompt):
                    if "status" in ev:
                        yield sse("status", {"text": ev["status"]})
                    else:
                        result = ev
                assert result is not None
                final = result["final"]
                reply = str(final.get("reply") or "").strip() or "처리했어요."
                outcomes: list[dict[str, Any]] = []
                async for ev in agent.execute_all(final.get("actions") or [], cid):
                    if "status" in ev:
                        yield sse("status", {"text": ev["status"]})
                    else:
                        outcomes = ev["outcomes"]
                elapsed = round(time.monotonic() - started, 1)
                choices = [str(c).strip()[:40] for c in (final.get("choices") or []) if str(c).strip()][:6]
                meta = {"actions": outcomes, "elapsed": elapsed, **({"choices": choices} if choices else {})}
                store.add_message(cid, "assistant", reply, meta)
                db.audit("chat", {"text": text[:200], "actions": outcomes, "elapsed": elapsed, "usage": result.get("usage")})
                yield sse("reply", {"text": reply, "meta": meta})
            except Exception as exc:  # noqa: BLE001
                msg = str(exc) or exc.__class__.__name__
                db.audit("chat.error", {"text": text[:200], "error": msg})
                store.add_message(cid, "assistant", f"요청을 처리하지 못했어요. {msg}", {"error": True})
                yield sse("error", {"text": msg})
            yield sse("done", {})

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- 견적 / 승인 ----------


def _quote_or_404(qid: str) -> dict[str, Any]:
    q = quote.load(qid)
    if not q:
        raise HTTPException(404, "견적을 찾을 수 없습니다.")
    return q


class QuotePatch(BaseModel):
    title: str | None = Field(default=None, max_length=60)
    customer: str | None = Field(default=None, max_length=100)
    margin_pct: str | None = None
    shipping: int | None = Field(default=None, ge=0)
    issuer: Literal["csinfo", "cstech"] | None = None
    valid_days: int | None = Field(default=None, ge=1, le=365)
    reference: str | None = Field(default=None, max_length=60)


class ProductPick(BaseModel):
    product_no: str = Field(pattern=r"^\d{1,12}$")
    name: str = Field(max_length=300)
    price: int = Field(gt=0)
    in_stock: bool = True
    url: str = Field(max_length=300)
    spec: str = Field(default="", max_length=300)
    fetched_at: str


class LinePatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    qty: int | None = Field(default=None, ge=1, le=10000)
    cost_price: int | None = Field(default=None, ge=0)
    clear_cost: bool = False
    product: ProductPick | None = None  # 컴퓨존 후보에서 고른 상품


class LineIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    qty: int = Field(default=1, ge=1, le=10000)
    cost_price: int | None = Field(default=None, ge=0)


def _reopen(qid: str) -> None:
    """확정된 견적을 수정하면 다시 승인 대기로 돌린다."""
    db.execute("UPDATE quotes SET status = 'pending', decided_at = NULL WHERE id = ?", (qid,))


@app.patch("/api/quotes/{qid}", dependencies=[api])
def patch_quote(qid: str, body: QuotePatch) -> dict[str, Any]:
    before = _quote_or_404(qid)
    if body.title is not None:
        db.execute("UPDATE quotes SET title = ? WHERE id = ?", (body.title.strip() or None, qid))
    if body.customer is not None:
        db.execute("UPDATE quotes SET customer = ? WHERE id = ?", (body.customer.strip() or "고객 미지정", qid))
    if body.margin_pct is not None:
        try:
            m = Decimal(body.margin_pct).quantize(Decimal("0.01"))
        except InvalidOperation:
            raise HTTPException(422, "마진율이 숫자가 아닙니다.")
        if not (Decimal(-50) <= m <= Decimal(300)):
            raise HTTPException(422, "마진율 범위를 벗어났습니다.")
        db.execute("UPDATE quotes SET margin_pct = ? WHERE id = ?", (str(m), qid))
    if body.shipping is not None:
        if body.shipping and not before["shipping"] and len(before["lines"]) >= quote.MAX_LINES:
            raise HTTPException(422, f"품목이 {quote.MAX_LINES}줄이라 배송비 줄을 더 넣을 수 없어요.")
        db.execute("UPDATE quotes SET shipping = ? WHERE id = ?", (body.shipping, qid))
    if body.issuer is not None:
        db.execute("UPDATE quotes SET issuer = ? WHERE id = ?", (body.issuer, qid))
    if body.valid_days is not None:
        db.execute("UPDATE quotes SET valid_days = ? WHERE id = ?", (body.valid_days, qid))
    if body.reference is not None:
        db.execute("UPDATE quotes SET reference = ? WHERE id = ?", (body.reference.strip() or None, qid))
    after = _quote_or_404(qid)
    changed = {k: [before[k], after[k]] for k in ("title", "customer", "margin_pct", "shipping", "issuer", "valid_days", "reference") if before[k] != after[k]}
    if changed:
        _reopen(qid)
        db.audit("quote.edit", {"id": qid, "code": before["code"], "changed": changed, "total": [before["totals"]["total"], after["totals"]["total"]]})
    return _quote_or_404(qid)


@app.patch("/api/quotes/{qid}/lines/{lid}", dependencies=[api])
def patch_line(qid: str, lid: str, body: LinePatch) -> dict[str, Any]:
    before = _quote_or_404(qid)
    old = next((x for x in before["lines"] if x["id"] == lid), None)
    if not old:
        raise HTTPException(404, "품목을 찾을 수 없습니다.")
    if body.name is not None and body.name.strip():
        db.execute("UPDATE quote_lines SET name = ? WHERE id = ? AND quote_id = ?", (body.name.strip(), lid, qid))
    if body.qty is not None:
        db.execute("UPDATE quote_lines SET qty = ? WHERE id = ? AND quote_id = ?", (body.qty, lid, qid))
    manual = "product_no = NULL, product_name = NULL, product_url = NULL, price_at = NULL, warn = NULL"
    if body.product is not None:
        if not db.rows("SELECT 1 FROM quote_lines WHERE id = ? AND quote_id = ?", (lid, qid)):
            raise HTTPException(404, "품목을 찾을 수 없습니다.")
        if not str(body.product.url).startswith("https://www.compuzone.co.kr/"):
            raise HTTPException(422, "컴퓨존 상품 주소가 아닙니다.")
        pricing.apply_product(lid, body.product.model_dump(), body.product.fetched_at)
    elif body.clear_cost:
        db.execute(f"UPDATE quote_lines SET cost_price = NULL, source = NULL, {manual} WHERE id = ? AND quote_id = ?", (lid, qid))
    elif body.cost_price is not None:
        db.execute(
            f"UPDATE quote_lines SET cost_price = ?, source = '직접 입력', {manual} WHERE id = ? AND quote_id = ?",
            (body.cost_price or None, lid, qid),
        )
    _reopen(qid)
    after = _quote_or_404(qid)
    new = next(x for x in after["lines"] if x["id"] == lid)
    db.audit("quote.line", {
        "id": qid, "code": before["code"], "line": old["name"],
        "changed": {k: [old[k], new[k]] for k in ("name", "qty", "cost_price", "product_name") if old[k] != new[k]},
        "total": [before["totals"]["total"], after["totals"]["total"]],
    })
    return after


@app.post("/api/quotes/{qid}/lines", dependencies=[api])
def add_line(qid: str, body: LineIn) -> dict[str, Any]:
    q = _quote_or_404(qid)
    if quote.form_lines(q) >= quote.MAX_LINES:
        raise HTTPException(422, f"견적서는 최대 {quote.MAX_LINES}줄이에요" + (" (배송비 포함)" if q["shipping"] else "") + ".")
    db.execute(
        "INSERT INTO quote_lines (id, quote_id, position, name, qty, cost_price, source) VALUES (?,?,?,?,?,?,?)",
        (db.new_id(), qid, len(q["lines"]), body.name.strip(), body.qty, body.cost_price or None, "직접 입력" if body.cost_price else None),
    )
    _reopen(qid)
    db.audit("quote.line_add", {"id": qid, "code": q["code"], "line": body.name.strip(), "qty": body.qty, "cost_price": body.cost_price})
    return _quote_or_404(qid)


@app.delete("/api/quotes/{qid}/lines/{lid}", dependencies=[api])
def delete_line(qid: str, lid: str) -> dict[str, Any]:
    q = _quote_or_404(qid)
    old = next((x for x in q["lines"] if x["id"] == lid), None)
    db.execute("DELETE FROM quote_lines WHERE id = ? AND quote_id = ?", (lid, qid))
    _reopen(qid)
    if old:
        db.audit("quote.line_delete", {"id": qid, "code": q["code"], "line": old["name"], "qty": old["qty"], "cost_price": old["cost_price"]})
    return _quote_or_404(qid)


@app.post("/api/quotes/{qid}/reprice", dependencies=[api])
async def reprice(qid: str, force: bool = True) -> dict[str, Any]:
    """컴퓨존 가격 다시 조회: 컴퓨존에서 가져온 라인 + 빈 라인. 직접 입력한 단가는 그대로."""
    _quote_or_404(qid)
    async for _ in pricing.fill_quote(qid, force=force, only_missing=False):
        pass
    return _quote_or_404(qid)


@app.get("/api/prices/search", dependencies=[api])
async def price_search(q: str, force: bool = False) -> dict[str, Any]:
    try:
        return await pricing.search(q, force)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))


@app.post("/api/quotes/{qid}/approve", dependencies=[api])
def approve(qid: str) -> dict[str, Any]:
    q = _quote_or_404(qid)
    if q["problems"]:
        raise HTTPException(409, " · ".join(q["problems"]))
    if not q["ready"]:
        raise HTTPException(409, f"단가 확인이 필요한 품목이 {q['missing']}개 있어 승인할 수 없습니다.")
    db.execute("UPDATE quotes SET status = 'approved', decided_at = ? WHERE id = ?", (db.now_iso(), qid))
    db.audit("quote.approve", {"id": qid, "code": q["code"], "total": q["totals"]["total"]})
    return _quote_or_404(qid)


@app.post("/api/quotes/{qid}/reject", dependencies=[api])
def reject(qid: str) -> dict[str, Any]:
    q = _quote_or_404(qid)
    db.execute("UPDATE quotes SET status = 'rejected', decided_at = ? WHERE id = ?", (db.now_iso(), qid))
    db.audit("quote.reject", {"id": qid, "code": q["code"]})
    return _quote_or_404(qid)


@app.delete("/api/quotes/{qid}", dependencies=[api])
def delete_quote(qid: str) -> dict[str, bool]:
    q = _quote_or_404(qid)
    db.execute("DELETE FROM quotes WHERE id = ?", (qid,))
    db.audit("quote.delete", {"id": qid, "code": q["code"]})
    return {"ok": True}


@app.get("/api/quotes/{qid}/xlsx", dependencies=[api])
def quote_xlsx(qid: str) -> Response:
    q = _quote_or_404(qid)
    if q["status"] != "approved":
        raise HTTPException(409, "승인된 견적만 파일로 받을 수 있습니다.")
    out_dir = db.DATA_DIR / "quotes"
    # 지난번 파일과 내용이 같으면 저장해 둔 같은 파일을 준다. 바뀌었으면 새로 만들고, 이름이 겹칠 때만 '수정N'.
    fp = quote_form.fingerprint(q)
    if q.get("file_name") and q.get("file_for") == fp and (out_dir / q["file_name"]).exists():
        return _xlsx((out_dir / q["file_name"]).read_bytes(), q["file_name"])
    try:
        data, warnings = quote_form.fill(q)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    name = quote_form.save(q, data)
    db.execute("UPDATE quotes SET file_name = ?, file_for = ? WHERE id = ?", (name, fp, qid))
    db.audit("quote.export", {"id": qid, "code": q["code"], "file": name, "warnings": warnings})
    return _xlsx(data, name)


# 서버 컴퓨터용 HUD 화면(web/dist) → /pc/ , 휴대폰 앱(design/app/dist) → /
if PC_DIST.is_dir() and (PC_DIST / "index.html").exists():

    @app.get("/pc", include_in_schema=False)
    def pc_redirect() -> Response:
        return RedirectResponse("/pc/", status_code=307)

    app.mount("/pc", StaticFiles(directory=PC_DIST, html=True), name="pc")

if APP_DIST.is_dir() and (APP_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=APP_DIST, html=True), name="app")
