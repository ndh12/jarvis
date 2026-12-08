"""컴퓨존 파서 골든 테스트. 실행: cd server && .venv/bin/python -m unittest -v

fixtures/compuzone_search_rtx5070.html = 2026-12-06 실제 검색 결과(search_list.php, EUC-KR).
사이트 구조가 바뀌면 새 스냅샷을 저장하고 SELECTORS를 고친 뒤 이 테스트를 갱신한다.
"""

import unittest
from pathlib import Path

from jarvis.sources import compuzone as cz

HTML = (Path(__file__).parent / "fixtures" / "compuzone_search_rtx5070.html").read_bytes().decode("cp949", "replace")


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.products = cz.parse(HTML)

    def test_reads_all_items(self):
        self.assertEqual(len(self.products), 20)

    def test_first_item_fields(self):
        p = self.products[0]
        self.assertEqual(p.product_no, "1219561")
        self.assertEqual(p.name, "[MSI] 지포스 RTX 5070 벤투스 2X OC D7 12GB")
        self.assertEqual(p.price, 1_379_000)
        self.assertFalse(p.in_stock)  # 스냅샷 시점 품절
        self.assertTrue(p.url.endswith("ProductNo=1219561"))

    def test_every_item_has_price(self):
        self.assertTrue(all(p.price and p.price > 10_000 for p in self.products))

    def test_changed_structure_raises(self):
        broken = HTML.replace("prd_info_name", "renamed_name")
        with self.assertRaises(cz.ParserError):
            cz.parse(broken)

    def test_no_results_is_empty(self):
        self.assertEqual(cz.parse("<div>검색결과가 없습니다</div>"), [])


class MatchTest(unittest.TestCase):
    def setUp(self):
        self.products = cz.parse(HTML)

    def pick(self, q):
        best, _ = cz.best_match(q, self.products)
        return best

    def test_english_alias_matches_korean_name(self):
        self.assertIn("벤투스", self.pick("RTX 5070 VENTUS").name)

    def test_plain_model_avoids_ti(self):
        self.assertNotIn("Ti", self.pick("RTX 5070").name)

    def test_ti_requires_ti(self):
        self.assertIn("Ti", self.pick("RTX 5070 Ti").name)
        self.assertIn("Ti", self.pick("RTX 5070ti").name)

    def test_prefers_in_stock_on_tie(self):
        self.assertTrue(self.pick("RTX 5070").in_stock)

    def test_wrong_number_matches_nothing(self):
        self.assertIsNone(self.pick("RTX 5080"))


class SystemFilterTest(unittest.TestCase):
    def mk(self, name, spec, price=1_000_000):
        return cz.Product("1", name, price, True, "https://www.compuzone.co.kr/x", spec)

    def test_assembled_pc_is_system(self):
        pc = self.mk("[컴퓨존] 아이웍스X-0352 (7800X3D/5070Ti)", "라이젠7 7800X3D / AMD B650 / 16GB RAM / 지포스 RTX5070 Ti / 1TB / 미들타워")
        self.assertTrue(cz.is_system(pc))

    def test_laptop_is_system(self):
        nb = self.mk("[ASUS] ROG Strix G16", "AMD 라이젠 9/16GB RAM/1TB SSD 이하/운영체제미포함/2.1~3kg")
        self.assertTrue(cz.is_system(nb))

    def test_parts_are_not_system(self):
        gpu = self.mk("[ASUS] PRIME 지포스 RTX 5070 Ti", "RTX 5070 Ti / GDDR7 / 정격파워 750W 이상")
        cpu = self.mk("[AMD] 라이젠7 그래니트 9800X3D (8코어/16스레드)", "AMD / 라이젠7 / 9800X3D / 8코어")
        ram = self.mk("[삼성전자] 삼성 DDR5 PC5-44800", "DDR5 / 16GB / 5600MHz")
        self.assertFalse(any(cz.is_system(p) for p in (gpu, cpu, ram)))

    def test_part_query_skips_system(self):
        pc = self.mk("[컴퓨존] 아이웍스X (7800X3D/5070Ti)", "라이젠7 7800X3D / 16GB RAM / RTX5070 Ti / 미들타워", 3_600_000)
        gpu = self.mk("[ASUS] PRIME 지포스 RTX 5070 Ti", "RTX 5070 Ti / GDDR7", 2_299_000)
        best, _ = cz.best_match("RTX 5070 Ti", [pc, gpu])
        self.assertIs(best, gpu)


if __name__ == "__main__":
    unittest.main()
