"""Tests for parallel compare and async compare jobs.

No network: compare uses fake check/resolve functions. The live
site measured 100s for BONK vs RAY serially (2026-12-11), past
the edge proxy limit; the fix is a bounded worker pool plus a
background job the browser polls, so a dropped connection never
loses the compare.
"""

import importlib.util
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def _fake_check(results, delay=0.0, record=None):
    def check(mint):
        if record is not None:
            with record["lock"]:
                record["active"] += 1
                record["peak"] = max(record["peak"], record["active"])
            time.sleep(delay)
            with record["lock"]:
                record["active"] -= 1
        r = results[mint]
        return {"mint": mint, "symbol": r["symbol"],
                "verdict": r["verdict"], "counts": r["counts"],
                "entry": {"critical_fails": r.get("critical", []),
                          "token_type": {"label": r.get("type", "Unclear")}},
                "cached": False, "checked_at": "2026-12-11 00:00:00 UTC"}
    return check


def _fake_resolve(mints):
    def resolve(raw):
        return mints.get(raw), None
    return resolve


_RESULTS = {
    "MintA1111111111111111111111111111111": {
        "symbol": "AAA", "verdict": "pass",
        "counts": {"pass": 25, "warn": 2, "fail": 0, "unknown": 4,
                   "total": 31}},
    "MintB2222222222222222222222222222222": {
        "symbol": "BBB", "verdict": "warn",
        "counts": {"pass": 20, "warn": 5, "fail": 3, "unknown": 3,
                   "total": 31}},
    "MintC3333333333333333333333333333333": {
        "symbol": "CCC", "verdict": "fail",
        "counts": {"pass": 10, "warn": 2, "fail": 5, "unknown": 14,
                   "total": 31}, "critical": ["mint_authority"]},
    "MintD4444444444444444444444444444444": {
        "symbol": "DDD", "verdict": "warn",
        "counts": {"pass": 22, "warn": 3, "fail": 1, "unknown": 5,
                   "total": 31}},
}
_MINTS = {r["symbol"]: m for m, r in _RESULTS.items()}


class TestParallelCompare(unittest.TestCase):
    def test_four_tokens_run_concurrently(self):
        record = {"lock": threading.Lock(), "active": 0, "peak": 0}
        check = _fake_check(_RESULTS, delay=0.3, record=record)
        start = time.monotonic()
        out = server.compare_tokens(
            ["AAA", "BBB", "CCC", "DDD"], check_fn=check,
            resolve_fn=_fake_resolve(_MINTS))
        wall = time.monotonic() - start
        self.assertLess(wall, 0.9, "4 x 0.3s serial would take 1.2s")
        self.assertGreaterEqual(record["peak"], 2,
                                "workers must overlap")
        self.assertEqual([r["symbol"] for r in out["results"]],
                         ["AAA", "BBB", "CCC", "DDD"])

    def test_error_row_survives_parallel_run(self):
        def check(mint):
            if mint.startswith("MintB"):
                raise RuntimeError("boom")
            return _fake_check(_RESULTS)(mint)
        out = server.compare_tokens(
            ["AAA", "BBB", "CCC"], check_fn=check,
            resolve_fn=_fake_resolve(_MINTS))
        self.assertEqual(len(out["results"]), 3)
        self.assertIn("error", out["results"][1])
        self.assertEqual(out["results"][0]["symbol"], "AAA")
        self.assertIsNotNone(out["recommendation"])

    def test_on_result_callback_fires_per_token(self):
        seen = []
        server.compare_tokens(
            ["AAA", "BBB"], check_fn=_fake_check(_RESULTS),
            resolve_fn=_fake_resolve(_MINTS),
            on_result=lambda idx, row: seen.append(idx))
        self.assertEqual(sorted(seen), [0, 1])

    def test_evaluation_semaphore_bounds_live_checks(self):
        self.assertEqual(server._eval_sem._value, 2)


class TestCompareJobs(unittest.TestCase):
    def test_job_runs_and_polls_to_done(self):
        job = server._start_compare_job(
            ["AAA", "BBB"], check_fn=_fake_check(_RESULTS, delay=0.2),
            resolve_fn=_fake_resolve(_MINTS))
        self.assertEqual(job["status"], "running")
        self.assertEqual(job["total"], 2)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            public = server._compare_job_public(job)
            if public["status"] == "done":
                break
            time.sleep(0.05)
        public = server._compare_job_public(job)
        self.assertEqual(public["status"], "done")
        self.assertEqual(public["done"], 2)
        self.assertEqual([r["symbol"] for r in public["results"]],
                         ["AAA", "BBB"])
        self.assertIsNotNone(public["recommendation"])

    def test_job_reports_partial_progress(self):
        def staggered(mint):
            time.sleep({"MintA1111111111111111111111111111111": 0.1,
                        "MintB2222222222222222222222222222222": 1.2,
                        "MintC3333333333333333333333333333333": 1.2}[mint])
            return _fake_check(_RESULTS)(mint)
        job = server._start_compare_job(
            ["AAA", "BBB", "CCC"], check_fn=staggered,
            resolve_fn=_fake_resolve(_MINTS))
        time.sleep(0.5)
        public = server._compare_job_public(job)
        self.assertEqual(public["status"], "running")
        self.assertGreaterEqual(public["done"], 1)
        self.assertLessEqual(public["done"], 2)
        deadline = time.monotonic() + 5
        while server._compare_job_public(job)["status"] != "done":
            if time.monotonic() > deadline:
                break
            time.sleep(0.05)
        self.assertEqual(
            server._compare_job_public(job)["status"], "done")

    def test_job_validation_matches_compare(self):
        with self.assertRaises(ValueError):
            server._start_compare_job(["AAA"])
        with self.assertRaises(ValueError):
            server._start_compare_job(["A", "B", "C", "D", "E"])

    def test_unknown_job_lookup(self):
        self.assertIsNone(server._get_compare_job("no-such-job"))


class TestCompareFrontend(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "web" / "index.html").read_text(
            encoding="utf-8")

    def test_job_polling_present(self):
        self.assertIn('"/api/compare/"', self.html)
        self.assertIn("Checked ", self.html)
        self.assertIn("of ", self.html)
        self.assertIn("renderCompare", self.html)
        self.assertIn("job_id", self.html)

    def test_no_generic_silent_failure(self):
        self.assertIn("Connection dropped while comparing", self.html)
        self.assertIn("keeps running on the server", self.html)


if __name__ == "__main__":
    unittest.main()
