"""부품 재고 (ERP 기획서 1차 범위).

원칙
- 재고 수량·평균 매입가는 저장하지 않고 기록(stock_moves)을 날짜순으로 다시 계산한다.
  그래서 과거 기록을 고쳐도 수량과 단가가 항상 기록과 맞는다.
- 어느 시점에서든 재고가 마이너스가 되는 기록은 받지 않는다(출고·수정·삭제 모두).
- 평균 매입가는 이동평균: 입고 때 (기존 평균×기존 수량 + 입고 단가×입고 수량) / 합계 수량.
  가격 수정으로 평균 매입가를 바꾸면 '단가 조정' 기록이 남고, 그 뒤 입고부터 새 값 기준으로 계산한다.
- 기록 수정·삭제와 부품 정보·가격 수정은 전후 내용을 inv_history에 남긴다.
"""

from __future__ import annotations

import io
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from . import db

LOW = 3  # 이 수량 이하이면 부족 경고 (기획서 §5)
ADJUST = "단가 조정"
# 처리 유형 → 재고 증감 방향
KINDS: dict[str, int] = {
    "입고": 1,
    "조립 사용": -1,
    "수리 사용": -1,
    "고객 반품": 1,
    "구매처 반품": -1,
    "불량": -1,
    "분실": -1,
    "실사 증가": 1,
    "실사 감소": -1,
    ADJUST: 0,
}
USE_KINDS = ("조립 사용", "수리 사용")  # 고객 필수
ADJUST_KINDS = ("고객 반품", "구매처 반품", "불량", "분실", "실사 증가", "실사 감소")
CATEGORIES = ("컴퓨터 부품", "복사기 부품", "기타")


class InventoryError(ValueError):
    """사용자에게 그대로 보여줄 수 있는 검증 오류."""


# ---------- 계산 ----------


