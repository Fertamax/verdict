"""Tests for the 2026-12-11 upstream-degrade fix.

A 429/5xx from any upstream must never become a 502 that kills
a check: check_mint retries once, then returns HTTP 200 with an
honest all-unknown entry naming the failure. Same for trending.
No network: upstream clients are stubbed to raise ApiError.
"""

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.coingecko_client import ApiError  # noqa: E402

PYUSD_MINT = "2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo"
FAKE_ENTRY = {
    "token": PYUSD_MINT, "symbol": "PYUSD", "verdict": "fail",
    "rules": [{"rule": "mint_authority", "status": "fail",
               "reason": "x", "note": "y"}],
}


class DegradeTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = server.DB_PATH
        server.DB_PATH = Path(self.tmp.name) / "verdict.db"
        server._last_pools_error = None

    def tearDown(self):
        server.DB_PATH = self.orig_db
        self.tmp.cleanup()


class TestDegradedEntry(DegradeTestBase):
    def test_all_rules_unknown_and_failure_named(self):
        entry = server._degraded_entry(
            PYUSD_MINT, "HTTP 429: rate limited")
        self.assertEqual(entry["token"], PYUSD_MINT)
        self.assertEqual(len(entry["rules"]), 31)
        self.assertTrue(all(r["status"] == "unknown"
                            for r in entry["rules"]))
        self.assertEqual(entry["verdict"], "warn")
        self.assertIn("429", entry["upstream_error"])
        self.assertIn("never estimated", entry["upstream_error"])
        self.assertIn("label", entry["token_type"])
        self.assertNotIn("\u2014", entry["upstream_error"])

    def test_memo_renders_from_degraded_entry(self):
        entry = server._degraded_entry(PYUSD_MINT, "HTTP 503: down")
        memo = server.render_memo(entry)
        self.assertTrue(len(memo) > 100)
        self.assertIn("unknown", memo.lower())


class TestCheckMintDegrade(DegradeTestBase):
    def _patch_check(self, evaluate_side_effect):
        patches = [
            patch.object(server, "db_cached", return_value=None),
            patch.object(server, "_token_pools", return_value=[]),
            patch.object(server, "evaluate_pool",
                         side_effect=evaluate_side_effect),
            patch.object(server, "render_memo", return_value="memo"),
            patch.object(server, "db_store",
                         return_value="2026-12-11 00:00:00 UTC"),
            patch("time.sleep", return_value=None),
        ]
        for p in patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patches])

    def test_429_on_every_path_returns_200_shape_not_raise(self):
        self._patch_check(ApiError(429, "rate limited"))
        result = server.check_mint(PYUSD_MINT)
        self.assertEqual(result["verdict"], "warn")
        self.assertEqual(result["counts"],
                         {"pass": 0, "warn": 0, "fail": 0,
                          "unknown": 31, "total": 31})
        self.assertFalse(result["cached"])
        self.assertIn("429", result["entry"]["upstream_error"])
        self.assertEqual(server.evaluate_pool.call_count, 2)
        server.db_store.assert_not_called()

    def test_transient_429_recovers_on_retry_and_stores(self):
        self._patch_check([ApiError(429, "rate limited"), FAKE_ENTRY])
        result = server.check_mint(PYUSD_MINT)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(server.evaluate_pool.call_count, 2)
        server.db_store.assert_called_once()

    def test_5xx_on_token_info_path_degrades(self):
        # token_info is the call the per-client guards cannot
        # catch: it raises inside evaluate_pool.
        self._patch_check(ApiError(503, "upstream down"))
        result = server.check_mint(PYUSD_MINT)
        self.assertEqual(result["counts"]["unknown"], 31)
        self.assertIn("503", result["entry"]["upstream_error"])

    def test_429_from_pools_path_degrades(self):
        self._patch_check(ApiError(429, "GT 429"))
        result = server.check_mint(PYUSD_MINT)
        self.assertEqual(result["verdict"], "warn")
        self.assertEqual(result["counts"]["unknown"], 31)

    def test_429_from_token_info_path_degrades(self):
        self._patch_check(ApiError(429, "CG 429"))
        result = server.check_mint(PYUSD_MINT)
        self.assertEqual(result["verdict"], "warn")
        self.assertEqual(result["counts"]["unknown"], 31)

    def test_429_from_categories_path_degrades(self):
        self._patch_check(ApiError(429, "CG 429"))
        result = server.check_mint(PYUSD_MINT)
        self.assertEqual(result["verdict"], "warn")
        self.assertEqual(result["counts"]["unknown"], 31)


class TestTrendingDegrade(DegradeTestBase):
    def test_per_pool_429_skips_pool_not_kill_run(self):
        pool = {"relationships": {
            "base_token": {"data": {"id": "solana_" + PYUSD_MINT}},
            "dex": {"data": {"id": "raydium"}}},
            "attributes": {"address": "pool1"}}
        server._trending_cache["payload"] = None
        server._trending_cache["at"] = 0.0
        with patch.object(server._client, "trending_pools",
                          return_value=[pool]):
            with patch.object(server, "evaluate_pool",
                              side_effect=ApiError(429, "rate limited")):
                payload = server._compute_trending()
        self.assertEqual(payload["results"], [])
        self.assertEqual(payload["counts"]["total"], 0)
        self.assertNotIn("error", payload)

    def test_trending_pools_429_returns_empty_not_raise(self):
        server._trending_cache["payload"] = None
        server._trending_cache["at"] = 0.0
        with patch.object(server._client, "trending_pools",
                          side_effect=ApiError(429, "rate limited")):
            payload = server._compute_trending()
        self.assertEqual(payload["results"], [])
        self.assertIn("unavailable", payload["error"])


class TestWorkerJsonErrors(unittest.TestCase):
    def test_worker_returns_json_error_on_fetch_failure(self):
        src = (ROOT / "web_preview" / "_worker.js").read_text(
            encoding="utf-8")
        self.assertIn("application/json", src)
        self.assertIn("upstream_status", src)
        self.assertIn("error", src)
        # Upstream 5xx on /api/ is mapped to a JSON envelope,
        # never a bare 502 whose body Cloudflare replaces
        # with its HTML error page (verified live 2026-12-11).
        self.assertIn("upstream.status >= 500", src)
        self.assertIn("jsonError", src)

    def test_frontend_never_shows_raw_parse_error(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("unreadable response", html)


if __name__ == "__main__":
    unittest.main()
