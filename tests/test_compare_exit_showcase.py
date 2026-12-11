"""Tests for compare mode, exit-depth readout, and the showcase strip.

No network: exit-depth math uses a fake quote function, compare
uses fake check/resolve functions, and the showcase assertions read
web/index.html from disk.
"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.exit_depth import (  # noqa: E402
    SAFE_IMPACT_PCT, TIERS_USD, compute_exit_depth,
    token_amount_for_usd)
from tailscout.jupiter_client import JupiterClient  # noqa: E402
from tailscout.memo import render_memo  # noqa: E402


def _fake_quote(out_usd, impact, routable=True):
    def fn(amount):
        if not routable:
            return {"routable": False, "out_amount": None,
                    "price_impact_pct": None, "error_code": "NO_ROUTES_FOUND"}
        return {"routable": True,
                "out_amount": str(int(out_usd * 1_000_000)),
                "price_impact_pct": impact, "error_code": None}
    return fn


def _fake_check(results):
    def check(mint):
        r = results[mint]
        return {"mint": mint, "symbol": r["symbol"],
                "verdict": r["verdict"], "counts": r["counts"],
                "entry": {"critical_fails": r.get("critical", []),
                          "token_type": {"label": r.get("type", "Unclear")}},
                "cached": False, "checked_at": "2026-12-11 00:00:00 UTC"}
    return check


class TestExitDepth(unittest.TestCase):
    def test_tiers_and_max_safe(self):
        def quote(amount):
            # impact grows with size: 1% / 4% / 12%
            usd = amount / 1_000_000 * 2.0  # price $2, 6 decimals
            impact = 1.0 if usd <= 500 else 4.0 if usd <= 2500 else 12.0
            return {"routable": True,
                    "out_amount": str(int(usd * 0.99 * 1_000_000)),
                    "price_impact_pct": impact, "error_code": None}
        ed = compute_exit_depth(quote, 2.0, 6)
        self.assertEqual([t["usd"] for t in ed["tiers"]],
                         list(TIERS_USD))
        self.assertEqual(ed["max_safe_exit_usd"], 2500)
        self.assertEqual(ed["status"], "known")
        self.assertEqual(ed["source"], "jupiter-swap-quote")

    def test_no_price_is_unknown(self):
        ed = compute_exit_depth(_fake_quote(500, 1.0), None, 6)
        self.assertEqual(ed["status"], "unknown")
        self.assertIsNone(ed["max_safe_exit_usd"])
        self.assertTrue(all(t["status"] == "unknown"
                            for t in ed["tiers"]))

    def test_no_route_is_unknown(self):
        ed = compute_exit_depth(_fake_quote(0, None, routable=False),
                                1.5, 9)
        self.assertEqual(ed["status"], "unknown")
        self.assertIsNone(ed["max_safe_exit_usd"])

    def test_all_tiers_over_impact_line(self):
        ed = compute_exit_depth(_fake_quote(400, 25.0), 2.0, 6)
        self.assertEqual(ed["status"], "known")
        self.assertIsNone(ed["max_safe_exit_usd"])

    def test_quote_failure_never_raises(self):
        def boom(amount):
            raise RuntimeError("upstream down")
        ed = compute_exit_depth(boom, 2.0, 6)
        self.assertEqual(ed["status"], "unknown")

    def test_token_amount_math(self):
        self.assertEqual(token_amount_for_usd(500, 2.0, 6), 250_000_000)
        self.assertIsNone(token_amount_for_usd(500, 0.0, 6))
        self.assertIsNone(token_amount_for_usd(500, 2.0, 99))

    def test_safe_line_is_five_percent(self):
        self.assertEqual(SAFE_IMPACT_PCT, 5.0)

    def test_memo_renders_exit_depth(self):
        entry = {
            "symbol": "TEST", "token": "TestMint11111111111111111111111111",
            "pool_name": "TEST/SOL", "pool_address": "Pool111111111111111111",
            "verdict": "warn", "rules": [], "sources": {},
            "exit_depth": compute_exit_depth(_fake_quote(490, 2.0), 2.0, 6),
        }
        memo = render_memo(entry)
        self.assertIn("## Exit depth", memo)
        self.assertIn("$500", memo)
        self.assertIn("Jupiter (swap quote)", memo)
        self.assertNotIn("trap-class", memo.split("## Exit depth")[1]
                         .split("## Rule results")[0].lower()
                         .replace("never feeds the verdict", ""))


class TestJupiterUsdcQuote(unittest.TestCase):
    def test_parses_impact_and_out_amount(self):
        client = JupiterClient()
        client._get_json = lambda url: (200, {
            "outAmount": "1234567", "priceImpactPct": "0.42"})
        q = client.quote_sell_usdc("Mint11111111111111111111111111111", 1000)
        self.assertTrue(q["routable"])
        self.assertEqual(q["out_amount"], "1234567")
        self.assertAlmostEqual(q["price_impact_pct"], 0.42)

    def test_no_routes_is_not_routable(self):
        client = JupiterClient()
        client._get_json = lambda url: (400, {"errorCode": "NO_ROUTES_FOUND"})
        q = client.quote_sell_usdc("Mint11111111111111111111111111111", 1000)
        self.assertFalse(q["routable"])
        self.assertEqual(q["error_code"], "NO_ROUTES_FOUND")

    def test_transport_failure_is_none(self):
        client = JupiterClient()
        client._get_json = lambda url: (None, None)
        self.assertIsNone(
            client.quote_sell_usdc("Mint11111111111111111111111111111", 1000))

    def test_search_symbol_still_present(self):
        # Regression: adding quote_sell_usdc once swallowed the
        # search_symbol definition; symbol search depends on it.
        self.assertTrue(callable(getattr(JupiterClient(), "search_symbol")))


class TestCompare(unittest.TestCase):
    def setUp(self):
        self.results = {
            "MintA1111111111111111111111111111111": {
                "symbol": "AAA", "verdict": "pass",
                "counts": {"pass": 22, "warn": 4, "fail": 2,
                           "unknown": 1, "total": 29}, "critical": []},
            "MintB1111111111111111111111111111111": {
                "symbol": "BBB", "verdict": "warn",
                "counts": {"pass": 19, "warn": 5, "fail": 3,
                           "unknown": 2, "total": 29},
                "critical": ["single_holder"]},
        }
        self.check = _fake_check(self.results)

    def test_two_tokens_and_recommendation(self):
        out = server.compare_tokens(
            ["MintA1111111111111111111111111111111",
             "MintB1111111111111111111111111111111"],
            check_fn=self.check)
        self.assertEqual(len(out["results"]), 2)
        self.assertEqual(out["recommendation"]["symbol"], "AAA")
        self.assertIn("no trap-class flags", out["recommendation"]["reason"])

    def test_duplicates_dropped(self):
        out = server.compare_tokens(
            ["MintA1111111111111111111111111111111",
             "minta1111111111111111111111111111111",
             "MintB1111111111111111111111111111111"],
            check_fn=self.check)
        self.assertEqual(len(out["results"]), 2)

    def test_too_few_and_too_many(self):
        with self.assertRaises(ValueError):
            server.compare_tokens(["MintA1111111111111111111111111111111"],
                                  check_fn=self.check)
        with self.assertRaises(ValueError):
            server.compare_tokens(["a", "b", "c", "d", "e"],
                                  check_fn=self.check)

    def test_unresolvable_input_is_error_row(self):
        out = server.compare_tokens(
            ["MintA1111111111111111111111111111111", "NOSUCHTOKEN"],
            check_fn=self.check,
            resolve_fn=lambda raw: (
                (raw, None) if raw.startswith("Mint") else (None, None)))
        self.assertEqual(len(out["results"]), 2)
        self.assertIn("error", out["results"][1])
        self.assertEqual(out["recommendation"]["symbol"], "AAA")

    def test_all_critical_recommendation_says_none_clean(self):
        results = {
            "MintA1111111111111111111111111111111": {
                "symbol": "AAA", "verdict": "fail",
                "counts": {"pass": 20, "warn": 3, "fail": 4,
                           "unknown": 2, "total": 29},
                "critical": ["single_holder", "mint_authority"]},
            "MintB1111111111111111111111111111111": {
                "symbol": "BBB", "verdict": "fail",
                "counts": {"pass": 18, "warn": 3, "fail": 5,
                           "unknown": 3, "total": 29},
                "critical": ["single_holder"]},
        }
        out = server.compare_tokens(
            list(results), check_fn=_fake_check(results))
        self.assertIn("none is clean", out["recommendation"]["reason"])

    def test_check_failure_is_error_row(self):
        def bad_check(mint):
            raise RuntimeError("upstream down")
        out = server.compare_tokens(
            ["MintA1111111111111111111111111111111",
             "MintB1111111111111111111111111111111"],
            check_fn=bad_check)
        self.assertTrue(all("error" in r for r in out["results"]))
        self.assertIsNone(out["recommendation"])


class TestShowcaseStrip(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")

    def test_showcase_stats_present(self):
        self.assertIn("10/10", self.html)
        self.assertIn("known rugs caught", self.html)
        self.assertIn("0</b> invented figures", self.html)
        self.assertIn("backtest-2026-12-05.md", self.html)
        self.assertIn("test-report-2026-12-05.md", self.html)

    def test_preset_mints_present(self):
        # Fartcoin (pass), BONK (warn), ZEREBRO (fail) from validation
        self.assertIn("9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump",
                      self.html)
        self.assertIn("DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
                      self.html)
        self.assertIn("8x5VqbHA8D7NkD52uNuS5nnt3PwA8pLD34ymskeSo2Wn",
                      self.html)

    def test_compare_panel_present(self):
        self.assertIn('id="compare"', self.html)
        self.assertIn('id="compareBtn"', self.html)
        self.assertIn('id="compareResult"', self.html)
        self.assertIn('"/api/compare"', self.html)
        self.assertIn('"compare"', self.html)  # PANEL_IDS entry

    def test_exit_depth_box_present(self):
        self.assertIn("Exit depth", self.html)
        self.assertIn("exit_depth", self.html)
        self.assertIn("readout only, never part of the verdict", self.html)

    def test_no_em_dashes_in_new_copy(self):
        for marker in ["showcase", "compare", "Exit depth"]:
            self.assertIn(marker, self.html)
        self.assertNotIn("—", self.html)
        self.assertNotIn("–", self.html)


if __name__ == "__main__":
    unittest.main()
