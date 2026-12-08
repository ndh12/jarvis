"""구글 캘린더 동기화 테스트 (가짜 구글 캘린더로, 네트워크 없이)."""

import asyncio
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from jarvis import db, gcal, store


class FakeCalendar:
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.n = 0

    async def api(self, method, path, body=None, **params):
        parts = path.split("/events")
        if method == "POST":
            self.n += 1
            gid = f"g{self.n}"
            self.items[gid] = {**body, "id": gid, "etag": f'"{self.n}"', "status": "confirmed"}
            return self.items[gid]
        if method == "DELETE":
            gid = parts[1].strip("/")
            if gid not in self.items:
                err = gcal.GoogleError("not found")
                err.status = 404
                raise err
            del self.items[gid]
            return {}
        if method == "GET":
            return {"items": list(self.items.values())}
        raise AssertionError(method)

    def add_from_phone(self, summary, start, **extra):
        self.n += 1
        gid = f"phone{self.n}"
        self.items[gid] = {"id": gid, "etag": f'"{self.n}"', "status": "confirmed", "summary": summary, "start": start, **extra}
        return gid


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.object(db, "DATA_DIR", Path(self.tmp.name)),
            mock.patch.object(db, "DB_PATH", Path(self.tmp.name) / "t.db"),
        ]
        for p in self.patches:
            p.start()
        db.init()
        gcal._kv_set("google.token", {"refresh_token": "r", "access_token": "a", "expires_at": time.time() + 3600})
        self.cal = FakeCalendar()
        self.api = mock.patch.object(gcal, "_api", self.cal.api)
        self.api.start()
        self.today = db.now().date()

    def tearDown(self):
        self.api.stop()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def sync(self):
        return asyncio.run(gcal.sync())

    def day(self, n=1):
        return (self.today + timedelta(days=n)).isoformat()

    def test_local_event_is_pushed_once(self):
        store.add_event(self.day(), "14:00", "거래처 미팅", "사무실")
        self.sync()
        self.sync()
        self.assertEqual(len(self.cal.items), 1)
        g = next(iter(self.cal.items.values()))
        self.assertEqual(g["summary"], "거래처 미팅")
        self.assertEqual(g["location"], "사무실")
        self.assertEqual(g["start"]["dateTime"], f"{self.day()}T14:00:00")
        self.assertEqual(g["end"]["dateTime"], f"{self.day()}T15:00:00")
        self.assertEqual(len(store.events()), 1)

    def test_phone_event_is_pulled_and_updated(self):
        gid = self.cal.add_from_phone("치과", {"dateTime": f"{self.day(2)}T01:30:00Z"})  # UTC → 10:30 KST
        self.cal.add_from_phone("연차", {"date": self.day(3)})
        self.sync()
        ev = {e["title"]: e for e in store.events()}
        self.assertEqual((ev["치과"]["date"], ev["치과"]["time"], ev["치과"]["origin"]), (self.day(2), "10:30", "google"))
        self.assertEqual(ev["연차"]["time"], "")  # 종일
        self.cal.items[gid].update(summary="치과 정기검진", etag='"99"')
        self.sync()
        self.assertIn("치과 정기검진", [e["title"] for e in store.events()])

    def test_delete_in_google_removes_locally(self):
        gid = self.cal.add_from_phone("회식", {"dateTime": f"{self.day()}T19:00:00+09:00"})
        self.sync()
        del self.cal.items[gid]
        self.sync()
        self.assertEqual(store.events(), [])

    def test_delete_in_jarvis_removes_in_google(self):
        eid = store.add_event(self.day(), "09:00", "출장")
        self.sync()
        store.delete_event(eid)
        self.assertEqual(store.events(), [])  # 바로 화면에서 사라짐
        self.sync()
        self.assertEqual(self.cal.items, {})
        self.assertEqual(db.rows("SELECT * FROM events"), [])

    def test_unsynced_delete_never_reaches_google(self):
        eid = store.add_event(self.day(), "09:00", "임시")
        store.delete_event(eid)
        self.sync()
        self.assertEqual(self.cal.items, {})

    def test_disconnect_keeps_jarvis_events_only(self):
        store.add_event(self.day(), "09:00", "자비스 일정")
        self.cal.add_from_phone("폰 일정", {"dateTime": f"{self.day()}T12:00:00+09:00"})
        self.sync()
        with mock.patch.object(gcal, "_http", side_effect=gcal.GoogleError("x")):
            asyncio.run(gcal.disconnect())
        self.assertEqual([e["title"] for e in store.events()], ["자비스 일정"])
        self.assertIsNone(gcal.token())

    def test_overlap(self):
        store.add_event(self.day(), "14:00", "미팅")
        self.assertEqual(len(store.overlaps(self.day(), "14:30")), 1)
        self.assertEqual(store.overlaps(self.day(), "15:00"), [])


class OAuthTest(unittest.TestCase):
    def test_only_loopback_origin(self):
        with mock.patch.object(gcal, "client", return_value={"client_id": "c", "client_secret": "s"}):
            url = gcal.start("http://127.0.0.1:5180")
            self.assertIn("redirect_uri=http%3A%2F%2F127.0.0.1%3A5180%2Fapi%2Fgoogle%2Fcallback", url)
            self.assertIn("code_challenge_method=S256", url)
            self.assertIn("calendar.events", url)
            for bad in ("http://192.168.0.10:5180", "https://evil.example", "http://127.0.0.1:5180/x"):
                with self.assertRaises(gcal.GoogleError):
                    gcal.start(bad)

    def test_unknown_state_rejected(self):
        with self.assertRaises(gcal.GoogleError):
            asyncio.run(gcal.finish("nope", "code"))


if __name__ == "__main__":
    unittest.main()
