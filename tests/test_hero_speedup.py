"""Hero 10/10 and safe scan speedup (2026-12-15).

Pins: shared per-upstream rate limiting, Helius spacing tighter
than public RPC, wallet-cluster reads parallel but bounded at 3
with the sample still 6, independent check branches concurrent,
exit depth and token type deferred to /api/readouts as loading
(never unknown, never rule inputs), and the hero proof card.
No rule is cut: a full check still returns 31 rules.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))

import server  # noqa: E402
from tailscout.rate_limit import RateLimiter, shared_limiter  # noqa: E402
from tailscout.rpc_config import HybridRpc, RpcEndpoint  # noqa: E402
from tailscout.wallet_cluster_client import (  # noqa: E402
    MAX_PARALLEL_WALLETS, SAMPLE_HOLDERS, WalletClusterClient)

MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
HTML = (Path(__file__).resolve().parent.parent
        / "web" / "index.html").read_text(encoding="utf-8")


class TestRateLimiter(unittest.TestCase):
    def test_slots_are_spaced(self):
        sleeps = []
        now = [100.0]
        limiter = RateLimiter(
            2.0, sleep_fn=sleeps.append, clock=lambda: now[0])
        limiter.wait()
        limiter.wait()
        limiter.wait()
        self.assertEqual(sleeps, [2.0, 4.0])

    def test_zero_interval_never_sleeps(self):
        sleeps = []
        limiter = RateLimiter(0.0, sleep_fn=sleeps.append)
        limiter.wait()
        limiter.wait()
        self.assertEqual(sleeps, [])

    def test_shared_limiter_identity(self):
        a = shared_limiter("test-upstream-x", 0.5)
        b = shared_limiter("test-upstream-x", 0.5)
        c = shared_limiter("test-upstream-x", 0.0)
        self.assertIs(a, b)
        self.assertIsNot(a, c)

    def test_concurrent_waits_stay_spaced(self):
        limiter = RateLimiter(0.05)
        starts = []
        lock = threading.Lock()

        def worker():
            limiter.wait()
            with lock:
                starts.append(time.monotonic())

        threads = [threading.Thread(target=worker)
                   for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        starts.sort()
        gaps = [b - a for a, b in zip(starts, starts[1:])]
        self.assertTrue(all(g >= 0.04 for g in gaps), gaps)


class TestRpcThrottle(unittest.TestCase):
    def _rpc(self, sleeps):
        return HybridRpc(
            environ={"HELIUS_API_KEY": "test-key-not-real"},
            min_interval=1.0, sleep_fn=sleeps.append)

    def test_helius_spacing_is_quarter_second(self):
        sleeps = []
        rpc = self._rpc(sleeps)
        helius = RpcEndpoint("https://mainnet.helius-rpc.com/",
                             "solana-rpc-helius", True)
        rpc._throttle(helius)
        rpc._throttle(helius)
        self.assertEqual(len(sleeps), 1)
        self.assertAlmostEqual(sleeps[0], 0.25, delta=0.05)

    def test_public_spacing_stays_one_second(self):
        sleeps = []
        rpc = self._rpc(sleeps)
        public = RpcEndpoint("https://api.mainnet-beta.solana.com",
                             "solana-rpc-public", False)
        rpc._throttle(public)
        rpc._throttle(public)
        self.assertEqual(len(sleeps), 1)
        self.assertAlmostEqual(sleeps[0], 1.0, delta=0.05)


class TestClusterParallel(unittest.TestCase):
    def test_six_wallets_at_most_three_at_once_order_kept(self):
        client = WalletClusterClient(
            rpc_url="https://example.invalid", min_interval=0.0)
        holders = SimpleNamespace(holders=[
            {"owner": f"wallet{i}", "pct": float(i + 1),
             "cohort": None} for i in range(SAMPLE_HOLDERS)])
        active = [0]
        peak = [0]
        lock = threading.Lock()

        def fake_read(owner, now_ts):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            with lock:
                active[0] -= 1
            return {"age": {"resolved": True, "fresh_7d": False,
                            "fresh_24h": False},
                    "funder": None}

        with patch.object(client, "_wallet_read", fake_read):
            data = client.get(MINT, holders=holders)
        self.assertEqual(data.sampled_holders, SAMPLE_HOLDERS)
        self.assertGreater(peak[0], 1)
        self.assertLessEqual(peak[0], MAX_PARALLEL_WALLETS)


class _Slow:
    """Fake upstream client: every call sleeps, returns a value."""

    def __init__(self, value=None, delay=0.1):
        self.value = value
        self.delay = delay
        self.calls = []
        self.last_error = None

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append(name)
            time.sleep(self.delay)
            return self.value
        return call


class TestParallelCheckAndDeferredReadouts(unittest.TestCase):
    def test_branches_concurrent_and_readouts_deferred(self):
        info = {"symbol": "BONK", "decimals": 5,
                "description": "a meme token", "websites": [],
                "holders": {"count": 5000}}
        fakes = {
            "_client": _Slow(info),
            "_rugcheck": _Slow(None),
            "_pumpfun": _Slow(None),
            "_mint_client": _Slow(None),
            "_jupiter": _Slow(None),
            "_dexscreener": _Slow(None),
            "_trades": _Slow(None),
            "_creator_client": _Slow(None),
            "_launch_client": _Slow(None),
            "_locker_client": _Slow(None),
            "_holders_client": _Slow(None),
            "_cluster_client": _Slow(None),
        }
        # Jupiter quote/search need distinct returns.
        fakes["_jupiter"].quote_sell = lambda *a: None
        fakes["_jupiter"].search_symbol = lambda *a: []
        fakes["_jupiter"].get = lambda *a: (
            time.sleep(0.1), None)[1]
        fakes["_creator_client"].launch_payload = lambda *a: None
        pool = {"attributes": {"address": "pooladdr",
                               "base_token_price_usd": "0.00002"}}
        patches = [patch.object(server, name, fake)
                   for name, fake in fakes.items()]
        for p in patches:
            p.start()
        try:
            started = time.monotonic()
            entry = server.evaluate_pool(pool, MINT)
            elapsed = time.monotonic() - started
        finally:
            for p in patches:
                p.stop()
        # 13 slow branches at 0.1s serial would take over 1s.
        # Three dependent phases should land well under that.
        self.assertLess(elapsed, 0.8)
        self.assertEqual(len(entry["rules"]), 31)
        self.assertEqual(entry["exit_depth"]["status"], "loading")
        self.assertEqual(entry["token_type"]["status"], "loading")
        self.assertIsNone(entry["token_type"]["label"])
        self.assertEqual(entry["readout_inputs"]["decimals"], 5)
        # Exit quotes and categories never ran on the verdict path.
        self.assertNotIn("quote_sell_usdc", fakes["_jupiter"].calls)
        self.assertNotIn("coin_categories", fakes["_client"].calls)

    def test_readouts_endpoint_fills_and_stores(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "verdict.db"
            entry = {
                "token": MINT, "symbol": "BONK",
                "verdict": "warn", "rules": [],
                "price_usd": "2.0", "pool_created_at": None,
                "jupiter": {"tags": ["meme"], "launchpad": None,
                            "holder_count": 5000},
                "readout_inputs": {
                    "decimals": 6,
                    "description": "a meme token",
                    "websites": [], "holders_count": 5000},
            }
            entry["token_type"], entry["exit_depth"] = (
                server._loading_readouts())
            with patch.object(server, "DB_PATH", db_path):
                server.db_init()
                server.db_store(entry, "memo body", source="check")
                fake_jup = SimpleNamespace(
                    quote_sell_usdc=lambda mint, amt: {
                        "routable": True,
                        "out_amount": str(amt * 2),
                        "price_impact_pct": 0.1})
                fake_client = SimpleNamespace(
                    coin_categories=lambda mint: ["Meme"])
                with patch.object(server, "_jupiter", fake_jup), \
                        patch.object(server, "_client", fake_client):
                    payload = server.readouts(MINT)
                self.assertEqual(
                    payload["exit_depth"]["status"], "known")
                self.assertTrue(payload["token_type"]["label"])
                # Stored entry now carries completed readouts and
                # the memo is untouched.
                cached = server.db_cached(MINT)
                self.assertEqual(
                    cached["entry"]["exit_depth"]["status"],
                    "known")
                self.assertEqual(cached["memo_md"], "memo body")
                # Second call serves stored readouts, no upstream.
                again = server.readouts(MINT)
                self.assertEqual(
                    again["exit_depth"]["status"], "known")

    def test_readouts_unknown_mint_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(server, "DB_PATH",
                              Path(tmp) / "verdict.db"):
                server.db_init()
                self.assertIsNone(server.readouts(MINT))


class TestHero(unittest.TestCase):
    def test_hero_proof_card(self):
        self.assertIn("hero-proof", HTML)
        self.assertIn(">10/10<", HTML)
        self.assertIn("known rugs FAIL", HTML)
        self.assertIn("First version failed BONK too.", HTML)
        self.assertIn("Calibration fixed it. Backtest is public.",
                      HTML)
        self.assertIn("backtest-2026-12-05.md", HTML)

    def test_hero_before_check_box(self):
        self.assertLess(HTML.index("hero-proof"),
                        HTML.index("check-box"))

    def test_readout_loading_ui(self):
        self.assertIn("/api/readouts?mint=", HTML)
        self.assertIn("loadReadouts", HTML)
        self.assertIn("readoutExit", HTML)
        self.assertIn("readoutType", HTML)
        self.assertIn("never unknown", HTML)

    def test_no_em_dash_in_hero(self):
        start = HTML.index("hero-proof")
        segment = HTML[start:start + 1200]
        self.assertNotIn("—", segment)
        self.assertNotIn("–", segment)


if __name__ == "__main__":
    unittest.main()
