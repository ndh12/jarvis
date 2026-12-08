"""컴퓨존 가격 어댑터.

- robots.txt: `Allow: /` (2026-12-06 확인)
- 검색 결과는 search_list.php가 EUC-KR HTML 조각으로 돌려준다.
- 사이트 구조가 바뀌면 SELECTORS만 고치면 되도록 분리했다.
  (골든 테스트: tests/test_compuzone.py)
"""

from __future__ import annotations

import os
from collections import deque
import re
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass

from bs4 import BeautifulSoup

try:  # macOS 키체인/시스템 인증서 사용 (python.org 파이썬은 기본 인증서가 없음)
    import ssl

    import truststore

    _SSL = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
except ImportError:  # pragma: no cover
    _SSL = None

BASE = "https://www.compuzone.co.kr"
SELECTORS = {
    "item": "li.li-obj",                   # 상품 1개
    "item_id": r"li-pno-(\d+)",            # li id 에서 상품번호
    "name": "a.prd_info_name.prdTxt",      # 상품명
    "spec": "div.prd_subTxt",              # 요약 사양
    "price": "[data-discountprice]",       # 판매가(할인 적용) 속성을 가진 요소
    "sold_out": ".sold_out_dimmed",        # 품절 표시
}
USER_AGENT = os.environ.get(
    "JARVIS_CRAWL_UA",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
)
# 기획서(04 §1.4): 요청 사이 3초 이상, 분당 10회 이하
MIN_INTERVAL = float(os.environ.get("JARVIS_CRAWL_INTERVAL", "3"))
PER_MINUTE = int(os.environ.get("JARVIS_CRAWL_PER_MINUTE", "10"))
TIMEOUT = 15

_lock = threading.Lock()
_last_request = 0.0
_recent: deque[float] = deque()  # 최근 60초 요청 시각


class ParserError(RuntimeError):
    """페이지는 받았지만 상품 구조를 읽지 못함 = 사이트 구조 변경 의심."""


@dataclass
class Product:
    product_no: str
    name: str
    price: int | None
    in_stock: bool
    url: str
    spec: str

    def to_dict(self) -> dict:
        return asdict(self)


def search_url(query: str, order: str = "sale_order", count: int = 20) -> str:
    params = {
        "actype": "list", "SearchType": "small", "SearchText": query, "PreOrder": order,
        "PageCount": str(count), "StartNum": "0", "PageNum": "1", "ListType": "0",
        "BigDivNo": "", "MediumDivNo": "", "DivNo": "", "MinPrice": "0", "MaxPrice": "0",
        "WhereQueryr": "", "MidArray": "", "SearchBottom": "", "SchMakerNo": "", "SearchMaker": "",
        "MakerOrder": "", "SearchPrdMaker": "", "stock_check_N": "", "evt_check": "",
        "freight_check": "", "compuzone_delivery": "", "quick_pickup": "",
    }
    return f"{BASE}/search/search_list.php?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}"


