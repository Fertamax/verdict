"""Tests for UNKNOWN-reduction fallbacks (2026-12-05 round).

Covers: RugCheck creatorBalance parsing, DexScreener pair parsing,
Jupiter token parsing, and the rules.py fallback branches (Jupiter
authority/dev/top10/devMints/launchpad, DexScreener single-sided,
wording splits). All pure, no network.
"""

import unittest

from tailscout.dexscreener_client import parse_pair
from tailscout.jupiter_client import parse_token
from tailscout.rugcheck_client import parse_report
from tailscout.rules import evaluate


def _rule(verdict, name):
    return next(r for r in verdict.results if r.rule == name)


BASE_POOL = {
    "address": "Pool1111111111111111111111111111111111111",
    "reserve_in_usd": "50000",
    "pool_created_at": "2026-01-01T00:00:00Z",
    "transactions": {"h24": {"buys": 10, "sells": 10}},
    "volume_usd": {"h24": "5000"},
}
BASE_INFO = {
    "address": "Mint1111111111111111111111111111111111111",
    "mint_authority": "no",
    "freeze_authority": "no",
    "holders": {"distribution_percentage": {"top_10": "10.0"}},
    "developer_holding_percentage": "1.0",
}


class TestRugCheckCreatorBalance(unittest.TestCase):
    def test_creator_balance_pct(self):
        report = {
            "mint": "M",
            "token": {"supply": "1000000"},
            "creatorBalance": 50000,
            "markets": [],
        }
        data = parse_report(report)
        self.assertAlmostEqual(data.creator_balance_pct, 5.0)
        self.assertEqual(data.markets_count, 0)

    def test_missing_balance_stays_none(self):
        data = parse_report({"mint": "M", "token": {"supply": "100"}})
        self.assertIsNone(data.creator_balance_pct)


class TestDexScreenerParse(unittest.TestCase):
    PAYLOAD = {"pairs": [
        {"pairAddress": "OtherPool", "dexId": "raydium",
         "liquidity": {"base": 1, "quote": 1, "usd": 2}, "priceUsd": "1"},
        {"pairAddress": "Pool1111111111111111111111111111111111111",
         "dexId": "orca",
         "liquidity": {"base": 100, "quote": 50, "usd": 300},
         "priceUsd": "2"},
    ]}

    def test_exact_match_per_side_usd(self):
        pool = parse_pair("M", self.PAYLOAD,
                          "Pool1111111111111111111111111111111111111")
        self.assertIsNotNone(pool)
        self.assertAlmostEqual(pool.base_usd, 200.0)
        self.assertAlmostEqual(pool.quote_usd, 100.0)

    def test_no_match_returns_none(self):
        self.assertIsNone(parse_pair("M", self.PAYLOAD, "Nope"))
        self.assertIsNone(parse_pair("M", self.PAYLOAD, None))
        self.assertIsNone(parse_pair("M", {}, "Pool1111111111111111111111111111111111111"))


class TestJupiterParse(unittest.TestCase):
    def test_audit_booleans_and_fields(self):
        payload = [{
            "id": "Mint1111111111111111111111111111111111111",
            "dev": "DevWallet1111111111111111111111111111111",
            "audit": {"mintAuthorityDisabled": True,
                      "freezeAuthorityDisabled": False,
                      "topHoldersPercentage": 42.5,
                      "devBalancePercentage": 1.5,
                      "devMints": 12},
            "launchpad": "pump.fun",
            "graduatedPool": "GradPool11111111111111111111111111111111",
            "holderCount": 999,
        }]
        tok = parse_token("Mint1111111111111111111111111111111111111", payload)
        self.assertTrue(tok.mint_authority_disabled)
        self.assertFalse(tok.freeze_authority_disabled)
        self.assertEqual(tok.dev_mints, 12)
        self.assertEqual(tok.launchpad, "pump.fun")

    def test_active_authority_key_means_not_disabled(self):
        payload = [{"id": "M", "mintAuthority": "SomeAuthority",
                    "audit": {}}]
        tok = parse_token("M", payload)
        self.assertFalse(tok.mint_authority_disabled)
        self.assertIsNone(tok.freeze_authority_disabled)

    def test_wrong_mint_returns_none(self):
        self.assertIsNone(parse_token("Other", [{"id": "M"}]))
        self.assertIsNone(parse_token("M", []))


