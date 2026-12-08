"""받아쓰기 교정 규칙 테스트 (모델 없이)."""

import unittest

from jarvis.stt import correct


class CorrectTest(unittest.TestCase):
    def test_gpu_number_and_quantity_split(self):
        self.assertEqual(correct("RTX 5072개 견적"), "RTX 5070 2개 견적")
        self.assertEqual(correct("RTX 50702개"), "RTX 5070 2개")
        self.assertEqual(correct("RTX 507010장"), "RTX 5070 10장")

    def test_korean_readings(self):
        self.assertEqual(correct("5070 티아이 하나"), "5070 Ti 하나")
        self.assertEqual(correct("디디알 파이브 32기가 2개"), "DDR5 32GB 2개")
        self.assertEqual(correct("알티엑스 5080 1테라"), "RTX 5080 1TB")

    def test_leaves_normal_text(self):
        for t in ("삼성 SSD 2개", "2024년 12월 10일", "245만원 입금", "RTX 5070 2개"):
            self.assertEqual(correct(t), t)


if __name__ == "__main__":
    unittest.main()
