"""Tests for the trending background snapshot.

Trending evaluates five tokens serially, which takes minutes and
exceeds the edge timeout, so /api/trending must never evaluate on
the request path. A background thread refreshes the snapshot every
five minutes; requests serve the last completed snapshot instantly,
or an honest empty note before the first scan finishes.
"""

import importlib.util
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server_trending", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.coingecko_client import ApiError  # noqa: E402


def _payload(results):
    return {"source": "trending pools on solana",
            "generated_at": "2026-12-11 10:00:00 UTC",
            "counts": {"pass": 0, "warn": len(results), "fail": 0,
                       "total": len(results)},
            "results": results, "cached": False,
            "attribution": server.ATTRIBUTION}


class _SnapshotCase(unittest.TestCase):
    def setUp(self):
        self._saved = dict(server._trending_cache)
        self._saved_refreshing = server._trending_refreshing
        server._trending_cache["at"] = 0.0
        server._trending_cache["payload"] = None
        server._trending_refreshing = False

    def tearDown(self):
        server._trending_cache.update(self._saved)
        server._trending_refreshing = self._saved_refreshing


class TestRefreshPopulatesSnapshot(_SnapshotCase):
    def test_refresh_stores_snapshot_then_trending_serves_it(self):
        entry = {"token": "Mint11111111111111111111111111111111",
                 "verdict": "warn"}
        with patch.object(server, "_compute_trending",
                          return_value=_payload([entry])) as compute:
            server._refresh_trending_once()
        compute.assert_called_once()
        out = server.trending()
        self.assertTrue(out["cached"])
        self.assertEqual(out["results"], [entry])
        self.assertEqual(out["generated_at"], "2026-12-11 10:00:00 UTC")

    def test_refresh_failure_keeps_last_snapshot(self):
        old = _payload([{"token": "Old", "verdict": "pass"}])
        server._trending_cache["payload"] = old
        with patch.object(server, "_compute_trending",
                          side_effect=RuntimeError("boom")):
            server._refresh_trending_once()
        out = server.trending()
        self.assertEqual(out["results"], old["results"])
        self.assertTrue(out["cached"])

    def test_refresh_empty_results_does_not_wipe_snapshot(self):
        old = _payload([{"token": "Old", "verdict": "pass"}])
        server._trending_cache["payload"] = old
        with patch.object(server, "_compute_trending",
                          return_value=_payload([])):
            server._refresh_trending_once()
        self.assertEqual(server.trending()["results"], old["results"])

    def test_concurrent_refresh_is_skipped_not_stacked(self):
        server._trending_refreshing = True
        with patch.object(server, "_compute_trending",
                          side_effect=AssertionError("must not run")):
            server._refresh_trending_once()
        self.assertEqual(server.trending()["results"], [])

    def test_refresh_flag_cleared_after_failure(self):
        with patch.object(server, "_compute_trending",
                          side_effect=RuntimeError("boom")):
            server._refresh_trending_once()
        self.assertFalse(server._trending_refreshing)


class TestComputeTrending(_SnapshotCase):
    def test_api_error_degrades_to_honest_empty(self):
        with patch.object(server._client, "trending_pools",
                          side_effect=ApiError(429, "rate limited")):
            out = server._compute_trending()
        self.assertEqual(out["results"], [])
        self.assertIn("error", out)
        self.assertFalse(out["cached"])

    def test_evaluates_pools_and_stores_results(self):
        pool = {"relationships": {"base_token": {"data": {"id": "sol"}}}}
        entry = {"token": "Mint11111111111111111111111111111111",
                 "verdict": "warn"}
        with patch.object(server._client, "trending_pools",
                          return_value=[pool]), \
                patch.object(server, "_base_token_address",
                             return_value=entry["token"]), \
                patch.object(server, "evaluate_pool",
                             return_value=entry), \
                patch.object(server, "db_store") as store:
            out = server._compute_trending()
        self.assertEqual(out["results"], [entry])
        self.assertEqual(out["counts"]["total"], 1)
        store.assert_called_once()


class TestStartTrendingRefresh(unittest.TestCase):
    def test_zero_interval_disables(self):
        self.assertIsNone(server.start_trending_refresh(0))

    def test_thread_starts_and_stops(self):
        server._trending_stop.clear()
        try:
            with patch.object(server, "_refresh_trending_once"):
                thread = server.start_trending_refresh(3600)
            self.assertIsNotNone(thread)
            self.assertTrue(thread.is_alive())
            self.assertEqual(thread.name, "verdict-trending-refresh")
            self.assertTrue(thread.daemon)
        finally:
            server._trending_stop.set()
            if thread is not None:
                thread.join(timeout=5)
            server._trending_stop.clear()

    def test_loop_runs_refresh_then_waits(self):
        calls = []

        def fake_refresh():
            calls.append(1)
            server._trending_stop.set()

        server._trending_stop.clear()
        try:
            with patch.object(server, "_refresh_trending_once",
                              side_effect=fake_refresh):
                server._trending_loop(3600)
        finally:
            server._trending_stop.clear()
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
