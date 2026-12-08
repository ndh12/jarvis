"""내 견적서 양식(templates/quotation/양식/quote-rental-v1.xlsx)에 값을 넣어 xlsx를 만든다.

셀 위치는 quote-rental.manifest.json, 회사 정보·로고·도장은 발행회사/issuers.json을 따른다.

openpyxl은 양식의 그림·글상자를 읽지 못하고, 수식 결과값도 저장하지 못한다. 그래서
1) openpyxl로 셀 값을 넣고
2) 저장된 xlsx(zip)를 직접 고쳐서
   - 로고·도장 그림과 원본의 "(인)" 글상자를 다시 넣고
   - 수식 셀에 결과값을 함께 적는다(엑셀이 아닌 프로그램·휴대폰 미리보기에서도 금액이 보이게).
     엑셀은 열 때 다시 계산한다(fullCalcOnLoad).
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import load_workbook

from . import db

ROOT = Path(__file__).resolve().parent.parent / "templates" / "quotation"
TEMPLATE = ROOT / "양식" / "quote-rental-v1.xlsx"
ISSUERS_FILE = ROOT / "발행회사" / "issuers.json"
ITEM_ROWS = list(range(18, 28))  # 양식 기본 10줄. 넘으면 28행 앞에 줄을 끼워 넣는다(_grow)
LABOR_ROWS = list(range(32, 38))  # 6줄
MAX_LINES = 50  # 안전 상한 (견적서 한 장이 아니라 여러 장으로 인쇄됨)
UNIT = "EA"
LABOR_UNIT = "대"
EMU_PT = 12700


def issuers() -> dict[str, dict[str, Any]]:
    """{id: {id, name, lines, logo, seal}} — id는 csinfo | cstech"""
    data = json.loads(ISSUERS_FILE.read_text(encoding="utf-8"))
    return {v["id"]: {**v, "name": k} for k, v in data.items()}


def issuer_list() -> list[dict[str, str]]:
    return [{"id": i["id"], "name": i["name"], "full_name": i["lines"]["E4"]} for i in issuers().values()]


# ---------- 금액 한글 (엑셀 NUMBERSTRING(n,1)과 같은 결과) ----------

_DIGIT = "영일이삼사오육칠팔구"


def korean_amount(n: int) -> str:
    if n == 0:
        return "영"
    out = []
    for gi, unit in enumerate(["", "만", "억", "조"]):
        g = n // (10000**gi) % 10000
        if not g:
            continue
        s = ""
        for pos, u in ((1000, "천"), (100, "백"), (10, "십"), (1, "")):
            d = g // pos % 10
            if d:
                s += _DIGIT[d] + u
        out.append(s + unit)
    return "".join(reversed(out))


# ---------- 파일 이름 ----------

_BAD = re.compile(r'[\\/:*?"<>|\n\r\t]')


def file_base(q: dict[str, Any]) -> str:
    """`날짜 거래처 품목(최대 3개, 나머지 외 N건) 사업명 견적서` (확장자 없음)"""
    d = date.fromisoformat(q["created_at"][:10])
    names = [str(line["name"]).strip() for line in q["lines"]]
    items = ", ".join(names[:3]) + (f" 외 {len(names) - 3}건" if len(names) > 3 else "")
    parts = [f"{d.year}-{d.month}-{d.day}", q["customer"], items, q.get("title") or "", "견적서"]
    name = " ".join(p for p in (_BAD.sub(" ", str(x)).strip() for x in parts) if p)
    return re.sub(r"\s+", " ", name)[:150]


# ---------- 작성 ----------


def fill(q: dict[str, Any]) -> tuple[bytes, list[str]]:
    """견적 → (xlsx bytes, 경고 목록)"""
    warnings: list[str] = []
    issuer = issuers().get(q.get("issuer") or "")
    if not issuer:
        raise ValueError("발행 회사를 먼저 골라 주세요.")
    lines = list(q["lines"])
    if any(line.get("unit_price") is None for line in lines):
        raise ValueError("단가가 비어 있는 품목이 있어요.")
    if int(q.get("shipping") or 0):
        lines.append({"name": "배송비", "kind_label": "배송비", "product_name": "배송비", "qty": 1, "unit_price": int(q["shipping"])})
    if len(lines) > MAX_LINES:
        raise ValueError(f"품목은 최대 {MAX_LINES}줄이에요.")
    labor = q.get("labor") or []
    if len(labor) > len(LABOR_ROWS):
        raise ValueError("인건비 줄이 너무 많아요.")

    wb = load_workbook(TEMPLATE)
    ws = wb.active
    extra = max(0, len(lines) - len(ITEM_ROWS))
    R = lambda r: r + extra if r >= ITEM_ROWS[-1] + 1 else r  # noqa: E731  (양식 행 → 늘린 뒤 행)
    if extra:
        _grow(ws, extra)
    item_rows = list(range(ITEM_ROWS[0], ITEM_ROWS[-1] + 1 + extra))
    labor_rows = [R(r) for r in LABOR_ROWS]
    d = date.fromisoformat(q["created_at"][:10])
    ws["A4"] = q["customer"]
    ws["A6"] = f"견   적   일   :   {d.year} 년   {d.month}월 {d.day}일"
    ws["A7"] = f"견   적   명   :  {q.get('title') or ''}"
    ws["A8"] = f"유  효  기  간  :  견적일로부터 {int(q.get('valid_days') or 3)}일"
    ws["A9"] = f"참         조   :  {q.get('reference') or ''}"
    for cell, text in issuer["lines"].items():
        m = re.fullmatch(r"([A-Z]+)(\d+)", cell)
        ws[f"{m.group(1)}{R(int(m.group(2)))}"] = text

    cached: dict[str, Any] = {}
    materials = 0
    for i, row in enumerate(item_rows):
        line = lines[i] if i < len(lines) else None
        amount = 0
        if line:
            ws[f"A{row}"] = i + 1
            ws[f"B{row}"] = line.get("kind_label") or line["name"]
            spec = line.get("product_name") or line["name"]
            if len(spec) > 40:
                warnings.append(f"{i + 1}번 품목 규격이 길어 인쇄 때 잘릴 수 있어요.")
            ws[f"C{row}"] = spec
            ws[f"D{row}"] = UNIT
            ws[f"E{row}"] = int(line["qty"])
            ws[f"F{row}"] = int(line["unit_price"])
            amount = int(line["unit_price"]) * int(line["qty"])
        cached[f"G{row}"] = amount
        materials += amount
    labor_sum = 0
    for i, row in enumerate(labor_rows):
        lab = labor[i] if i < len(labor) else None
        amount = 0
        if lab:
            ws[f"C{row}"] = lab["name"]
            ws[f"D{row}"] = LABOR_UNIT
            ws[f"E{row}"] = int(lab["qty"])
            ws[f"F{row}"] = int(lab["unit_price"])
            amount = int(lab["qty"]) * int(lab["unit_price"])
        cached[f"G{row}"] = amount
        labor_sum += amount
    supply = materials + labor_sum
    vat = supply // 10  # =ROUNDDOWN(G40/10,0)
    total = supply + vat
    t = q["totals"]
    if (supply, vat, total) != (t["supply"], t["vat"], t["total"]):
        raise ValueError(f"양식 계산({total:,}원)과 앱 계산({t['total']:,}원)이 달라요. 견적을 다시 확인해 주세요.")
    cached.update({f"G{R(30)}": materials, f"G{R(38)}": labor_sum, f"G{R(40)}": supply, f"G{R(41)}": vat, f"G{R(42)}": total, "G13": total})
    cached["C13"] = f"【 금 {korean_amount(total)}원정 】"

    buf = io.BytesIO()
    wb.save(buf)
    return _finish(buf.getvalue(), cached, issuer), warnings


def _grow(ws, extra: int) -> None:
    """품목 행을 extra줄 늘린다: 28행 앞에 끼우고 아래 칸의 수식·병합·행 높이·인쇄 영역을 같이 민다."""
    at = ITEM_ROWS[-1] + 1
    last = ws.max_row
    heights = {r: ws.row_dimensions[r].height for r in range(at, last + 1)}
    merged = [str(m) for m in ws.merged_cells.ranges if m.min_row >= at]
    for m in merged:
        ws.unmerge_cells(m)
    ws.insert_rows(at, extra)
    for r in range(last, at - 1, -1):
        ws.row_dimensions[r + extra].height = heights[r]
    src = ITEM_ROWS[-1]
    for r in range(at, at + extra):
        ws.row_dimensions[r].height = ws.row_dimensions[src].height
        for col in range(1, 9):
            ws.cell(r, col)._style = ws.cell(src, col)._style
    for m in merged:
        a, b = m.split(":")
        sh = lambda ref: re.sub(r"\d+", lambda x: str(int(x.group()) + extra), ref)  # noqa: E731
        ws.merge_cells(f"{sh(a)}:{sh(b)}")
    R = lambda r: r + extra  # noqa: E731
    for r in range(ITEM_ROWS[0], at + extra):
        ws[f"G{r}"] = f"=F{r}*E{r}"
    for r in LABOR_ROWS:
        ws[f"G{R(r)}"] = f"=F{R(r)}*E{R(r)}"
    ws[f"G{R(30)}"] = f"=SUM(G{ITEM_ROWS[0]}:G{R(29)})"
    ws[f"G{R(38)}"] = f"=SUM(G{R(LABOR_ROWS[0])}:G{R(LABOR_ROWS[-1])})"
    ws[f"G{R(40)}"] = f"=G{R(30)}+G{R(38)}"
    ws[f"G{R(41)}"] = f"=ROUNDDOWN(G{R(40)}/10,0)"
    ws[f"G{R(42)}"] = f"=G{R(41)}+G{R(40)}"
    ws.print_area = f"A1:H{R(42)}"


# ---------- zip 후처리 ----------

NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SHEET = "xl/worksheets/sheet1.xml"


_T_ATTR = re.compile(r' t="[^"]*"')
_FULLCALC = re.compile(r' fullCalcOnLoad="[^"]*"')


def _cache_values(xml: str, cached: dict[str, Any]) -> str:
    for ref, value in cached.items():
        pat = re.compile(rf'<c r="{ref}"([^>]*)><f>(.*?)</f>(?:<v\s*/>|<v>.*?</v>)?</c>', re.S)
        def repl(m: re.Match, ref: str = ref, v: Any = value) -> str:
            attrs = m.group(1)
            if isinstance(v, str):
                attrs = _T_ATTR.sub("", attrs) + ' t="str"'
                v = escape(v)
            return f'<c r="{ref}"{attrs}><f>{m.group(2)}</f><v>{v}</v></c>'

        xml, n = pat.subn(repl, xml, count=1)
        if not n:
            raise ValueError(f"양식의 {ref} 수식 칸을 찾지 못했어요.")
    return xml


# 양식 열 너비(글자 수)와 행 높이(pt). 엑셀 픽셀 = trunc((256*w + trunc(128/9)) / 256 * 9) — 기본 글꼴 돋움 11pt(숫자 폭 9px).
# 원본 견적서의 도장 위치(G3→H8, 1215390×946785 EMU)로 검산: G열 = 990600 EMU, A열 = 457200 EMU.
COL_WIDTHS = [5.33203125, 13.44140625, 24.5546875, 4.88671875, 4.88671875, 10.5546875, 11.5546875, 10.109375]
ROW_HEIGHTS_PT = [19.5, 33.75, 11.25, 20.25, 15.75, 15.75, 15.75, 15.75, 15.75, 19.5, 19.5, 19.5]
EMU_PX = 9525


def _col_emu(i: int) -> int:
    w = COL_WIDTHS[i]
    return int((256 * w + int(128 / 9)) / 256 * 9) * EMU_PX


def _walk(start: int, offset: int, length: int, size) -> tuple[int, int]:
    """start 칸의 offset에서 length만큼 간 끝 위치 (칸 번호, 칸 안 offset)."""
    i, pos = start, offset + length
    while pos > size(i):
        pos -= size(i)
        i += 1
    return i, pos


def _pic(idx: int, name: str, col: int, row: int, x_pt: float, y_pt: float, w_pt: float, h_pt: float) -> str:
    """editAs=oneCell twoCellAnchor (엑셀·맥 미리보기·리브레오피스 모두 같은 자리에 표시)."""
    row_emu = lambda r: round(ROW_HEIGHTS_PT[r] * EMU_PT)  # noqa: E731
    x, y, cx, cy = round(x_pt * EMU_PT), round(y_pt * EMU_PT), round(w_pt * EMU_PT), round(h_pt * EMU_PT)
    c0, x0 = _walk(col, 0, x, _col_emu)
    r0, y0 = _walk(row, 0, y, row_emu)
    c1, x1 = _walk(c0, x0, cx, _col_emu)
    r1, y1 = _walk(r0, y0, cy, row_emu)
    # 시트 왼쪽 위 기준 절대 위치(맥 미리보기 등은 이 값으로 그린다)
    ax = sum(_col_emu(i) for i in range(c0)) + x0
    ay = sum(row_emu(r) for r in range(r0)) + y0
    return (
        f'<xdr:twoCellAnchor editAs="oneCell"><xdr:from><xdr:col>{c0}</xdr:col><xdr:colOff>{x0}</xdr:colOff><xdr:row>{r0}</xdr:row><xdr:rowOff>{y0}</xdr:rowOff></xdr:from>'
        f'<xdr:to><xdr:col>{c1}</xdr:col><xdr:colOff>{x1}</xdr:colOff><xdr:row>{r1}</xdr:row><xdr:rowOff>{y1}</xdr:rowOff></xdr:to>'
        f'<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{100 + idx}" name="{name}"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>'
        f'<xdr:blipFill><a:blip xmlns:r="{NS_R}" r:embed="rIdImg{idx}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
        f'<xdr:spPr><a:xfrm><a:off x="{ax}" y="{ay}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>'
        f"</xdr:pic><xdr:clientData/></xdr:twoCellAnchor>"
    )


def _textboxes() -> str:
    """원본 양식의 "(인)" 글상자 그대로."""
    with zipfile.ZipFile(TEMPLATE) as z:
        names = [n for n in z.namelist() if n.startswith("xl/drawings/") and n.endswith(".xml")]
        xml = z.read(names[0]).decode() if names else ""
    return "".join(a for a in re.findall(r"<xdr:twoCellAnchor>.*?</xdr:twoCellAnchor>", xml, re.S) if 'txBox="1"' in a)


def _finish(data: bytes, cached: dict[str, Any], issuer: dict[str, Any]) -> bytes:
    zin = zipfile.ZipFile(io.BytesIO(data))
    files = {n: zin.read(n) for n in zin.namelist()}
    sheet = _cache_values(files[SHEET].decode(), cached)
    if "<drawing " in sheet:
        raise ValueError("양식에 예상하지 못한 그림 연결이 있어요.")
    sheet = sheet.replace("</worksheet>", f'<drawing xmlns:r="{NS_R}" r:id="rIdDrawing1"/></worksheet>')
    files[SHEET] = sheet.encode()

    logo, seal = issuer["logo"], issuer["seal"]
    sw, sh = seal["box_pt"]
    # 원본 도장 자리: G3에서 +42.75pt/+5.25pt, 95.7×74.55pt 칸의 가운데
    pics = [
        _pic(1, "logo", 0, 0, 0.75, 0.75, *logo["box_pt"]),  # 원본: A1 +9525 EMU
        _pic(2, "seal", 6, 2, 42.75 + (95.7 - sw) / 2, max(0.0, 5.25 + (74.55 - sh) / 2), sw, sh),
    ]
    files["xl/drawings/drawing1.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">' + _textboxes() + "".join(pics) + "</xdr:wsDr>"
    ).encode()
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    files["xl/drawings/_rels/drawing1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rIdImg1" Type="{rel}/image" Target="../media/logo_{issuer["id"]}.png"/>'
        f'<Relationship Id="rIdImg2" Type="{rel}/image" Target="../media/seal_{issuer["id"]}.png"/>'
        "</Relationships>"
    ).encode()
    files[f"xl/media/logo_{issuer['id']}.png"] = (ISSUERS_FILE.parent / logo["file"]).read_bytes()
    files[f"xl/media/seal_{issuer['id']}.png"] = (ISSUERS_FILE.parent / seal["file"]).read_bytes()
    sheet_rels = "xl/worksheets/_rels/sheet1.xml.rels"
    if sheet_rels in files:
        files[sheet_rels] = files[sheet_rels].decode().replace(
            "</Relationships>", f'<Relationship Id="rIdDrawing1" Type="{rel}/drawing" Target="../drawings/drawing1.xml"/></Relationships>'
        ).encode()
    else:
        files[sheet_rels] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rIdDrawing1" Type="{rel}/drawing" Target="../drawings/drawing1.xml"/></Relationships>'
        ).encode()
    ct = files["[Content_Types].xml"].decode()
    if 'Extension="png"' not in ct:
        ct = ct.replace("<Default ", '<Default Extension="png" ContentType="image/png"/><Default ', 1)
    ct = ct.replace(
        "</Types>",
        '<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>',
    )
    files["[Content_Types].xml"] = ct.encode()
    wbxml = files["xl/workbook.xml"].decode()
    if "<calcPr" in wbxml:
        wbxml = re.sub(r"<calcPr([^>]*?)\s*/>", lambda m: "<calcPr" + _FULLCALC.sub("", m.group(1)) + ' fullCalcOnLoad="1"/>', wbxml, count=1)
    else:
        wbxml = wbxml.replace("</workbook>", '<calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
    files["xl/workbook.xml"] = wbxml.encode()

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


# ---------- 저장 (수정본 이름) ----------


def fingerprint(q: dict[str, Any]) -> str:
    """견적서에 찍히는 내용이 같으면 같은 값 (같은 파일을 다시 줄지 판단)."""
    import hashlib

    keys = ("customer", "title", "issuer", "valid_days", "reference", "shipping", "created_at", "totals", "labor")
    body = {k: q.get(k) for k in keys}
    body["lines"] = [(ln["name"], ln.get("product_name"), ln["qty"], ln.get("unit_price")) for ln in q["lines"]]
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]

def save(q: dict[str, Any], data: bytes) -> str:
    """data/quotes/에 저장하고 파일 이름을 돌려준다. 같은 이름이 이미 있으면 `수정N`을 붙인다."""
    out_dir = Path(db.DATA_DIR) / "quotes"
    out_dir.mkdir(parents=True, exist_ok=True)
    base = file_base(q)
    name = f"{base}.xlsx"
    n = 1
    while (out_dir / name).exists():
        name = f"{base} 수정{n}.xlsx"
        n += 1
    (out_dir / name).write_bytes(data)
    return name
