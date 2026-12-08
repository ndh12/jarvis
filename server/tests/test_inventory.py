"""부품 재고: 수량·평균 매입가 계산, 마이너스 차단, 수정 이력, 엑셀 등록, 대화 액션."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from openpyxl import Workbook

from jarvis import agent, db, inventory as inv


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.object(db, "DATA_DIR", Path(self.tmp.name)),
            mock.patch.object(db, "DB_PATH", Path(self.tmp.name) / "t.db"),
        ]
        for p in self.patches:
            p.start()
        db.init()
        self.ssd = inv.add_part("SSD 500GB", "SSD-500", target=8, location="A선반 1칸")
        self.cust = inv.add_customer("OO상사", "010-1111-2222")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def qty(self, pid=None):
        return inv.get_part(pid or self.ssd["id"])

    def test_moving_average_and_stock(self):
        inv.add_move(self.ssd["id"], "입고", 6, unit_cost=45000)
        inv.add_move(self.ssd["id"], "입고", 4, unit_cost=50000)
        p = self.qty()
        self.assertEqual(p["qty"], 10)
        self.assertEqual(p["avg_cost"], 47000)  # (45000*6 + 50000*4) / 10
        inv.add_move(self.ssd["id"], "조립 사용", 3, customer_id=self.cust["id"], note="사무실 PC")
        p = self.qty()
        self.assertEqual(p["qty"], 7)
        self.assertEqual(p["avg_cost"], 47000)  # 출고는 평균 단가에 영향 없음
        inv.add_move(self.ssd["id"], "고객 반품", 1, customer_id=self.cust["id"])
        self.assertEqual(self.qty()["qty"], 8)

    def test_blocks_negative_and_requires_customer(self):
        with self.assertRaisesRegex(inv.InventoryError, "0개"):
            inv.add_move(self.ssd["id"], "불량", 1)
        inv.add_move(self.ssd["id"], "입고", 2, unit_cost=45000)
        with self.assertRaisesRegex(inv.InventoryError, "2개"):
            inv.add_move(self.ssd["id"], "조립 사용", 3, customer_id=self.cust["id"])
        with self.assertRaisesRegex(inv.InventoryError, "고객"):
            inv.add_move(self.ssd["id"], "수리 사용", 1)

    def test_last_one_allowed_with_warning(self):
        inv.add_move(self.ssd["id"], "입고", 4, unit_cost=45000)
        r = inv.add_move(self.ssd["id"], "조립 사용", 1, customer_id=self.cust["id"])
        self.assertEqual(r["warn"], "재고가 3개 남았어요.")
        self.assertEqual(r["part"]["status"], "low")
        r = inv.add_move(self.ssd["id"], "조립 사용", 3, customer_id=self.cust["id"])
        self.assertEqual(r["warn"], "재고가 0개가 됐어요.")
        self.assertEqual(r["part"]["status"], "out")

    def test_edit_keeps_history_and_rejects_negative_past(self):
        m1 = inv.add_move(self.ssd["id"], "입고", 5, unit_cost=40000, date="2026-12-01")["move"]
        inv.add_move(self.ssd["id"], "조립 사용", 4, customer_id=self.cust["id"], date="2026-12-03")
        # 입고 수량을 3으로 줄이면 12/03 출고 시점에 마이너스 → 거부
        with self.assertRaisesRegex(inv.InventoryError, "그 시점 재고"):
            inv.update_move(m1["id"], qty=3)
        inv.update_move(m1["id"], qty=6, unit_cost=42000)
        p = self.qty()
        self.assertEqual((p["qty"], p["avg_cost"]), (2, 42000))
        h = inv.history("move", m1["id"])
        self.assertEqual(h[0]["before"], {"qty": 5, "unit_cost": 40000})
        self.assertEqual(h[0]["after"], {"qty": 6, "unit_cost": 42000})
        # 입고를 취소하면 출고가 마이너스가 되므로 거부
        with self.assertRaises(inv.InventoryError):
            inv.void_move(m1["id"])

    def test_price_adjust_applies_from_now(self):
        inv.add_move(self.ssd["id"], "입고", 2, unit_cost=40000)
        inv.set_prices(self.ssd["id"], avg_cost=50000, sale_price=65000)
        inv.add_move(self.ssd["id"], "입고", 2, unit_cost=60000)
        p = self.qty()
        self.assertEqual((p["avg_cost"], p["sale_price"]), (55000, 65000))
        self.assertEqual(inv.history("part", self.ssd["id"])[0]["before"], {"avg_cost": 40000, "sale_price": None})

    def test_duplicate_model_rejected(self):
        with self.assertRaisesRegex(inv.InventoryError, "이미"):
            inv.add_part("다른 이름", "ssd 500")

    def test_match_stock_for_quotes(self):
        pool = inv.parts()
        self.assertEqual(inv.match_stock("삼성 SSD-500 2TB", pool)["id"], self.ssd["id"])
        self.assertIsNone(inv.match_stock("RTX 5070", pool))

    def test_import_preview_and_commit(self):
        wb = Workbook()
        ws = wb.active
        ws.append(inv.IMPORT_COLUMNS)
        ws.append(["DDR5 16GB", "DDR5-16", "컴퓨터 부품", "삼성", "A선반 2칸", 3, "30,000", 45000, 6])
        ws.append(["중복", "SSD-500", "", "", "", 1, 1000, None, 0])
        ws.append([None, "모델만", "", "", "", 1, 1, 1, 1])
        buf = io.BytesIO()
        wb.save(buf)
        items = inv.parse_import(buf.getvalue())
        self.assertEqual([i["ok"] for i in items], [True, False, False])
        res = inv.commit_import(buf.getvalue())
        self.assertEqual((res["added"], res["skipped"]), (1, 2))
        ram = inv.find_part("DDR5-16")
        self.assertEqual((ram["qty"], ram["avg_cost"], ram["target"]), (3, 30000, 6))

    def test_agent_stock_actions(self):
        base = {"id": None, "title": None, "date": None, "time": None, "place": None, "customer": None,
                "amount": None, "margin_pct": None, "items": None, "qty": None, "kind": None, "supplier": None, "note": None}
        r = agent.execute_action({**base, "type": "stock_in", "id": self.ssd["id"], "qty": 5, "amount": 45000, "supplier": "컴퓨존"}, "c")
        self.assertTrue(r["ok"], r)
        self.assertIn("0 → 5개", r["text"])
        r = agent.execute_action({**base, "type": "stock_out", "id": self.ssd["id"], "qty": 2, "kind": "조립 사용"}, "c")
        self.assertFalse(r["ok"])  # 고객 없음
        r = agent.execute_action({**base, "type": "stock_out", "id": self.ssd["id"], "qty": 2, "kind": "조립 사용", "customer": "새고객"}, "c")
        self.assertTrue(r["ok"], r)
        self.assertIn("새 고객", r["text"])
        self.assertIn("3개 남았어요", r["text"])
        r = agent.execute_action({**base, "type": "stock_out", "id": self.ssd["id"], "qty": 9, "kind": "수리 사용", "customer": "OO상사"}, "c")
        self.assertFalse(r["ok"])
        self.assertIn("재고는 3개", r["text"])
        r = agent.execute_action({**base, "type": "stock_in", "title": "RTX 5070 벤투스", "qty": 1}, "c")
        self.assertTrue(r["ok"])
        self.assertIn("새 부품 등록", r["text"])
        self.assertIn("RTX 5070 벤투스", agent.build_prompt("재고 알려줘", "c"))


if __name__ == "__main__":
    unittest.main()
