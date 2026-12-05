"""Tests for round-4 rules (22-29) + mint pausableConfig fix.

Sources: risk-references-round4-2026-12-05.md. All thresholds in the
new rules are PROPOSAL lines; tests pin behavior, not truth.
"""

import unittest
from datetime import datetime, timedelta, timezone

from tailscout.jupiter_client import JupiterToken, parse_token
from tailscout.mint_client import parse_mint_jsonparsed
from tailscout.rugcheck_client import parse_report
from tailscout.rules import RULE_NOTES, evaluate

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
MINT = "TokenAddr111111111111111111111111111111111"


def pool(**over):
    base = {
        "address": "PoolAddr1111111111111111111111111111111111",
        "name": "TEST / SOL",
        "reserve_in_usd": "50000",
        "fdv_usd": "200000",
        "volume_usd": {"h24": "5000"},
        "pool_created_at": (NOW - timedelta(hours=30)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "transactions": {"h24": {"buys": 120, "sells": 100}},
    }
    base.update(over)
    return base


def info(**over):
    base = {
        "address": MINT,
        "symbol": "TEST",
        "decimals": 6,
        "mint_authority": None,
        "freeze_authority": None,
        "developer_holding_percentage": "1.5",
        "holders": {"count": 5000,
                    "distribution_percentage": {"top_10": "9.2"}},
        "websites": ["https://example.com"],
    }
    base.update(over)
    return base


def by_rule(verdict):
    return {r.rule: r for r in verdict.results}


class TestRuleCount(unittest.TestCase):
    def test_29_rules_all_noted(self):
        v = evaluate(pool(), info(), now=NOW)
        self.assertEqual(len(v.results), 29)
        self.assertEqual(len(RULE_NOTES), 29)
        for r in v.results:
            # Unknowns append an open-gap sentence to the note.
            self.assertTrue(
                r.note.startswith(RULE_NOTES[r.rule]), r.rule)


class TestExtendedControls(unittest.TestCase):
    def test_confidential_and_close_warn(self):
        mint = {"program": "token-2022", "extensions": [],
                "confidential_transfer": True,
                "mint_close_authority": "Auth111"}
        r = by_rule(evaluate(pool(), info(), now=NOW, mint=mint))
        self.assertEqual(r["token2022_extended_controls"].status, "warn")
        self.assertIn("confidential", r["token2022_extended_controls"].reason)
        self.assertIn("close authority", r["token2022_extended_controls"].reason)

    def test_scaled_ui_warn(self):
        mint = {"program": "token-2022", "extensions": [],
                "scaled_ui_authority": "Auth111",
                "scaled_ui_multiplier": "1"}
        r = by_rule(evaluate(pool(), info(), now=NOW, mint=mint))
        self.assertEqual(r["token2022_extended_controls"].status, "warn")

    def test_classic_spl_pass(self):
        mint = {"program": "spl-token", "extensions": []}
        r = by_rule(evaluate(pool(), info(), now=NOW, mint=mint))
        self.assertEqual(r["token2022_extended_controls"].status, "pass")

    def test_no_mint_unknown(self):
        r = by_rule(evaluate(pool(), info(), now=NOW))
        self.assertEqual(r["token2022_extended_controls"].status, "unknown")


class TestPausableConfigName(unittest.TestCase):
    def test_jsonparsed_pausable_config(self):
        account = {"owner": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
                   "data": {"parsed": {"type": "mint", "info": {
                       "extensions": [
                           {"extension": "pausableConfig",
                            "state": {"authority": "A111", "paused": True}},
                           {"extension": "scaledUiAmountConfig",
                            "state": {"authority": "B111",
                                      "multiplier": "2"}},
                           {"extension": "confidentialTransferMint",
                            "state": {"authority": "C111"}},
                           {"extension": "mintCloseAuthority",
                            "state": {"closeAuthority": "D111"}},
                       ]}}}}
        data = parse_mint_jsonparsed(MINT, account)
        self.assertTrue(data.pausable)
        self.assertTrue(data.paused)
        self.assertEqual(data.scaled_ui_multiplier, "2")
        self.assertTrue(data.confidential_transfer)
        self.assertEqual(data.mint_close_authority, "D111")


class TestSingleHolder(unittest.TestCase):
    def test_bands(self):
        for pct, want in ((5.0, "pass"), (15.0, "warn"), (40.0, "fail")):
            rc = {"top1_ex_pool_pct": pct}
            r = by_rule(evaluate(pool(), info(), now=NOW, rugcheck=rc))
            self.assertEqual(r["single_holder"].status, want, pct)

    def test_unknown_without_rugcheck(self):
        r = by_rule(evaluate(pool(), info(), now=NOW))
        self.assertEqual(r["single_holder"].status, "unknown")

    def test_rugcheck_parse_top1(self):
        report = {"mint": MINT, "token": {"supply": 1000},
                  "topHolders": [
                      {"address": "PoolAcct", "owner": "PoolOwner",
                       "pct": 60.0},
                      {"address": "A1", "owner": "O1", "pct": 12.0},
                      {"address": "A2", "owner": "O2", "pct": 3.0}],
                  "knownAccounts": {"PoolAcct": {"type": "AMM"}},
                  "totalHolders": 123, "totalLPProviders": 7,
                  "markets": []}
        data = parse_report(report)
        self.assertEqual(data.top1_ex_pool_pct, 12.0)
        self.assertEqual(data.total_holders, 123)
        self.assertEqual(data.total_lp_providers, 7)


class TestHolderCount(unittest.TestCase):
    def test_bands(self):
        for n, want in ((10, "fail"), (100, "warn"), (5000, "pass")):
            r = by_rule(evaluate(
                pool(), info(holders={"count": n,
                                      "distribution_percentage": {}}),
                now=NOW))
            self.assertEqual(r["holder_count"].status, want, n)

    def test_rugcheck_zero_is_unpublished(self):
        r = by_rule(evaluate(
            pool(), info(holders={"distribution_percentage": {}}),
            now=NOW, rugcheck={"total_holders": 0}))
        self.assertEqual(r["holder_count"].status, "unknown")

    def test_jupiter_fallback(self):
        jup = JupiterToken(mint=MINT, holder_count=42)
        r = by_rule(evaluate(
            pool(), info(holders={"distribution_percentage": {}}),
            now=NOW, jupiter=jup))
        self.assertEqual(r["holder_count"].status, "warn")
        self.assertIn("Jupiter", r["holder_count"].reason)


class TestLiquidityRatio(unittest.TestCase):
    def test_bands(self):
        # reserve 50k (fallback, no Jupiter total): fdv 200k = 25%
        # pass; 2M = 2.5% warn; 10M = 0.5% fail
        for fdv, want in (("200000", "pass"), ("2000000", "warn"),
                          ("10000000", "fail")):
            r = by_rule(evaluate(pool(fdv_usd=fdv), info(), now=NOW))
            self.assertEqual(r["liquidity_ratio"].status, want, fdv)

    def test_jupiter_total_preferred(self):
        jup = JupiterToken(mint=MINT, total_liquidity_usd=400000.0)
        r = by_rule(evaluate(pool(fdv_usd="10000000"), info(), now=NOW,
                             jupiter=jup))
        # 400k / 10M = 4% warn, not the 0.5% single-pool fail
        self.assertEqual(r["liquidity_ratio"].status, "warn")
        self.assertIn("Jupiter total", r["liquidity_ratio"].reason)

    def test_unknown_without_fdv(self):
        r = by_rule(evaluate(pool(fdv_usd=None), info(), now=NOW))
        self.assertEqual(r["liquidity_ratio"].status, "unknown")


class TestLpProviders(unittest.TestCase):
    def test_bands(self):
        for n, want in ((1, "fail"), (3, "warn"), (9, "pass")):
            rc = {"total_lp_providers": n, "markets_count": 2}
            r = by_rule(evaluate(pool(), info(), now=NOW, rugcheck=rc))
            self.assertEqual(r["lp_providers"].status, want, n)

    def test_no_markets_unknown(self):
        rc = {"total_lp_providers": 0, "markets_count": 0}
        r = by_rule(evaluate(pool(), info(), now=NOW, rugcheck=rc))
        self.assertEqual(r["lp_providers"].status, "unknown")

    def test_zero_providers_unknown_not_fail(self):
        # RugCheck reports 0 for unindexed/CLMM tokens (TSLAx live).
        rc = {"total_lp_providers": 0, "markets_count": 4}
        r = by_rule(evaluate(pool(), info(), now=NOW, rugcheck=rc))
        self.assertEqual(r["lp_providers"].status, "unknown")


class TestSocialPresence(unittest.TestCase):
    def test_pass_with_website(self):
        r = by_rule(evaluate(pool(), info(), now=NOW))
        self.assertEqual(r["social_presence"].status, "pass")

    def test_warn_without_links(self):
        r = by_rule(evaluate(pool(), info(websites=[]), now=NOW))
        self.assertEqual(r["social_presence"].status, "warn")

    def test_dexscreener_fallback(self):
        ds = {"websites_count": 1, "socials_count": 2}
        r = by_rule(evaluate(pool(), info(websites=[]), now=NOW,
                             dexscreener=ds))
        self.assertEqual(r["social_presence"].status, "pass")


class TestSellRoute(unittest.TestCase):
    def test_routable_pass(self):
        q = {"routable": True, "out_amount": "306", "error_code": None}
        r = by_rule(evaluate(pool(), info(), now=NOW, sell_quote=q))
        self.assertEqual(r["sell_route"].status, "pass")

    def test_no_route_fails_with_reserve(self):
        # Option A2: no sell route despite real reserve is a
        # trap-class (critical) fail, not a warning.
        q = {"routable": False, "out_amount": None,
             "error_code": "NO_ROUTES_FOUND"}
        r = by_rule(evaluate(pool(), info(), now=NOW, sell_quote=q))
        self.assertEqual(r["sell_route"].status, "fail")

    def test_no_route_on_curve_unknown(self):
        q = {"routable": False, "out_amount": None,
             "error_code": "NO_ROUTES_FOUND"}
        r = by_rule(evaluate(pool(), info(), now=NOW, sell_quote=q,
                             curve_stage="on_curve"))
        self.assertEqual(r["sell_route"].status, "unknown")

    def test_not_fetched_unknown(self):
        r = by_rule(evaluate(pool(), info(), now=NOW))
        self.assertEqual(r["sell_route"].status, "unknown")


class TestTickerCollision(unittest.TestCase):
    def test_verified_namesake_warns(self):
        matches = [{"id": MINT, "symbol": "TEST", "is_verified": False},
                   {"id": "OtherMint111", "symbol": "TEST",
                    "is_verified": True}]
        r = by_rule(evaluate(pool(), info(), now=NOW,
                             ticker_matches=matches))
        self.assertEqual(r["ticker_collision"].status, "warn")

    def test_self_verified_passes(self):
        matches = [{"id": MINT, "symbol": "TEST", "is_verified": True},
                   {"id": "OtherMint111", "symbol": "TEST",
                    "is_verified": True}]
        r = by_rule(evaluate(pool(), info(), now=NOW,
                             ticker_matches=matches))
        self.assertEqual(r["ticker_collision"].status, "pass")

    def test_no_namesake_passes(self):
        matches = [{"id": MINT, "symbol": "TEST", "is_verified": None}]
        r = by_rule(evaluate(pool(), info(), now=NOW,
                             ticker_matches=matches))
        self.assertEqual(r["ticker_collision"].status, "pass")

    def test_not_fetched_unknown(self):
        r = by_rule(evaluate(pool(), info(), now=NOW))
        self.assertEqual(r["ticker_collision"].status, "unknown")


class TestJupiterParseRound4(unittest.TestCase):
    def test_verified_and_organic_parsed(self):
        payload = [{"id": MINT, "isVerified": True,
                    "organicScore": 88.5, "holderCount": 1000,
                    "audit": {}}]
        tok = parse_token(MINT, payload)
        self.assertTrue(tok.is_verified)
        self.assertEqual(tok.organic_score, 88.5)


if __name__ == "__main__":
    unittest.main()
