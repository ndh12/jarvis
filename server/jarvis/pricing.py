"""가격 조회 서비스: 캐시 → 컴퓨존 어댑터 → 이력 저장 → 검증 게이트.

검증 규칙 (docs/02-아키텍처 §3):
- 이전 조회가 대비 ±30% 이상 변동 → 경고(승인은 가능, 눈으로 확인)
- 품절 → 경고
- 맞는 상품 없음 / 파싱 실패 / 접속 실패 → 단가를 비워 둠(0원으로 넘기지 않음 → 승인 차단)
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta
from typing import Any, AsyncIterator

from . import db
from .sources import compuzone

SOURCE = "compuzone"
CACHE_TTL = timedelta(hours=float(os.environ.get("JARVIS_PRICE_CACHE_HOURS", "6")))
JUMP = float(os.environ.get("JARVIS_PRICE_JUMP", "0.30"))


def _label(ts: str) -> str:
    return f"컴퓨존 · {ts[5:7]}.{ts[8:10]} {ts[11:16]} 기준"


async def search(query: str, force: bool = False) -> dict[str, Any]:
    """{products, fetched_at, cached}. 실패하면 RuntimeError(사람이 읽을 메시지)."""
    query = " ".join(query.split())[:80]
    if not query:
        raise RuntimeError("검색어가 비었어요.")
    if not force:
        row = db.rows("SELECT * FROM price_cache WHERE source = ? AND query = ?", (SOURCE, query))
        if row and db.now() - datetime.fromisoformat(row[0]["fetched_at"]) < CACHE_TTL:
            return {"products": json.loads(row[0]["results"]), "fetched_at": row[0]["fetched_at"], "cached": True}
    try:
        products = await asyncio.to_thread(compuzone.search, query)
    except compuzone.ParserError as exc:
        db.audit("source.parser_error", {"source": SOURCE, "query": query, "error": str(exc)})
        raise RuntimeError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — 네트워크/차단 등
        db.audit("source.fetch_error", {"source": SOURCE, "query": query, "error": str(exc)})
        raise RuntimeError(f"컴퓨존에 접속하지 못했어요 ({exc.__class__.__name__}).") from exc
    now = db.now_iso()
    data = [p.to_dict() for p in products]
    db.execute(
        "INSERT INTO price_cache (source, query, fetched_at, results) VALUES (?,?,?,?)"
        " ON CONFLICT(source, query) DO UPDATE SET fetched_at = excluded.fetched_at, results = excluded.results",
        (SOURCE, query, now, json.dumps(data, ensure_ascii=False)),
    )
    db.audit("source.search", {"source": SOURCE, "query": query, "count": len(data)})
    return {"products": data, "fetched_at": now, "cached": False}


def _as_product(d: dict[str, Any]) -> compuzone.Product:
    return compuzone.Product(**{k: d.get(k) for k in ("product_no", "name", "price", "in_stock", "url", "spec")})


def previous_price(product_no: str, before: str) -> int | None:
    row = db.rows(
        "SELECT price FROM price_history WHERE source = ? AND product_no = ? AND fetched_at < ? ORDER BY fetched_at DESC LIMIT 1",
        (SOURCE, product_no, before),
    )
    return row[0]["price"] if row else None


def record(p: dict[str, Any], fetched_at: str) -> None:
    last = db.rows(
        "SELECT price, fetched_at FROM price_history WHERE source = ? AND product_no = ? ORDER BY fetched_at DESC LIMIT 1",
        (SOURCE, p["product_no"]),
    )
    if last and last[0]["fetched_at"] == fetched_at:
        return  # 같은 조회 결과(캐시) 중복 저장 방지
    db.execute(
        "INSERT INTO price_history (source, product_no, name, price, in_stock, fetched_at) VALUES (?,?,?,?,?,?)",
        (SOURCE, p["product_no"], p["name"], p["price"], int(p["in_stock"]), fetched_at),
    )


def warnings(p: dict[str, Any], fetched_at: str) -> str | None:
    notes = []
    if not p["in_stock"]:
        notes.append("품절")
    prev = previous_price(p["product_no"], fetched_at)
    if prev and p["price"]:
        change = (p["price"] - prev) / prev
        if abs(change) >= JUMP:
            notes.append(f"이전 조회가 대비 {change:+.0%}")
    return " · ".join(notes) or None


def apply_product(line_id: str, p: dict[str, Any], fetched_at: str) -> None:
    """선택된 컴퓨존 상품의 가격을 견적 라인 단가(매입가 기준)로 넣는다."""
    warn = warnings(p, fetched_at)
    record(p, fetched_at)
    db.execute(
        "UPDATE quote_lines SET cost_price = ?, source = ?, product_no = ?, product_name = ?, product_url = ?, price_at = ?, warn = ?, product_spec = ? WHERE id = ?",
        (p["price"], _label(fetched_at), p["product_no"], p["name"], p["url"], fetched_at, warn, (p.get("spec") or "")[:300], line_id),
    )


async def price_line(line: dict[str, Any], force: bool = False) -> str:
    """라인 1개 조회. 결과 요약 문자열을 돌려준다."""
    query = line["product_name"] or line["name"]
    try:
        res = await search(query, force)
    except RuntimeError as exc:
        db.execute("UPDATE quote_lines SET warn = ? WHERE id = ?", (str(exc), line["id"]))
        return f"{line['name']}: {exc}"
    products = res["products"]
    chosen = None
    if line["product_no"]:  # 이미 고른 상품이면 같은 상품을 다시 찾는다
        chosen = next((p for p in products if p["product_no"] == line["product_no"] and p["price"]), None)
    if not chosen:
        match, _ = compuzone.best_match(line["name"], [_as_product(p) for p in products])
        chosen = match.to_dict() if match else None
    if not chosen:
        db.execute(
            "UPDATE quote_lines SET warn = ? WHERE id = ? AND cost_price IS NULL",
            ("컴퓨존에서 맞는 상품을 못 찾았어요 · 직접 고르거나 입력", line["id"]),
        )
        return f"{line['name']}: 맞는 상품 없음"
    apply_product(line["id"], chosen, res["fetched_at"])
    return f"{line['name']}: {chosen['price']:,}원"


async def fill_quote(quote_id: str, force: bool = False, only_missing: bool = True) -> AsyncIterator[str]:
    """견적의 단가를 컴퓨존에서 채운다. 진행 상황 문자열을 내보낸다.

    only_missing=True: 단가가 비어 있는 라인만.
    False: 컴퓨존에서 가져온 라인 + 빈 라인(직접 입력한 단가는 건드리지 않음).
    """
    lines = db.rows("SELECT * FROM quote_lines WHERE quote_id = ? ORDER BY position", (quote_id,))
    targets = [
        line for line in lines
        if line["cost_price"] is None or (not only_missing and line["product_no"])
    ]
    for i, line in enumerate(targets, 1):
        yield f"컴퓨존에서 가격 확인 중 ({i}/{len(targets)}) · {line['name']}"
        await price_line(line, force)
    if targets:
        db.execute("UPDATE quotes SET status = 'pending', decided_at = NULL WHERE id = ? AND status = 'approved'", (quote_id,))
        db.audit("quote.price", {"id": quote_id, "lines": len(targets), "force": force})