def fetch(query: str) -> str:
    """요청 간격을 지키며 검색 결과 HTML을 받는다(동기 — 스레드에서 호출)."""
    global _last_request
    with _lock:
        wait = MIN_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        now = time.monotonic()
        while _recent and now - _recent[0] >= 60:
            _recent.popleft()
        if len(_recent) >= PER_MINUTE:
            time.sleep(60 - (now - _recent[0]))
            _recent.popleft()
        req = urllib.request.Request(
            search_url(query),
            headers={
                "User-Agent": USER_AGENT,
                "Referer": f"{BASE}/search/search.htm?SearchProductKey={urllib.parse.quote(query)}",
                "Accept-Language": "ko-KR,ko;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=_SSL) as res:
                raw = res.read()
        finally:
            _last_request = time.monotonic()
            _recent.append(_last_request)
    return raw.decode("cp949", errors="replace")


def _price(text: str | None) -> int | None:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits and int(digits) > 0 else None


def parse(html: str) -> list[Product]:
    soup = BeautifulSoup(html, "html.parser")
    items = soup.select(SELECTORS["item"])
    out: list[Product] = []
    for li in items:
        m = re.search(SELECTORS["item_id"], li.get("id") or "")
        name_el = li.select_one(SELECTORS["name"])
        if not m or not name_el:
            continue
        price_el = li.select_one(SELECTORS["price"])
        spec_el = li.select_one(SELECTORS["spec"])
        pno = m.group(1)
        out.append(
            Product(
                product_no=pno,
                name=" ".join(name_el.get_text(" ").split()),
                price=_price(price_el.get("data-discountprice") if price_el else None),
                in_stock=li.select_one(SELECTORS["sold_out"]) is None,
                url=f"{BASE}/product/product_detail.htm?ProductNo={pno}",
                spec=" ".join(spec_el.get_text(" ").split())[:300] if spec_el else "",
            )
        )
    if items and not out:
        raise ParserError("컴퓨존 검색 결과 구조를 읽지 못했어요(사이트 변경 의심).")
    if not items and "li-obj" not in html and "검색결과가 없" not in html and len(html) > 5000:
        raise ParserError("컴퓨존 검색 결과에서 상품 목록을 찾지 못했어요(사이트 변경 의심).")
    return out


def search(query: str) -> list[Product]:
    return parse(fetch(query))


# ---------- 품목명 ↔ 상품 매칭 ----------

_NORM = re.compile(r"[\s\[\]()/,+·\-]+")


def _norm(s: str) -> str:
    return _NORM.sub("", s.lower()).replace("기가", "gb").replace("와트", "w")


def tokens(query: str) -> list[str]:
    return [t for t in (_norm(x) for x in re.split(r"[\s/,]+", query)) if t]


# 영문으로 말해도 컴퓨존의 한글 표기와 맞도록
ALIASES = {
    "ventus": "벤투스", "gaming": "게이밍", "trio": "트리오", "eagle": "이글", "windforce": "윈드포스",
    "gold": "골드", "bronze": "브론즈", "platinum": "플래티넘", "silver": "실버", "white": "화이트",
    "black": "블랙", "geforce": "지포스", "radeon": "라데온", "samsung": "삼성", "ram": "램",
}
# 부품을 찾을 때 완제품/세트가 섞이지 않게 (질문에 이 단어가 없으면 감점)
BUNDLE = ("조립pc", "추천조립", "데스크탑", "노트북", "완제품", "본체", "게이밍pc", "사무용pc")
# 완제품 PC/노트북 사양에 같이 나오는 항목들. 2종류 이상이면 완제품으로 본다.
SYSTEM_MARKERS = [
    re.compile(r"미들타워|미니타워|빅타워|슬림타워"),
    re.compile(r"운영체제|윈도우|windows|freedos", re.I),
    re.compile(r"\d(\.\d)?\s*(~\s*\d+(\.\d)?)?\s*kg", re.I),
    re.compile(r"\d+\s*gb\s*ram|(?<!g)ddr\d\s+\d+\s*gb", re.I),
    re.compile(r"라이젠\s?\d\s|라이젠\s?\d\s?\d{4}|코어\s?i\d|코어\s?울트라|i\d-\d{4,5}", re.I),
]


def is_system(p: Product) -> bool:
    text = p.name + " / " + p.spec
    return any(b in _norm(p.name) for b in BUNDLE) or sum(1 for m in SYSTEM_MARKERS if m.search(text)) >= 2


# 같은 숫자라도 다른 모델이 되는 접미사 (5070 ≠ 5070 Ti)
SUFFIX = re.compile(r"(\d{3,5})\s*(ti|super|xtx|xt|gre)(?![a-z])", re.I)


def score(query: str, p: Product) -> tuple[int, int]:
    """(일치한 토큰 수, 숫자 사양 불일치 수)"""
    hay = _norm(p.name + " " + p.spec)
    toks = tokens(query)
    found = lambda t: t in hay or (t in ALIASES and _norm(ALIASES[t]) in hay)  # noqa: E731
    hit = sum(1 for t in toks if found(t))
    digit_miss = sum(1 for t in toks if any(c.isdigit() for c in t) and not found(t))
    q = query.lower()
    for num, suffix in SUFFIX.findall(p.name):
        if num in q and not re.search(rf"{num}\s*{suffix.lower()}(?![a-z])", q):
            digit_miss += 1  # 상품은 5070 Ti 인데 질문은 5070
    name = p.name.lower()
    qn = _norm(query)
    if is_system(p) and not any(b in qn for b in BUNDLE):
        digit_miss += 1  # 부품을 물었는데 완제품 PC
    for num, suffix in SUFFIX.findall(query):
        if not re.search(rf"{num}\s*{suffix.lower()}(?![a-z])", name):
            digit_miss += 1  # 질문은 5070 Ti 인데 상품은 5070
    return hit, digit_miss


def best_match(query: str, products: list[Product]) -> tuple[Product | None, list[Product]]:
    """가장 잘 맞는 상품과 후보 목록(최대 8개). 숫자 사양(5070, 32GB, 850W)이 다르면 고르지 않는다."""
    priced = [p for p in products if p.price]
    ranked = sorted(
        enumerate(priced),
        key=lambda ip: (score(query, ip[1])[1], -score(query, ip[1])[0], not ip[1].in_stock, ip[0]),
    )
    candidates = [p for _, p in ranked][:8]
    for p in candidates:
        hit, miss = score(query, p)
        if miss == 0 and hit > 0:
            return p, candidates
    return None, candidates
