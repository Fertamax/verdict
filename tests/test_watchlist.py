"""Tests for the Verdict watchlist, monitor, and Telegram gating.

No network: the monitor takes a fake check function, Telegram is
mocked at urllib.request.urlopen, and the HTTP API runs against a
local ephemeral server with a temporary SQLite database.
"""

import importlib.util
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server_watch", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

BONK = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
RAY = "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"


class WatchTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = server.DB_PATH
        server.DB_PATH = Path(self.tmp.name) / "verdict.db"
        server.db_init()
        # Drop the boot seed so baselines start empty in tests.
        with sqlite3.connect(server.DB_PATH) as conn:
            conn.execute("DELETE FROM checks")

    def tearDown(self):
        server.DB_PATH = self.orig_db
        self.tmp.cleanup()


class TestWatchCrud(WatchTestCase):
    def test_add_list_remove(self):
        row, created = server.db_watch_add(BONK, "BONK")
        self.assertTrue(created)
        self.assertEqual(row["mint"], BONK)
        self.assertEqual(row["label"], "BONK")
        self.assertTrue(row["added_at"])
        rows = server.db_watch_list()
        self.assertEqual([r["mint"] for r in rows], [BONK])
        self.assertTrue(server.db_watch_remove(BONK))
        self.assertEqual(server.db_watch_list(), [])
        self.assertFalse(server.db_watch_remove(BONK))

    def test_readd_updates_label_keeps_one_row(self):
        server.db_watch_add(BONK, "BONK")
        row, created = server.db_watch_add(BONK, "Bonk renamed")
        self.assertFalse(created)
        self.assertEqual(row["label"], "Bonk renamed")
        self.assertEqual(len(server.db_watch_list()), 1)

    def test_baseline_seeded_from_latest_check(self):
        entry = {"token": RAY, "symbol": "RAY", "verdict": "pass",
                 "rules": []}
        server.db_store(entry, "memo", source="check")
        row, _ = server.db_watch_add(RAY)
        self.assertEqual(row["label"], "RAY")
        self.assertEqual(row["last_verdict"], "pass")
        self.assertTrue(row["last_checked_at"])

    def test_watchlist_cap(self):
        with patch.object(server, "WATCHLIST_MAX", 1):
            server.db_watch_add(BONK, "BONK")
            with self.assertRaises(ValueError):
                server.db_watch_add(RAY, "RAY")


class TestChangeDetection(WatchTestCase):
    def test_first_observation_sets_baseline_without_alert(self):
        server.db_watch_add(BONK, "BONK")
        self.assertIsNone(server.record_watch_result(BONK, "warn"))
        self.assertEqual(server.db_alerts(), [])
        self.assertEqual(server.db_watch_list()[0]["last_verdict"],
                         "warn")

    def test_same_verdict_no_alert(self):
        server.db_watch_add(BONK, "BONK")
        server.record_watch_result(BONK, "warn")
        self.assertIsNone(server.record_watch_result(BONK, "warn"))
        self.assertEqual(server.db_alerts(), [])

    def test_transition_creates_alert(self):
        server.db_watch_add(BONK, "BONK")
        server.record_watch_result(BONK, "warn")
        alert = server.record_watch_result(BONK, "fail")
        self.assertIsNotNone(alert)
        self.assertEqual(alert["from_verdict"], "warn")
        self.assertEqual(alert["to_verdict"], "fail")
        stored = server.db_alerts()
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["mint"], BONK)
        self.assertEqual(server.db_watch_list()[0]["last_verdict"],
                         "fail")

    def test_missing_verdict_and_unwatched_are_ignored(self):
        server.db_watch_add(BONK, "BONK")
        self.assertIsNone(server.record_watch_result(BONK, None))
        self.assertIsNone(server.record_watch_result(RAY, "fail"))
        self.assertEqual(server.db_alerts(), [])

    def test_monitor_once_with_fake_checker(self):
        server.db_watch_add(BONK, "BONK")
        server.db_watch_add(RAY, "RAY")
        verdicts = {BONK: "warn", RAY: "pass"}

        def fake_check(mint):
            return {"verdict": verdicts[mint],
                    "checked_at": "2026-12-09 00:00:00 UTC"}

        self.assertEqual(server.monitor_once(fake_check), [])
        verdicts[BONK] = "fail"
        created = server.monitor_once(fake_check)
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["mint"], BONK)
        # Same verdicts again: no new alert.
        self.assertEqual(server.monitor_once(fake_check), [])
        self.assertEqual(len(server.db_alerts()), 1)

    def test_monitor_once_survives_one_failure(self):
        server.db_watch_add(BONK, "BONK")
        server.db_watch_add(RAY, "RAY")
        server.record_watch_result(BONK, "warn")
        server.record_watch_result(RAY, "pass")

        def flaky(mint):
            if mint == BONK:
                raise RuntimeError("upstream down")
            return {"verdict": "warn",
                    "checked_at": "2026-12-09 00:15:00 UTC"}

        created = server.monitor_once(flaky)
        self.assertEqual([a["mint"] for a in created], [RAY])


