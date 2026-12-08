"""견적서 양식(견적조건 2026-12-07): 계산 규칙, 양식 칸, 그림·글상자, 파일 이름, 수정본."""

import io
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from jarvis import agent, db, quote, quote_form


def lines_of(q):
    return {ln["name"]: ln for ln in q["lines"]}


class QuoteFormTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.object(db, "DATA_DIR", Path(self.tmp.name)),
            mock.patch.object(db, "DB_PATH", Path(self.tmp.name) / "t.db"),
        ]
        for p in self.patches:
            p.start()
        db.init()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def make(self, **kw):
        items = kw.pop("items", [
            {"name": "i5-14400F", "qty": 1, "cost_price": 245000},
            {"name": "MSI PRO B760M-A DDR5", "qty": 1, "cost_price": 159000},
            {"name": "DDR5 16GB", "qty": 2, "cost_price": 61500},
            {"name": "PA120 공랭 쿨러", "qty": 1, "cost_price": 45000},
        ])
        return quote.create(kw.pop("customer", "OO상사"), None, items, issuer=kw.pop("issuer", "csinfo"), **kw)

    def test_rules(self):
        q = self.make()
        self.assertEqual(q["title"], "컴퓨터 조립")  # CPU + 메인보드 → 기본 사업명
        self.assertEqual(q["valid_days"], 3)
        self.assertEqual(lines_of(q)["DDR5 16GB"]["unit_price"], 61500)  # 마진 없이 단가 그대로
        self.assertEqual(q["labor"], [{"name": "조립 공임 (공랭 쿨러)", "qty": 1, "unit_price": 100000, "amount": 100000}])
        t = q["totals"]
        self.assertEqual(t["subtotal"], 245000 + 159000 + 123000 + 45000)
        self.assertEqual(t["supply"], t["subtotal"] + 100000)
        self.assertEqual(t["vat"], t["supply"] // 10)
        self.assertTrue(q["ready"])
        self.assertEqual(q["compat"], [])

    def test_needs_issuer_and_blocks_small_price_and_11_lines(self):
        q = self.make(issuer=None)
        self.assertFalse(q["ready"])
        self.assertIn("발행 회사를 골라 주세요", q["problems"])
        q = self.make(items=[{"name": "케이블", "qty": 1, "cost_price": 900}])
        self.assertEqual(q["missing"], 1)
        self.assertEqual(q["title"], "케이블 구매")
        with self.assertRaises(ValueError):
            self.make(items=[{"name": f"품목{i}", "qty": 1, "cost_price": 5000} for i in range(51)])

    def test_compat_warning(self):
        q = self.make(items=[
            {"name": "라이젠5 7600", "qty": 1, "cost_price": 250000},
            {"name": "B760M 보드", "qty": 1, "cost_price": 150000},
            {"name": "DDR4 16GB", "qty": 1, "cost_price": 40000},
        ])
        self.assertEqual(len(q["compat"]), 1)
        self.assertIn("소켓", q["compat"][0])
        self.assertEqual(q["labor"], [])

    def test_fill_template(self):
        q = self.make(reference="구매팀 김OO")
        data, warnings = quote_form.fill(q)
        ws = load_workbook(io.BytesIO(data)).active
        self.assertEqual(ws["A4"].value, "OO상사")
        self.assertIn("견적일로부터 3일", ws["A8"].value)
        self.assertIn("구매팀 김OO", ws["A9"].value)
        self.assertEqual(ws["E4"].value, "샘플정보기술")
        self.assertEqual(ws["C28"].value, "OO은행 000-0000-0000-00 홍길동")
        self.assertEqual((ws["A18"].value, ws["B18"].value, ws["E18"].value, ws["F18"].value), (1, "CPU", 1, 245000))
        self.assertEqual(ws["B20"].value, "메모리")
        self.assertEqual(ws["C32"].value, "조립 공임 (공랭 쿨러)")
        self.assertEqual(ws["F32"].value, 100000)
        self.assertEqual(ws["G41"].value, "=ROUNDDOWN(G40/10,0)")  # 양식 수식 유지
        z = zipfile.ZipFile(io.BytesIO(data))
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
        total = q["totals"]["total"]
        self.assertIn(f"<f>G41+G40</f><v>{total}</v>", sheet)  # 결과값도 함께 저장
        self.assertIn(f"{quote_form.korean_amount(total)}원정", sheet)
        names = z.namelist()
        self.assertIn("xl/media/logo_csinfo.png", names)
        self.assertIn("xl/media/seal_csinfo.png", names)
        drawing = z.read("xl/drawings/drawing1.xml").decode()
        self.assertEqual(drawing.count("<xdr:pic>"), 2)
        self.assertIn("<a:t>인</a:t>", drawing)  # (인) 글상자
        self.assertIn('fullCalcOnLoad="1"', z.read("xl/workbook.xml").decode())

    def test_more_than_10_lines_grows_rows(self):
        items = [{"name": f"품목{i}", "qty": 1, "cost_price": 10000 * (i + 1)} for i in range(13)]
        items.append({"name": "PA120 공랭 쿨러", "qty": 1, "cost_price": 45000})
        q = self.make(items=items)
        data, _ = quote_form.fill(q)
        ws = load_workbook(io.BytesIO(data)).active
        # 14줄 → 4줄 늘어남: 소계 30→34, 공임 32→36, 총계 42→46
        self.assertEqual(ws["C31"].value, "PA120 공랭 쿨러")
        self.assertEqual(ws["G31"].value, "=F31*E31")
        self.assertEqual(ws["C32"].value, "OO은행 000-0000-0000-00 홍길동")
        self.assertEqual(ws["B34"].value, "자재 소계")
        self.assertEqual(ws["G34"].value, "=SUM(G18:G33)")
        self.assertEqual(ws["C36"].value, "조립 공임 (공랭 쿨러)")
        self.assertEqual(ws["G42"].value, "=SUM(G36:G41)")
        self.assertEqual(ws["G46"].value, "=G45+G44")
        self.assertIn("A36:A40", [str(m) for m in ws.merged_cells.ranges])
        self.assertEqual(ws.row_dimensions[46].height, 19.5)
        self.assertIn("$A$1:$H$46", ws.print_area)
        sheet = zipfile.ZipFile(io.BytesIO(data)).read("xl/worksheets/sheet1.xml").decode()
        self.assertIn(f"<f>G45+G44</f><v>{q['totals']['total']}</v>", sheet)

    def test_korean_amount(self):
        self.assertEqual(quote_form.korean_amount(1046100), "일백사만육천일백")
        self.assertEqual(quote_form.korean_amount(100010000), "일억일만")

    def test_file_name_and_revision(self):
        q = self.make(items=[
            {"name": "RTX 5070", "qty": 1, "cost_price": 900000},
            {"name": "SSD 1TB", "qty": 1, "cost_price": 100000},
            {"name": "850W 파워", "qty": 1, "cost_price": 120000},
            {"name": "케이스", "qty": 1, "cost_price": 80000},
        ])
        base = quote_form.file_base(q)
        self.assertRegex(base, r"^\d{4}-\d{1,2}-\d{1,2} OO상사 RTX 5070, SSD 1TB, 850W 파워 외 1건 RTX 5070 외 3건 견적서$")
        data, _ = quote_form.fill(q)
        self.assertEqual(quote_form.save(q, data), base + ".xlsx")
        self.assertEqual(quote_form.save(q, data), base + " 수정1.xlsx")

    def test_export_endpoint_and_update_action(self):
        from jarvis.app import app

        q = self.make()
        client = TestClient(app)
        self.assertEqual(client.post(f"/api/quotes/{q['id']}/approve").status_code, 200)
        r = client.get(f"/api/quotes/{q['id']}/xlsx")
        self.assertEqual(r.status_code, 200)
        first = re.search(r"filename\*=UTF-8''(.+)", r.headers["content-disposition"]).group(1)
        self.assertEqual(client.get(f"/api/quotes/{q['id']}/xlsx").headers["content-disposition"].split("''")[1], first)  # 바뀐 게 없으면 같은 파일
        # 쿨러를 수냉으로 바꾸고 RAM 수량 변경 → 공임 재계산, 기존 단가 유지, 다시 승인 필요
        base = {k: None for k in ("title", "date", "time", "place", "customer", "amount", "margin_pct", "items", "qty", "kind", "supplier", "note", "issuer", "remove")}
        out = agent.execute_action({**base, "type": "update_quote", "id": q["id"], "remove": ["PA120 공랭 쿨러"],
                                    "items": [{"name": "아크틱 360 수냉 쿨러", "qty": 1, "cost_price": 130000}, {"name": "DDR5 16GB", "qty": 4, "cost_price": None}]}, "c")
        self.assertTrue(out["ok"], out)
        q2 = quote.load(q["id"])
        self.assertEqual(q2["status"], "pending")
        self.assertEqual(lines_of(q2)["DDR5 16GB"]["cost_price"], 61500)
        self.assertEqual(q2["labor"][0]["unit_price"], 150000)
        self.assertEqual(client.post(f"/api/quotes/{q['id']}/approve").status_code, 200)
        second = client.get(f"/api/quotes/{q['id']}/xlsx").headers["content-disposition"].split("''")[1]
        self.assertNotEqual(second, first)
        self.assertTrue(second.endswith(".xlsx"))
        audit = [r["kind"] for r in db.rows("SELECT kind FROM audit")]
        self.assertIn("quote.revise", audit)


if __name__ == "__main__":
    unittest.main()
