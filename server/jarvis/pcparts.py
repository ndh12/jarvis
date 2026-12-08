"""PC 부품 규칙 (견적조건.md 2026-12-07).

- 품목 분류: CPU · 메인보드 · 메모리 · 그래픽카드 · SSD/HDD · 파워 · 케이스 · CPU 쿨러(공랭/수냉) …
- 조립 공임: CPU 쿨러 1개당 공랭 100,000원, 수냉(AIO·240/360mm 등) 150,000원.
  케이스 쿨러·써멀·CPU 기본 쿨러는 제외.
- 호환 검사: CPU↔보드 소켓, 보드↔램(DDR4/DDR5).
- 사업명 기본값: CPU+메인보드가 다 있으면 "컴퓨터 조립", 아니면 "○○ 구매" / "○○ 외 N건".

이름(사용자가 말한 품목명)과 컴퓨존 상품명·요약 사양을 함께 보고 판단한다.
모르면 판단하지 않는다(경고를 지어내지 않음).
"""

from __future__ import annotations

import os
import re
from typing import Any

LABOR_AIR = int(os.environ.get("JARVIS_LABOR_AIR", "100000"))
LABOR_LIQUID = int(os.environ.get("JARVIS_LABOR_LIQUID", "150000"))

_COOLER_EXCLUDE = ("케이스", "시스템쿨러", "시스템 쿨러", "써멀", "서멀", "그리스", "컴파운드", "기본쿨러", "기본 쿨러", "정품쿨러", "정품 쿨러", "번들", "가이드", "브라켓")
_LIQUID = ("수냉", "수랭", "aio", "일체형", "liquid", "워터")
_AIR = ("공랭", "cpu쿨러", "cpu 쿨러", "쿨러", "cooler")

# 칩셋 → 소켓
_CHIPSET_SOCKET = [
    (r"\b(h810|b860|z890)[a-z]*\b", "LGA1851"),
    (r"\b(h6[17]0|b660|z690|h770|b760|z790|h610)[a-z]*\b", "LGA1700"),
    (r"\b(h4[17]0|b460|z490|h510|b560|h570|z590)[a-z]*\b", "LGA1200"),
    (r"\b(a620|b650e?|x670e?|b840|b850|x870e?)[a-z]*\b", "AM5"),
    (r"\b(a320|b350|x370|b450|x470|a520|b550|x570)[a-z]*\b", "AM4"),
]


def _text(line: dict[str, Any]) -> str:
    return " ".join(str(line.get(k) or "") for k in ("name", "product_name", "product_spec")).lower()


def cooler_type(line: dict[str, Any]) -> str | None:
    """'air' | 'liquid' | None"""
    t = _text(line)
    if not any(k in t for k in (*_LIQUID, *_AIR)):
        return None
    if any(k in t for k in _COOLER_EXCLUDE):
        return None
    if any(k in t for k in _LIQUID) or re.search(r"\b(240|280|360|420)\s*mm\b", t):
        return "liquid"
    return "air"


def board_socket(t: str) -> str | None:
    m = re.search(r"(lga\s?1851|lga\s?1700|lga\s?1200|소켓\s?1851|소켓\s?1700|소켓\s?1200|\bam5\b|\bam4\b)", t)
    if m:
        s = m.group(1).replace(" ", "").replace("소켓", "lga")
        return s.upper()
    for pat, sock in _CHIPSET_SOCKET:
        if re.search(pat, t):
            return sock
    return None


def cpu_socket(t: str) -> str | None:
    m = re.search(r"(lga\s?1851|lga\s?1700|lga\s?1200|소켓\s?1851|소켓\s?1700|소켓\s?1200|\bam5\b|\bam4\b)", t)
    if m:
        return m.group(1).replace(" ", "").replace("소켓", "lga").upper()
    if re.search(r"(울트라|ultra)\s*[579]?\s*(2\d\d)[a-z]*\b", t):
        return "LGA1851"
    m = re.search(r"\bi[3579][- ]?(1[0-4])\d{3}[a-z]*\b", t)
    if m:
        gen = int(m.group(1))
        return "LGA1700" if gen >= 12 else "LGA1200"
    m = re.search(r"(라이젠|ryzen)\s*[3579]?\s*-?\s*(\d)\d{3}", t) or re.search(r"\b([5789])\d{3}x3d\b", t)
    if m:
        series = int(m.group(2) if m.lastindex and m.lastindex >= 2 else m.group(1))
        return "AM5" if series >= 7 else "AM4"
    return None


