"""견적 계산.

원칙: 숫자는 코드가 계산한다. LLM은 품목 해석까지만 한다.
견적조건(2026-12-07, templates/quotation/견적조건.md):
- 단가 = 대표가 말한 금액, 없으면 컴퓨존 판매가. 마진은 기본 0(말하면 적용, 100원 단위 반올림).
- 1,000원 미만 단가는 받지 않는다(단가 확인 필요로 둠).
- 부가세 = 공급가액의 10%, 원 미만 절사.
- 조립 공임 = CPU 쿨러 1개당 공랭 100,000원 / 수냉 150,000원 (pcparts.labor).
- 품목 최대 10줄(배송비가 있으면 배송비도 한 줄), 인건비는 별도.
- 발행 회사(샘플정보기술 / 샘플테크)를 골라야 승인할 수 있다.
"""

from __future__ import annotations

import os
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any

from . import db, pcparts, quote_form

# 판매 단가 반올림 단위(원). 마진을 붙였을 때만 쓴다. 100 → 100원 단위 반올림
PRICE_ROUND_UNIT = Decimal(os.environ.get("JARVIS_PRICE_ROUND_UNIT", "100"))
VAT_RATE = Decimal(os.environ.get("JARVIS_VAT_RATE", "0.10"))
DEFAULT_MARGIN = float(os.environ.get("JARVIS_DEFAULT_MARGIN", "0"))
MIN_PRICE = 1000
MAX_LINES = quote_form.MAX_LINES


def unit_price(cost: int, margin_pct: Decimal) -> int:
    if margin_pct == 0:
        return int(cost)
    raw = Decimal(cost) * (Decimal(1) + margin_pct / Decimal(100))
    rounded = (raw / PRICE_ROUND_UNIT).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return int(rounded * PRICE_ROUND_UNIT)


def load(quote_id: str) -> dict[str, Any] | None:
    found = db.rows("SELECT * FROM quotes WHERE id = ?", (quote_id,))
    if not found:
        return None
    q = found[0]
    q["lines"] = db.rows(
        "SELECT * FROM quote_lines WHERE quote_id = ? ORDER BY position", (quote_id,)
    )
    return compute(q)


def form_lines(q: dict[str, Any]) -> int:
    """양식에 들어갈 품목 줄 수 (배송비 포함)."""
    return len(q["lines"]) + (1 if int(q.get("shipping") or 0) else 0)


def compute(q: dict[str, Any]) -> dict[str, Any]:
    margin = Decimal(q["margin_pct"])
    subtotal = 0
    missing = 0
    for line in q["lines"]:
        line["kind_label"] = pcparts.kind(line)
        if line["cost_price"] is not None and line["cost_price"] < MIN_PRICE:
            line["unit_price"] = None
            line["amount"] = None
            line["flag"] = "1,000원 미만 단가는 받지 않아요"
            missing += 1
            continue
        if line["cost_price"] is None:
            line["unit_price"] = None
            line["amount"] = None
            line["flag"] = line.get("warn") or "단가 확인 필요"
            missing += 1
            continue
        line["unit_price"] = unit_price(line["cost_price"], margin)
        line["amount"] = line["unit_price"] * line["qty"]
        line["flag"] = None  # 승인을 막는 문제 없음 (경고는 line["warn"])
        subtotal += line["amount"]
    labor = pcparts.labor(q["lines"])
    labor_total = sum(x["amount"] for x in labor)
    shipping = int(q["shipping"])
    supply = subtotal + labor_total + shipping
    vat = int((Decimal(supply) * VAT_RATE).quantize(Decimal(1), rounding=ROUND_DOWN))
    q["labor"] = labor
    q["totals"] = {
        "subtotal": subtotal,
        "labor": labor_total,
        "shipping": shipping,
        "supply": supply,
        "vat": vat,
        "total": supply + vat,
    }
    q["compat"] = pcparts.compat(q["lines"])
    problems = []
    if not q.get("issuer"):
        problems.append("발행 회사를 골라 주세요")
    if form_lines(q) > MAX_LINES:
        problems.append(f"품목은 최대 {MAX_LINES}줄이에요" + (" (배송비 포함)" if shipping else ""))
    q["problems"] = problems
    q["missing"] = missing
    q["ready"] = missing == 0 and len(q["lines"]) > 0 and not problems
    q["vat_rate"] = float(VAT_RATE)
    q["valid_days"] = int(q.get("valid_days") or 3)
    return q


def list_all() -> list[dict[str, Any]]:
    ids = db.rows("SELECT id FROM quotes ORDER BY created_at DESC")
    return [q for q in (load(r["id"]) for r in ids) if q]


def next_code() -> str:
    day = db.now().strftime("%Y%m%d")
    n = db.rows("SELECT COUNT(*) AS n FROM quotes WHERE code LIKE ?", (f"Q-{day}-%",))[0]["n"]
    return f"Q-{day}-{n + 1:02d}"


def create(
    customer: str, margin_pct: float | None, items: list[dict[str, Any]], note: str | None = None, title: str | None = None,
    issuer: str | None = None, valid_days: int | None = None, reference: str | None = None,
) -> dict[str, Any]:
    if len(items) > MAX_LINES:
        raise ValueError(f"품목이 {len(items)}개예요. 견적서는 최대 {MAX_LINES}줄이라 작성할 수 없어요.")
    qid = db.new_id()
    margin = Decimal(str(DEFAULT_MARGIN if margin_pct is None else margin_pct)).quantize(Decimal("0.01"))
    title = (title or "").strip() or pcparts.default_project([{"name": i["name"], "qty": i.get("qty") or 1} for i in items])
    issuer = issuer if issuer in quote_form.issuers() else None
    with db.connect() as c:
        c.execute(
            "INSERT INTO quotes (id, code, customer, margin_pct, shipping, status, note, created_at, title, issuer, valid_days, reference)"
            " VALUES (?,?,?,?,0,'pending',?,?,?,?,?,?)",
            (qid, next_code(), customer.strip() or "고객 미지정", str(margin), note, db.now_iso(), title,
             issuer, max(1, int(valid_days or 3)), (reference or "").strip() or None),
        )
        for i, item in enumerate(items):
            cost = item.get("cost_price")
            c.execute(
                "INSERT INTO quote_lines (id, quote_id, position, name, qty, cost_price, source) VALUES (?,?,?,?,?,?,?)",
                (
                    db.new_id(),
                    qid,
                    i,
                    str(item["name"]).strip(),
                    max(1, int(item.get("qty") or 1)),
                    int(cost) if cost not in (None, "") and int(cost) > 0 else None,
                    "대화 입력" if cost else None,
                ),
            )
    db.audit("quote.create", {"id": qid, "customer": customer, "items": len(items)})
    return load(qid)  # type: ignore[return-value]