def _won(d: Decimal) -> int:
    return int(d.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def replay(moves: list[dict[str, Any]]) -> dict[str, Any]:
    """한 부품의 기록(날짜순)을 처음부터 계산한다. 마이너스가 되면 InventoryError."""
    qty = 0
    avg = Decimal(0)
    for m in moves:
        if m.get("voided_at"):
            continue
        sign = KINDS.get(m["kind"])
        if sign is None:
            raise InventoryError(f"알 수 없는 처리 유형이에요: {m['kind']}")
        if sign == 0:  # 단가 조정
            avg = Decimal(m["unit_cost"] or 0)
            continue
        delta = sign * int(m["qty"])
        if qty + delta < 0:
            raise InventoryError(
                f"{m['date']} {m['kind']} {m['qty']}개: 그 시점 재고({qty}개)를 넘어요. 수량과 이전 기록을 확인해 주세요."
            )
        if m["kind"] == "입고" and m.get("unit_cost") is not None and delta > 0:
            avg = (avg * qty + Decimal(m["unit_cost"]) * delta) / (qty + delta)
        qty += delta
    return {"qty": qty, "avg_cost": _won(avg)}


def status_of(qty: int) -> str:
    return "out" if qty <= 0 else "low" if qty <= LOW else "ok"


# ---------- 조회 ----------


def _moves_of(part_id: str) -> list[dict[str, Any]]:
    return db.rows("SELECT * FROM stock_moves WHERE part_id = ? ORDER BY date, seq", (part_id,))


def parts(include_archived: bool = True) -> list[dict[str, Any]]:
    """부품 목록 + 현재 수량·평균 매입가·상태."""
    all_moves = db.rows("SELECT * FROM stock_moves ORDER BY date, seq")
    by_part: dict[str, list[dict[str, Any]]] = {}
    for m in all_moves:
        by_part.setdefault(m["part_id"], []).append(m)
    out = []
    for p in db.rows("SELECT * FROM parts ORDER BY category, name"):
        if p["archived"] and not include_archived:
            continue
        try:
            calc = replay(by_part.get(p["id"], []))
        except InventoryError:  # 저장된 기록은 항상 검증을 거치지만, 만약을 위해 화면은 깨지지 않게
            calc = {"qty": 0, "avg_cost": 0}
        out.append(_part_out(p, calc))
    return out


def _part_out(p: dict[str, Any], calc: dict[str, Any]) -> dict[str, Any]:
    return {**p, "archived": bool(p["archived"]), **calc, "status": status_of(calc["qty"])}


def get_part(pid: str) -> dict[str, Any] | None:
    found = db.rows("SELECT * FROM parts WHERE id = ?", (pid,))
    if not found:
        return None
    return _part_out(found[0], replay(_moves_of(pid)))


def customers() -> list[dict[str, Any]]:
    return db.rows("SELECT * FROM customers ORDER BY name")


def get_customer(cid: str) -> dict[str, Any] | None:
    found = db.rows("SELECT * FROM customers WHERE id = ?", (cid,))
    return found[0] if found else None


def moves(limit: int = 500) -> list[dict[str, Any]]:
    """최근 기록 (화면용, 최신 먼저). 부품명·고객명을 붙인다."""
    rows = db.rows(
        "SELECT m.*, p.name AS part_name, p.model AS part_model, c.name AS customer_name"
        " FROM stock_moves m JOIN parts p ON p.id = m.part_id LEFT JOIN customers c ON c.id = m.customer_id"
        " ORDER BY m.date DESC, m.seq DESC LIMIT ?",
        (limit,),
    )
    edited = {r["entity_id"] for r in db.rows("SELECT DISTINCT entity_id FROM inv_history WHERE entity = 'move'")}
    for r in rows:
        r["edited"] = r["id"] in edited
    return rows


def history(entity: str, entity_id: str) -> list[dict[str, Any]]:
    out = []
    for h in db.rows("SELECT * FROM inv_history WHERE entity = ? AND entity_id = ? ORDER BY id DESC", (entity, entity_id)):
        out.append({**h, "before": json.loads(h["before"]) if h["before"] else None, "after": json.loads(h["after"]) if h["after"] else None})
    return out


def snapshot() -> dict[str, Any]:
    """앱 상태(/api/state)에 들어가는 재고 묶음."""
    return {"parts": parts(), "customers": customers(), "moves": moves(), "low": LOW}


# ---------- 이름으로 찾기 (대화·견적 연동) ----------


def _norm(s: str | None) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", (s or "").lower())


def find_part(text: str, candidates: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """부품명 또는 모델명이 정확히(공백·기호 무시) 같은 부품. 여럿이면 None."""
    key = _norm(text)
    if not key:
        return None
    pool = candidates if candidates is not None else parts(include_archived=False)
    hits = [p for p in pool if not p["archived"] and key in (_norm(p["name"]), _norm(p["model"]))]
    return hits[0] if len(hits) == 1 else None


def match_stock(text: str, pool: list[dict[str, Any]]) -> dict[str, Any] | None:
    """견적 품목 글자 안에 모델명(4자 이상)이 들어 있는 부품. 견적 화면의 '재고 n개' 표시용."""
    t = _norm(text)
    if not t:
        return None
    hits = [p for p in pool if not p["archived"] and len(_norm(p["model"])) >= 4 and _norm(p["model"]) in t]
    if not hits:
        hits = [p for p in pool if not p["archived"] and _norm(p["name"]) == t]
    return max(hits, key=lambda p: len(_norm(p["model"]))) if hits else None


def find_customer(name: str) -> dict[str, Any] | None:
    key = _norm(name)
    hits = [c for c in customers() if _norm(c["name"]) == key]
    return hits[0] if hits else None


# ---------- 부품 / 고객 ----------


def _clean(v: Any, n: int = 200) -> str:
    return str(v or "").strip()[:n]


def _log(entity: str, entity_id: str, action: str, before: Any, after: Any) -> None:
    db.execute(
        "INSERT INTO inv_history (ts, entity, entity_id, action, before, after) VALUES (?,?,?,?,?,?)",
        (
            db.now_iso(), entity, entity_id, action,
            json.dumps(before, ensure_ascii=False) if before is not None else None,
            json.dumps(after, ensure_ascii=False) if after is not None else None,
        ),
    )


def add_part(
    name: str, model: str = "", category: str = "", brand: str = "", location: str = "",
    target: int = 0, sale_price: int | None = None, by: str = "ui",
) -> dict[str, Any]:
    name, model = _clean(name, 120), _clean(model, 120)
    if not name:
        raise InventoryError("부품명을 입력해 주세요.")
    if model and any(_norm(p["model"]) == _norm(model) for p in db.rows("SELECT model FROM parts WHERE model != ''")):
        raise InventoryError(f"같은 모델({model})이 이미 등록돼 있어요.")
    pid = db.new_id()
    db.execute(
        "INSERT INTO parts (id, name, model, category, brand, location, target, sale_price, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (pid, name, model, _clean(category, 30) or "컴퓨터 부품", _clean(brand, 60), _clean(location, 60),
         max(0, int(target or 0)), sale_price if sale_price and sale_price > 0 else None, db.now_iso()),
    )
    db.audit("part.add", {"id": pid, "name": name, "model": model, "by": by})
    return get_part(pid)  # type: ignore[return-value]


PART_FIELDS = ("name", "model", "category", "brand", "location", "target", "archived")


def update_part(pid: str, **fields: Any) -> dict[str, Any]:
    p = get_part(pid)
    if not p:
        raise InventoryError("부품을 찾을 수 없어요.")
    sets: dict[str, Any] = {}
    for k in PART_FIELDS:
        if k not in fields or fields[k] is None:
            continue
        v = fields[k]
        if k == "target":
            v = max(0, int(v))
        elif k == "archived":
            v = int(bool(v))
        else:
            v = _clean(v, 120)
        if k == "name" and not v:
            raise InventoryError("부품명을 입력해 주세요.")
        if k == "model" and v and _norm(v) != _norm(p["model"]):
            if any(_norm(r["model"]) == _norm(v) for r in db.rows("SELECT model FROM parts WHERE id != ? AND model != ''", (pid,))):
                raise InventoryError(f"같은 모델({v})이 이미 등록돼 있어요.")
        if v != (int(p[k]) if k == "archived" else p[k]):
            sets[k] = v
    if sets:
        db.execute(f"UPDATE parts SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?", (*sets.values(), pid))
        _log("part", pid, "edit", {k: p[k] for k in sets}, sets)
    return get_part(pid)  # type: ignore[return-value]


def set_prices(pid: str, avg_cost: int | None = None, sale_price: int | None = None) -> dict[str, Any]:
    """평균 매입가·판매가 수정. 평균 매입가는 '단가 조정' 기록으로 남긴다(과거 기록 단가는 그대로)."""
    p = get_part(pid)
    if not p:
        raise InventoryError("부품을 찾을 수 없어요.")
    before = {"avg_cost": p["avg_cost"], "sale_price": p["sale_price"]}
    after = dict(before)
    if avg_cost is not None and avg_cost != p["avg_cost"]:
        if avg_cost < 0:
            raise InventoryError("매입가는 0원 이상이어야 해요.")
        _insert_move(pid, ADJUST, 0, unit_cost=avg_cost, note="평균 매입가 수정")
        after["avg_cost"] = avg_cost
    if sale_price is not None and sale_price != p["sale_price"]:
        db.execute("UPDATE parts SET sale_price = ? WHERE id = ?", (sale_price or None, pid))
        after["sale_price"] = sale_price or None
    if after != before:
        _log("part", pid, "price", before, after)
    return get_part(pid)  # type: ignore[return-value]


def add_customer(name: str, phone: str = "", memo: str = "") -> dict[str, Any]:
    name = _clean(name, 60)
    if not name:
        raise InventoryError("고객명을 입력해 주세요.")
    cid = db.new_id()
    db.execute(
        "INSERT INTO customers (id, name, phone, memo, created_at) VALUES (?,?,?,?,?)",
        (cid, name, _clean(phone, 30), _clean(memo, 500), db.now_iso()),
    )
    return get_customer(cid)  # type: ignore[return-value]


def update_customer(cid: str, **fields: Any) -> dict[str, Any]:
    c = get_customer(cid)
    if not c:
        raise InventoryError("고객을 찾을 수 없어요.")
    sets = {k: _clean(v, 500 if k == "memo" else 60) for k, v in fields.items() if k in ("name", "phone", "memo") and v is not None}
    if "name" in sets and not sets["name"]:
        raise InventoryError("고객명을 입력해 주세요.")
    if sets:
        db.execute(f"UPDATE customers SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?", (*sets.values(), cid))
    return get_customer(cid)  # type: ignore[return-value]


def customer_usage(cid: str) -> list[dict[str, Any]]:
    return [m for m in moves(100000) if m["customer_id"] == cid and not m["voided_at"]]


# ---------- 입출고 기록 ----------


def _next_seq() -> int:
    return int(db.rows("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM stock_moves")[0]["n"])


def _validate(kind: str, qty: int, unit_cost: int | None, customer_id: str | None) -> None:
    if kind not in KINDS:
        raise InventoryError(f"알 수 없는 처리 유형이에요: {kind}")
    if kind != ADJUST and (not isinstance(qty, int) or qty < 1):
        raise InventoryError("수량은 1개 이상이어야 해요.")
    if unit_cost is not None and unit_cost < 0:
        raise InventoryError("단가는 0원 이상이어야 해요.")
    if kind in USE_KINDS and not customer_id:
        raise InventoryError("조립·수리 출고는 고객을 선택해야 해요.")
    if customer_id and not get_customer(customer_id):
        raise InventoryError("고객을 찾을 수 없어요.")


def _insert_move(
    pid: str, kind: str, qty: int, *, unit_cost: int | None = None, supplier: str = "",
    customer_id: str | None = None, note: str = "", date: str | None = None, by: str = "ui",
) -> dict[str, Any]:
    move = {
        "id": db.new_id(), "seq": _next_seq(), "part_id": pid, "kind": kind, "qty": qty,
        "unit_cost": unit_cost, "supplier": _clean(supplier, 60), "customer_id": customer_id or None,
        "note": _clean(note, 500), "date": date or db.now().date().isoformat(),
        "created_at": db.now_iso(), "updated_at": None, "voided_at": None, "by": by,
    }
    replay(sorted([*_moves_of(pid), move], key=lambda m: (m["date"], m["seq"])))  # 마이너스면 여기서 거부
    cols = ", ".join(move)
    db.execute(f"INSERT INTO stock_moves ({cols}) VALUES ({', '.join('?' * len(move))})", tuple(move.values()))
    return move


def add_move(
    part_id: str, kind: str, qty: int, *, unit_cost: int | None = None, supplier: str = "",
    customer_id: str | None = None, note: str = "", date: str | None = None, by: str = "ui",
) -> dict[str, Any]:
    """입고·출고·조정 1건. 결과: {move, part, before, warn}"""
    p = get_part(part_id)
    if not p:
        raise InventoryError("부품을 찾을 수 없어요.")
    if kind == ADJUST:
        raise InventoryError("평균 매입가는 가격 수정에서 바꿔 주세요.")
    _validate(kind, qty, unit_cost, customer_id)
    if KINDS[kind] < 0 and p["qty"] <= 0:
        raise InventoryError(f"{p['name']} 재고가 0개예요. 재고를 확인해 주세요.")
    if KINDS[kind] < 0 and qty > p["qty"]:
        raise InventoryError(f"{p['name']} 재고는 {p['qty']}개예요. {qty}개를 뺄 수 없어요.")
    if kind != "입고":
        unit_cost = None  # 입고가 아닌 기록은 평균 매입가에 영향 없음
    move = _insert_move(part_id, kind, qty, unit_cost=unit_cost, supplier=supplier, customer_id=customer_id, note=note, date=date, by=by)
    after = get_part(part_id)
    assert after
    db.audit("stock.move", {"part": p["name"], "kind": kind, "qty": qty, "after": after["qty"], "by": by})
    return {"move": move, "part": after, "before": p["qty"], "warn": stock_warning(p["qty"], after["qty"])}


def stock_warning(before: int, after: int) -> str | None:
    if after >= before:
        return None
    if after == 0:
        return "재고가 0개가 됐어요."
    if after <= LOW:
        return f"재고가 {after}개 남았어요."
    return None


MOVE_FIELDS = ("kind", "qty", "unit_cost", "supplier", "customer_id", "note", "date")


def update_move(mid: str, **fields: Any) -> dict[str, Any]:
    """과거 기록 수정. 전체 기록을 다시 계산해 어느 시점이든 마이너스가 되면 거부한다."""
    found = db.rows("SELECT * FROM stock_moves WHERE id = ?", (mid,))
    if not found or found[0]["voided_at"]:
        raise InventoryError("기록을 찾을 수 없어요.")
    m = found[0]
    if m["kind"] == ADJUST:
        raise InventoryError("단가 조정 기록은 가격 수정으로 다시 바꿔 주세요.")
    new = dict(m)
    for k in MOVE_FIELDS:  # 넘어온 키만 바꾼다(unit_cost·customer_id는 None = 비우기)
        if k in fields and (fields[k] is not None or k in ("unit_cost", "customer_id")):
            new[k] = fields[k] or None if k == "customer_id" else fields[k]
    new["supplier"], new["note"] = _clean(new["supplier"], 60), _clean(new["note"], 500)
    if new["kind"] == ADJUST:
        raise InventoryError("평균 매입가는 가격 수정에서 바꿔 주세요.")
    _validate(new["kind"], int(new["qty"]), new["unit_cost"], new["customer_id"])
    if new["kind"] != "입고":
        new["unit_cost"] = None
    changed = {k: new[k] for k in MOVE_FIELDS if new[k] != m[k]}
    if not changed:
        return m
    others = [x for x in _moves_of(m["part_id"]) if x["id"] != mid]
    replay(sorted([*others, new], key=lambda x: (x["date"], x["seq"])))
    new["updated_at"] = db.now_iso()
    db.execute(
        f"UPDATE stock_moves SET {', '.join(f'{k} = ?' for k in changed)}, updated_at = ? WHERE id = ?",
        (*changed.values(), new["updated_at"], mid),
    )
    _log("move", mid, "edit", {k: m[k] for k in changed}, changed)
    db.audit("stock.edit", {"id": mid, "changed": list(changed)})
    return new


def void_move(mid: str, reason: str = "") -> None:
    """기록 삭제 = 취소 표시(지우지 않음). 취소하면 마이너스가 되는 경우 거부."""
    found = db.rows("SELECT * FROM stock_moves WHERE id = ?", (mid,))
    if not found or found[0]["voided_at"]:
        raise InventoryError("기록을 찾을 수 없어요.")
    m = found[0]
    replay([x for x in _moves_of(m["part_id"]) if x["id"] != mid])
    db.execute("UPDATE stock_moves SET voided_at = ? WHERE id = ?", (db.now_iso(), mid))
    _log("move", mid, "void", {k: m[k] for k in MOVE_FIELDS}, {"reason": _clean(reason, 200)})
    db.audit("stock.void", {"id": mid, "kind": m["kind"], "qty": m["qty"]})


# ---------- 엑셀 ----------

HEAD_FILL = PatternFill("solid", fgColor="DDEBF7")
IMPORT_COLUMNS = ["부품명", "모델명", "분류", "제조사", "위치", "현재 수량", "매입가", "판매가", "목표 수량"]


def _sheet(wb: Workbook, title: str, header: list[str], rows: list[list[Any]], widths: list[int]) -> None:
    ws = wb.create_sheet(title)
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = HEAD_FILL
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    ws.freeze_panes = "A2"


def _book(build) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    build(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_parts() -> bytes:
    rows = [
        [p["name"], p["model"], p["category"], p["brand"], p["location"], p["qty"], p["target"], p["avg_cost"], p["sale_price"],
         {"out": "없음", "low": "부족", "ok": ""}[p["status"]]]
        for p in parts(include_archived=False)
    ]
    return _book(lambda wb: _sheet(wb, "부품 재고", ["부품명", "모델명", "분류", "제조사", "위치", "현재", "목표", "평균 매입가", "판매가", "상태"], rows, [28, 22, 12, 14, 14, 8, 8, 14, 14, 8]))


def _move_rows(items: list[dict[str, Any]]) -> list[list[Any]]:
    return [
        [m["date"], m["kind"], m["part_name"], m["part_model"], m["qty"] if m["kind"] != ADJUST else "", m["unit_cost"],
         m["customer_name"] or "", m["supplier"], m["note"], "취소" if m["voided_at"] else ("수정됨" if m["edited"] else "")]
        for m in items
    ]


MOVE_HEADER = ["날짜", "처리", "부품명", "모델명", "수량", "단가", "고객", "구매처", "내용", "비고"]
MOVE_WIDTHS = [12, 10, 26, 18, 7, 12, 14, 14, 32, 8]


def export_moves(customer_id: str | None = None) -> bytes:
    items = customer_usage(customer_id) if customer_id else moves(100000)
    title = "고객 사용 이력" if customer_id else "입출고 기록"
    return _book(lambda wb: _sheet(wb, title, MOVE_HEADER, _move_rows(items), MOVE_WIDTHS))


def import_template() -> bytes:
    example = [["SSD 500GB", "SSD-500", "컴퓨터 부품", "삼성", "A선반 1칸", 6, 45000, 65000, 8]]
    return _book(lambda wb: _sheet(wb, "부품 등록", IMPORT_COLUMNS, example, [24, 18, 12, 12, 12, 10, 12, 12, 10]))


def _int(v: Any) -> int | None:
    if v is None or str(v).strip() == "":
        return None
    try:
        n = int(Decimal(str(v).replace(",", "").replace("원", "").replace("개", "").strip()))
    except Exception:  # noqa: BLE001
        raise InventoryError(f"숫자가 아니에요: {v}")
    if n < 0:
        raise InventoryError(f"0 이상이어야 해요: {v}")
    return n


def parse_import(data: bytes) -> list[dict[str, Any]]:
    """엑셀 첫 시트를 읽어 줄마다 {row, ok, error, part...}를 돌려준다. 저장은 하지 않는다."""
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        raise InventoryError("엑셀(xlsx) 파일을 읽지 못했어요.")
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise InventoryError("빈 파일이에요.")
    header = [str(h or "").replace(" ", "") for h in rows[0]]
    col = {name: header.index(name.replace(" ", "")) for name in IMPORT_COLUMNS if name.replace(" ", "") in header}
    if "부품명" not in col:
        raise InventoryError("첫 줄에 '부품명' 제목이 필요해요. 등록 양식을 받아서 써 주세요.")
    existing = {_norm(r["model"]) for r in db.rows("SELECT model FROM parts WHERE model != ''")}
    seen: set[str] = set()
    out = []
    for i, r in enumerate(rows[1:], start=2):
        get = lambda k: r[col[k]] if k in col and col[k] < len(r) else None  # noqa: E731
        name = _clean(get("부품명"), 120)
        if not name and not any(v not in (None, "") for v in r):
            continue
        item: dict[str, Any] = {"row": i, "name": name, "model": _clean(get("모델명"), 120), "category": _clean(get("분류"), 30) or "컴퓨터 부품",
                                "brand": _clean(get("제조사"), 60), "location": _clean(get("위치"), 60)}
        try:
            if not name:
                raise InventoryError("부품명이 비어 있어요.")
            item["qty"] = _int(get("현재 수량")) or 0
            item["cost"] = _int(get("매입가"))
            item["sale_price"] = _int(get("판매가"))
            item["target"] = _int(get("목표 수량")) or 0
            key = _norm(item["model"])
            if key and key in existing:
                raise InventoryError("이미 등록된 모델이에요.")
            if key and key in seen:
                raise InventoryError("파일 안에 같은 모델이 두 번 있어요.")
            if key:
                seen.add(key)
            item.update(ok=True, error=None)
        except InventoryError as exc:
            item.update(ok=False, error=str(exc))
        out.append(item)
    return out


def commit_import(data: bytes) -> dict[str, Any]:
    items = parse_import(data)
    added = 0
    for it in items:
        if not it["ok"]:
            continue
        p = add_part(it["name"], it["model"], it["category"], it["brand"], it["location"], it["target"], it["sale_price"], by="import")
        if it["qty"] > 0:
            _insert_move(p["id"], "입고", it["qty"], unit_cost=it["cost"], supplier="초기 재고", note="엑셀 일괄 등록", by="import")
        added += 1
    db.audit("part.import", {"added": added, "skipped": len(items) - added})
    return {"added": added, "skipped": len(items) - added, "items": items}
