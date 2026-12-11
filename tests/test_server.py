"""Tests for web/server.py boot seeding and env-based key config.

No network: seeding reads the saved sample history, and the client
config test only constructs TailScoutClient with dummy env values.
"""

import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.coingecko_client import TailScoutClient  # noqa: E402


class TestSeedIfEmpty(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = server.DB_PATH
        server.DB_PATH = Path(self.tmp.name) / "verdict.db"
        server.db_init()  # creates table, then seeds from sample file

    def tearDown(self):
        server.DB_PATH = self.orig_db
        self.tmp.cleanup()

    def _rows(self):
        with sqlite3.connect(server.DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute(
                "SELECT mint, symbol, verdict, source, checked_at "
                "FROM checks ORDER BY checked_at DESC")]

    def test_boot_seeds_saved_history(self):
        seed = json.loads(server.SEED_PATH.read_text(encoding="utf-8"))
        expected = [c for c in seed["checks"]
                    if c.get("mint") and c.get("checked_at")]
        rows = self._rows()
        self.assertEqual(len(rows), len(expected))
        self.assertTrue(all(r["source"] == "seed" for r in rows))
        self.assertEqual({r["mint"] for r in rows},
                         {c["mint"] for c in expected})

    def test_seed_is_idempotent(self):
        before = len(self._rows())
        self.assertEqual(server.db_seed_if_empty(), 0)
        self.assertEqual(len(self._rows()), before)

    def test_seed_skips_missing_file(self):
        with tempfile.TemporaryDirectory() as other:
            server.DB_PATH = Path(other) / "fresh.db"
            with sqlite3.connect(server.DB_PATH) as conn:
                conn.execute(
                    "CREATE TABLE checks (id INTEGER PRIMARY KEY, "
                    "mint TEXT, symbol TEXT, verdict TEXT, "
                    "score_summary TEXT, memo_md TEXT, entry_json TEXT, "
                    "source TEXT, checked_at TEXT)")
            self.assertEqual(
                server.db_seed_if_empty(Path(other) / "nope.json"), 0)


class TestEnvKeyConfig(unittest.TestCase):
    def test_key_and_plan_read_from_environment(self):
        old_key = os.environ.get("COINGECKO_API_KEY")
        old_plan = os.environ.get("COINGECKO_PLAN")
        os.environ["COINGECKO_API_KEY"] = "dummy-test-value"
        os.environ["COINGECKO_PLAN"] = "pro"
        try:
            client = TailScoutClient()
            self.assertEqual(client.api_key, "dummy-test-value")
            self.assertEqual(client.plan, "pro")
            self.assertTrue(client.use_coingecko)
        finally:
            if old_key is None:
                os.environ.pop("COINGECKO_API_KEY", None)
            else:
                os.environ["COINGECKO_API_KEY"] = old_key
            if old_plan is None:
                os.environ.pop("COINGECKO_PLAN", None)
            else:
                os.environ["COINGECKO_PLAN"] = old_plan

    def test_keyless_when_env_absent(self):
        old_key = os.environ.pop("COINGECKO_API_KEY", None)
        try:
            client = TailScoutClient()
            self.assertFalse(client.use_coingecko)
        finally:
            if old_key is not None:
                os.environ["COINGECKO_API_KEY"] = old_key


class TestCorsHeaders(unittest.TestCase):
    """Cross-origin GETs must be allowed for static frontends."""

    def _handler(self):
        import io
        from unittest.mock import MagicMock
        h = server.Handler.__new__(server.Handler)
        h.wfile = io.BytesIO()
        h._headers_buffer = []
        h.send_response = MagicMock()
        h.send_header = MagicMock(
            side_effect=lambda k, v: h._headers_buffer.append((k, v)))
        h.end_headers = MagicMock()
        return h

    def test_send_includes_cors_origin(self):
        h = self._handler()
        h._send(200, b"{}", "application/json")
        self.assertIn(("Access-Control-Allow-Origin", "*"),
                      h._headers_buffer)

    def test_options_preflight(self):
        h = self._handler()
        h.do_OPTIONS()
        h.send_response.assert_called_once_with(204)
        names = {k for k, _ in h._headers_buffer}
        self.assertIn("Access-Control-Allow-Origin", names)
        self.assertIn("Access-Control-Allow-Methods", names)


class TestCacheWindows(unittest.TestCase):
    """Trending refreshes every 5 minutes; per-check cache stays 15."""

    def test_trending_cache_is_five_minutes(self):
        self.assertEqual(server.TRENDING_CACHE_SECONDS, 5 * 60)

    def test_per_check_cache_stays_fifteen_minutes(self):
        self.assertEqual(server.CACHE_SECONDS, 15 * 60)

    def test_chart_cache_is_five_minutes(self):
        self.assertEqual(server.CHART_CACHE_SECONDS, 5 * 60)


class TestTrendingSnapshotBehavior(unittest.TestCase):
    """trending() serves the background snapshot instantly; it never
    evaluates on the request path."""

    def setUp(self):
        self._saved = dict(server._trending_cache)
        self._saved_refreshing = server._trending_refreshing
        server._trending_cache["at"] = 0.0
        server._trending_cache["payload"] = None
        server._trending_refreshing = False

    def tearDown(self):
        server._trending_cache.update(self._saved)
        server._trending_refreshing = self._saved_refreshing

    def test_snapshot_served_cached_without_evaluating(self):
        from unittest.mock import patch
        payload = {"results": [{"verdict": "warn"}],
                   "generated_at": "2026-12-11 10:00:00 UTC",
                   "cached": False}
        with patch.object(server._client, "trending_pools",
                          return_value=[]) as pools:
            server._trending_cache["payload"] = payload
            first = server.trending()
            second = server.trending()
        self.assertTrue(first["cached"])
        self.assertTrue(second["cached"])
        self.assertEqual(first["generated_at"],
                         "2026-12-11 10:00:00 UTC")
        pools.assert_not_called()

    def test_no_snapshot_returns_empty_note_without_evaluating(self):
        from unittest.mock import patch
        with patch.object(server, "_compute_trending",
                          side_effect=AssertionError("must not run")):
            out = server.trending()
        self.assertEqual(out["results"], [])
        self.assertFalse(out["cached"])
        self.assertIn("note", out)


if __name__ == "__main__":
    unittest.main()