def ddr(t: str) -> str | None:
    if re.search(r"ddr5|\bd5\b", t):
        return "DDR5"
    if re.search(r"ddr4|\bd4\b", t):
        return "DDR4"
    return None


def kind(line: dict[str, Any]) -> str | None:
    """품목 종류. 모르면 None."""
    t = _text(line)
    if cooler_type(line):
        return "CPU 쿨러"
    if any(k in t for k in ("메인보드", "mainboard", "motherboard")) or any(re.search(p, t) for p, _ in _CHIPSET_SOCKET):
        return "메인보드"
    if re.search(r"\bcpu\b|라이젠|ryzen|코어\s*i[3579]|core\s*i[3579]|\bi[3579][- ]?1[0-4]\d{3}|울트라\s*[579]|core\s*ultra", t):
        return "CPU"
    if re.search(r"\b(rtx|gtx|rx)\s?\d{3,4}|그래픽카드|지포스|라데온", t):
        return "그래픽카드"
    if ddr(t) and re.search(r"메모리|램\b|\bram\b|\d+\s?gb|\d+g\b", t):
        return "메모리"
    if re.search(r"\bssd\b|nvme|m\.2", t):
        return "SSD"
    if re.search(r"\bhdd\b|하드디스크|하드\s?드라이브", t):
        return "HDD"
    if re.search(r"파워|\bpsu\b|\d{3,4}\s?w\b|80\s?plus", t):
        return "파워"
    if "케이스" in t:
        return "케이스"
    if re.search(r"모니터|monitor", t):
        return "모니터"
    return None


def labor(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """조립 공임 줄. CPU 쿨러 수량만큼."""
    air = sum(int(line["qty"]) for line in lines if cooler_type(line) == "air")
    liquid = sum(int(line["qty"]) for line in lines if cooler_type(line) == "liquid")
    out = []
    if air:
        out.append({"name": "조립 공임 (공랭 쿨러)", "qty": air, "unit_price": LABOR_AIR, "amount": air * LABOR_AIR})
    if liquid:
        out.append({"name": "조립 공임 (수냉 쿨러)", "qty": liquid, "unit_price": LABOR_LIQUID, "amount": liquid * LABOR_LIQUID})
    return out


def compat(lines: list[dict[str, Any]]) -> list[str]:
    """호환 문제 설명 목록 (없으면 빈 목록)."""
    cpus = [line for line in lines if kind(line) == "CPU"]
    boards = [line for line in lines if kind(line) == "메인보드"]
    rams = [line for line in lines if kind(line) == "메모리"]
    out = []
    for b in boards:
        bt = _text(b)
        bs = board_socket(bt)
        for c in cpus:
            cs = cpu_socket(_text(c))
            if bs and cs and bs != cs:
                out.append(f"CPU({c['name']}, {cs})와 메인보드({b['name']}, {bs}) 소켓이 달라요.")
        bd = ddr(bt) or ("DDR5" if bs in ("AM5", "LGA1851") else "DDR4" if bs in ("AM4", "LGA1200") else None)
        for r in rams:
            rd = ddr(_text(r))
            if bd and rd and bd != rd:
                out.append(f"메인보드({b['name']}, {bd})와 메모리({r['name']}, {rd}) 규격이 달라요.")
    return out


def default_project(lines: list[dict[str, Any]]) -> str:
    kinds = {kind(line) for line in lines}
    if {"CPU", "메인보드"} <= kinds:
        return "컴퓨터 조립"
    if not lines:
        return "견적"
    first = str(lines[0]["name"]).strip()
    return f"{first} 구매" if len(lines) == 1 else f"{first} 외 {len(lines) - 1}건"
