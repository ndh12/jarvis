"""서버가 두 화면을 같이 띄우는지: 휴대폰 앱 /, 서버 컴퓨터 HUD /pc/ (빌드돼 있을 때)."""

import unittest

from fastapi.testclient import TestClient

from jarvis import app as appmod


class ScreensTest(unittest.TestCase):
    def test_pc_screen(self):
        if not (appmod.PC_DIST / "index.html").exists():
            self.skipTest("web/dist 없음 (./build.sh 전)")
        c = TestClient(appmod.app)
        r = c.get("/pc", follow_redirects=False)
        self.assertEqual(r.status_code, 307)
        self.assertEqual(r.headers["location"], "/pc/")
        r = c.get("/pc/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("/pc/assets/", r.text)

    def test_phone_screen(self):
        if not (appmod.APP_DIST / "index.html").exists():
            self.skipTest("design/app/dist 없음")
        r = TestClient(appmod.app).get("/")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("/pc/assets/", r.text)


if __name__ == "__main__":
    unittest.main()