class TestTelegramGating(WatchTestCase):
    ALERT = {"mint": BONK, "label": "BONK",
             "from_verdict": "warn", "to_verdict": "fail",
             "created_at": "2026-12-09 00:00:00 UTC"}

    def setUp(self):
        super().setUp()
        self.saved = {k: os.environ.pop(k, None) for k in
                      ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")}

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def test_disabled_without_env(self):
        self.assertFalse(server.telegram_enabled())
        with patch.object(server.urllib.request, "urlopen") as opened:
            self.assertFalse(server.telegram_notify(self.ALERT))
        opened.assert_not_called()

    def test_disabled_with_only_one_var(self):
        os.environ["TELEGRAM_BOT_TOKEN"] = "dummy-token"
        self.assertFalse(server.telegram_enabled())
        with patch.object(server.urllib.request, "urlopen") as opened:
            self.assertFalse(server.telegram_notify(self.ALERT))
        opened.assert_not_called()

    def test_sends_when_configured(self):
        os.environ["TELEGRAM_BOT_TOKEN"] = "dummy-token"
        os.environ["TELEGRAM_CHAT_ID"] = "12345"
        self.assertTrue(server.telegram_enabled())
        resp = MagicMock()
        resp.status = 200
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        with patch.object(server.urllib.request, "urlopen",
                          return_value=resp) as opened:
            self.assertTrue(server.telegram_notify(self.ALERT))
        req = opened.call_args[0][0]
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body["chat_id"], "12345")
        self.assertIn("WARN to FAIL", body["text"])
        self.assertIn(BONK, body["text"])

    def test_send_failure_returns_false(self):
        os.environ["TELEGRAM_BOT_TOKEN"] = "dummy-token"
        os.environ["TELEGRAM_CHAT_ID"] = "12345"
        with patch.object(
                server.urllib.request, "urlopen",
                side_effect=urllib.error.URLError("down")):
            self.assertFalse(server.telegram_notify(self.ALERT))


class TestWatchApi(WatchTestCase):
    def setUp(self):
        super().setUp()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0),
                                         server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                       daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def _call(self, method, path, body=None):
        data = (json.dumps(body).encode("utf-8")
                if body is not None else None)
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data,
            headers={"Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode())

    def test_watch_crud_over_http(self):
        status, payload = self._call("GET", "/api/watch")
        self.assertEqual(status, 200)
        self.assertEqual(payload["watchlist"], [])
        self.assertEqual(payload["poll_seconds"], 15 * 60)
        self.assertFalse(payload["telegram_enabled"])

        status, payload = self._call(
            "POST", "/api/watch", {"mint": BONK, "label": "BONK"})
        self.assertEqual(status, 201)
        self.assertTrue(payload["created"])

        status, payload = self._call(
            "POST", "/api/watch", {"mint": BONK, "label": "BONK"})
        self.assertEqual(status, 200)
        self.assertFalse(payload["created"])

        status, payload = self._call("GET", "/api/watch")
        self.assertEqual(len(payload["watchlist"]), 1)

        status, payload = self._call(
            "DELETE", f"/api/watch?mint={BONK}")
        self.assertEqual(status, 200)
        self.assertTrue(payload["removed"])

        status, payload = self._call("GET", "/api/watch")
        self.assertEqual(payload["watchlist"], [])

    def test_watch_rejects_invalid_mint(self):
        status, payload = self._call(
            "POST", "/api/watch", {"mint": "not a mint"})
        self.assertEqual(status, 400)
        self.assertIn("invalid mint", payload["error"])
        status, _ = self._call("DELETE", "/api/watch?mint=nope")
        self.assertEqual(status, 400)

    def test_alerts_endpoint(self):
        server.db_watch_add(BONK, "BONK")
        server.record_watch_result(BONK, "warn")
        server.record_watch_result(BONK, "fail")
        status, payload = self._call("GET", "/api/alerts")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["alerts"]), 1)
        self.assertEqual(payload["alerts"][0]["to_verdict"], "fail")


if __name__ == "__main__":
    unittest.main()
