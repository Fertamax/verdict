"""Tests for clickable citations, the pre-trade guard, and the
boot cache warm-up (2026-12-14 fast and safe improvements).

Citations only link to public pages for the exact mint or pool in
the entry. The guard warns in plain words, never calls PASS safe,
and never executes anything. Warm-up is serial, failure tolerant,
and disableable by env.
"""

import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server_citations", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.citations import (  # noqa: E402
    citations_for, pre_trade_guard, source_links)

MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
POOL = "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm"


def _entry(**over):
    entry = {
        "token": MINT,
        "pool_address": POOL,
        "verdict": "warn",
        "sources": {
            "pools": "geckoterminal",
            "lp_locked": "rugcheck",
            "token2022": "solana-rpc-mint",
            "creator": "unavailable",
            "exit_depth": "jupiter-swap-quote",
        },
        "creator": {"payer_wallet": MINT},
    }
    entry.update(over)
    return entry


class TestCitations(unittest.TestCase):
    def test_pool_and_mint_pages(self):
        links = source_links(_entry())
        self.assertEqual(
            links["geckoterminal"]["url"],
            f"https://www.geckoterminal.com/solana/pools/{POOL}")
        self.assertEqual(
            links["dexscreener"]["url"],
            f"https://dexscreener.com/solana/{POOL}")
        self.assertEqual(
            links["rugcheck"]["url"],
            f"https://rugcheck.xyz/tokens/{MINT}")
        self.assertEqual(
            links["solscan"]["url"],
            f"https://solscan.io/token/{MINT}")
        self.assertEqual(
            links["jupiter"]["url"], f"https://jup.ag/tokens/{MINT}")

    def test_per_source_mapping_and_unavailable_skipped(self):
        cites = citations_for(_entry())
        self.assertIn("geckoterminal", cites["pools"]["url"])
        self.assertIn("rugcheck.xyz", cites["lp_locked"]["url"])
        self.assertIn("solscan.io", cites["token2022"]["url"])
        self.assertIn("jup.ag", cites["exit_depth"]["url"])
        self.assertNotIn("creator", cites)

    def test_no_addresses_no_invented_links(self):
        entry = _entry(token=None, pool_address=None, creator={})
        self.assertEqual(source_links(entry), {})
        self.assertEqual(citations_for(entry), {})

    def test_bad_address_dropped(self):
        links = source_links(_entry(token="not an address!!", creator={},
                                    pool_address="../../etc"))
        self.assertEqual(links, {})


class TestPreTradeGuard(unittest.TestCase):
    def test_fail_says_do_not_buy(self):
        guard = pre_trade_guard(_entry(verdict="fail"),
                                {"fail": 2, "warn": 1, "unknown": 3})
        self.assertEqual(guard["level"], "fail")
        self.assertIn("Do not buy", guard["headline"])
        self.assertIn("2 failed", guard["body"])

    def test_pass_never_safe(self):
        guard = pre_trade_guard(_entry(verdict="pass"),
                                {"fail": 0, "warn": 0, "unknown": 0})
        self.assertIn("not a safety guarantee", guard["body"])
        self.assertNotIn("safe to buy", guard["headline"].lower())

    def test_warn_and_unknown_wording(self):
        warn = pre_trade_guard(_entry(verdict="warn"))
        self.assertIn("be careful", warn["headline"])
        unknown = pre_trade_guard(_entry(verdict="unknown"))
        self.assertIn("high risk", unknown["body"])

    def test_swap_link_and_no_execution_note(self):
        guard = pre_trade_guard(_entry())
        self.assertEqual(guard["swap_url"],
                         f"https://jup.ag/swap/SOL-{MINT}")
        self.assertIn("does not execute", guard["note"])
        self.assertIn("never connects your wallet", guard["note"])

    def test_no_em_dash_in_guard_copy(self):
        for verdict in ("pass", "warn", "fail", "unknown"):
            guard = pre_trade_guard(_entry(verdict=verdict))
            self.assertNotIn("—", guard["headline"] + guard["body"])


class TestCheckMintWiring(unittest.TestCase):
    def test_check_mint_attaches_citations_and_guard(self):
        result = {"mint": MINT, "verdict": "warn",
                  "counts": {"fail": 0, "warn": 2, "unknown": 1},
                  "entry": _entry()}
        with patch.object(server, "_check_mint_inner",
                          return_value=dict(result)):
            out = server.check_mint(MINT)
        self.assertIn("pools", out["citations"])
        self.assertIn("rugcheck", out["source_links"])
        self.assertEqual(out["pre_trade_guard"]["level"], "warn")


class TestWarmup(unittest.TestCase):
    def test_defaults_are_the_five_popular_tokens(self):
        self.assertEqual(len(server.warmup_mints("")), 5)
        self.assertIn(MINT, server.warmup_mints(""))

    def test_env_disable_and_override(self):
        self.assertEqual(server.warmup_mints("0"), [])
        self.assertEqual(server.warmup_mints(MINT + ",junk"), [MINT])

    def test_warmup_serial_and_failure_tolerant(self):
        calls = []

        def fake_check(mint):
            calls.append(mint)
            if len(calls) == 2:
                raise RuntimeError("upstream down")
            return {"verdict": "warn"}

        done = server.warmup_once(check_fn=fake_check,
                                  mints=["A" * 32, "B" * 32, "C" * 32])
        self.assertEqual(calls, ["A" * 32, "B" * 32, "C" * 32])
        self.assertEqual(done, ["A" * 32, "C" * 32])

    def test_start_warmup_disabled_by_env(self):
        with patch.dict("os.environ", {"WARMUP_TOKENS": "0"}):
            self.assertIsNone(server.start_warmup())


class TestFrontendMarkers(unittest.TestCase):
    def test_index_has_citations_and_guard(self):
        html = (ROOT / "web" / "index.html").read_text()
        self.assertIn("citeLink", html)
        self.assertIn("guardHtml", html)
        self.assertIn("pre_trade_guard", html)
        self.assertIn("solscan.io/account/", html)


if __name__ == "__main__":
    unittest.main()