class TestRuleFallbacks(unittest.TestCase):
    def test_jupiter_authority_fallback(self):
        info = dict(BASE_INFO)
        del info["mint_authority"]
        v = evaluate(BASE_POOL, info,
                     jupiter={"mint_authority_disabled": True})
        r = _rule(v, "mint_authority")
        self.assertEqual(r.status, "pass")
        self.assertIn("Jupiter audit", r.reason)

    def test_dev_holding_rugcheck_fallback(self):
        info = dict(BASE_INFO, developer_holding_percentage=None)
        v = evaluate(BASE_POOL, info,
                     rugcheck={"creator_balance_pct": 12.0})
        r = _rule(v, "dev_holding")
        self.assertEqual(r.status, "fail")
        self.assertIn("RugCheck creator balance", r.reason)

    def test_dev_holding_jupiter_fallback(self):
        info = dict(BASE_INFO, developer_holding_percentage=None)
        v = evaluate(BASE_POOL, info, rugcheck={},
                     jupiter={"dev_balance_pct": 0.5})
        r = _rule(v, "dev_holding")
        self.assertEqual(r.status, "pass")
        self.assertIn("Jupiter audit", r.reason)

    def test_top10_jupiter_fallback(self):
        info = dict(BASE_INFO, holders={})
        v = evaluate(BASE_POOL, info,
                     jupiter={"top_holders_pct": 45.0})
        r = _rule(v, "top10_holders")
        self.assertEqual(r.status, "fail")
        self.assertIn("Jupiter audit", r.reason)

    def test_single_sided_dexscreener_fallback(self):
        v = evaluate(BASE_POOL, BASE_INFO,
                     rugcheck={"market_pubkeys": [],
                               "single_sided_pools": [],
                               "near_single_sided_pools": []},
                     dexscreener={"base_usd": 100.0, "quote_usd": 0.0})
        r = _rule(v, "single_sided_pool")
        self.assertEqual(r.status, "fail")
        self.assertIn("DexScreener", r.reason)

    def test_single_sided_dexscreener_pass(self):
        v = evaluate(BASE_POOL, BASE_INFO,
                     rugcheck={"market_pubkeys": [],
                               "single_sided_pools": [],
                               "near_single_sided_pools": []},
                     dexscreener={"base_usd": 100.0, "quote_usd": 90.0})
        self.assertEqual(_rule(v, "single_sided_pool").status, "pass")

    def test_provenance_jupiter_launchpad(self):
        v = evaluate(BASE_POOL, BASE_INFO,
                     jupiter={"launchpad": "pump.fun",
                              "graduated_pool": "GradPool"})
        r = _rule(v, "pool_provenance")
        self.assertEqual(r.status, "pass")
        self.assertIn("Jupiter", r.reason)

    def test_creator_history_devmints_fallback(self):
        v = evaluate(BASE_POOL, BASE_INFO,
                     creator={"prior_launches": None,
                              "source": "pumpdata-launch",
                              "note": "not a pump.fun launch"},
                     jupiter={"dev_mints": 15})
        r = _rule(v, "creator_history")
        self.assertEqual(r.status, "warn")
        self.assertIn("devMints", r.reason)
        self.assertIn("not a pump.fun launch count", r.reason)

    def test_launch_gate_not_applicable_wording(self):
        v = evaluate(BASE_POOL, BASE_INFO,
                     launch={"is_pumpfun_launch": False,
                             "source": "pumpdata-launch"})
        for name in ("dev_already_sold", "bundle_still_held"):
            r = _rule(v, name)
            self.assertEqual(r.status, "unknown")
            self.assertIn("not applicable", r.reason)

    def test_lp_locked_no_markets_wording(self):
        v = evaluate(BASE_POOL, BASE_INFO,
                     rugcheck={"markets_count": 0})
        r = _rule(v, "lp_locked")
        self.assertEqual(r.status, "unknown")
        self.assertIn("lists no markets", r.reason)


if __name__ == "__main__":
    unittest.main()
