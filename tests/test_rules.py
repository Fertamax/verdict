"""Offline unit tests for tailscout.rules + rugcheck parsing (no network)."""

import unittest
from datetime import datetime, timedelta, timezone

from tailscout.rugcheck_client import parse_report, weighted_lp_locked_pct
from tailscout.rules import FAIL, PASS, UNKNOWN, WARN, evaluate

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def pool(**over):
    base = {
        "address": "PoolAddr1111111111111111111111111111111111",
        "name": "TEST / SOL",
        "reserve_in_usd": "50000",
        "fdv_usd": "200000",
        "volume_usd": {"h24": "5000"},
        "pool_created_at": (NOW - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "transactions": {"h24": {"buys": 120, "sells": 100}},
    }
    base.update(over)
    return base


def info(**over):
    base = {
        "address": "TokenAddr111111111111111111111111111111111",
        "symbol": "TEST",
        "mint_authority": None,
        "freeze_authority": None,
        "developer_holding_percentage": "1.5",
        "holders": {"count": 5000,
                    "distribution_percentage": {"top_10": "9.2"}},
        "websites": ["https://example.com"],
    }
    base.update(over)
    return base


def statuses(v):
    return {r.rule: r.status for r in v.results}


# Clean fixtures for the gap-closing rules (2026-12-04): classic SPL
# mint + burned LP + no insiders + immutable metadata.
CLEAN_MINT = {"program": "spl-token", "extensions": []}
# Round-3 clean creator: first-time payer (0 prior launches).
CLEAN_CREATOR = {"payer_wallet": "5SZEgtfqNmdg46BEdDWNojdhdW1eFS3CeK5wYkthCXdh",
                 "prior_launches": 0, "prior_graduations": 0,
                 "prior_rug": None, "source": "pumpdata-launch"}

CLEAN_LAUNCH = {"is_pumpfun_launch": True, "settling": False,
                "bundle_buyers_first_10s": 3,
                "bundle_supply_share_pct": 4.0,
                "launching_hold_now_pct": 2.0,
                "dev_initial_share_pct": 2.0, "dev_current_pct": 2.0,
                "source": "test"}
# Clean sampled-churn fixture (2026-12-05): low rapid round trips.
CLEAN_TRADES = {"sample_n": 300, "unique_wallets": 100,
                "total_volume_usd": 5000.0, "window_span_min": 36.0,
                "both_sides_share_pct": 40.0, "matched_share_pct": 20.0,
                "rapid_share_pct": 5.0, "rapid_window_min": 5.0}
CLEAN_RC = {
    "lp_locked_pct": 100.0, "burned_pct": 100.0, "locked_usd": 50000.0,
    "soon_unlock_usd": 0.0, "expired_lock_usd": 0.0,
    "lockers_present": False, "earliest_unlock_ts": None,
    "insider_total_pct": 0.0, "metadata_mutable": False,
    # Round-2 clean market data: evaluated pool present, both sides hold.
    "market_pubkeys": ["PoolAddr1111111111111111111111111111111111"],
    "single_sided_pools": [], "near_single_sided_pools": [],
    # Round-4 clean holder/LP data.
    "top1_ex_pool_pct": 4.0, "total_lp_providers": 12,
    "markets_count": 3,
}
# Round-4 clean sell-route + ticker fixtures.
CLEAN_QUOTE = {"routable": True, "out_amount": "306", "error_code": None}
CLEAN_TICKER = [{"id": "TokenAddr111111111111111111111111111111111",
                 "symbol": "TEST", "is_verified": True}]


class TestRules(unittest.TestCase):
    def test_clean_token_passes_except_lp_unknown(self):
        v = evaluate(pool(), info(), now=NOW)
        s = statuses(v)
        self.assertEqual(s["mint_authority"], PASS)
        self.assertEqual(s["freeze_authority"], PASS)
        self.assertEqual(s["top10_holders"], PASS)
        self.assertEqual(s["dev_holding"], PASS)
        self.assertEqual(s["liquidity"], PASS)
        self.assertEqual(s["pool_age"], PASS)
        self.assertEqual(s["buy_sell_ratio"], PASS)
        self.assertEqual(s["lp_locked"], UNKNOWN)  # honest unknown, never silent pass
        self.assertEqual(v.overall, WARN)  # unknown downgrades overall

    def test_active_mint_authority_fails(self):
        v = evaluate(pool(), info(mint_authority="yes"), now=NOW)
        self.assertEqual(statuses(v)["mint_authority"], FAIL)
        self.assertEqual(v.overall, FAIL)

    def test_active_freeze_authority_fails(self):
        v = evaluate(pool(), info(freeze_authority="yes"), now=NOW)
        self.assertEqual(statuses(v)["freeze_authority"], FAIL)

    def test_top10_bands(self):
        warn = evaluate(pool(), info(holders={"distribution_percentage": {"top_10": "22.0"}}), now=NOW)
        self.assertEqual(statuses(warn)["top10_holders"], WARN)
        fail = evaluate(pool(), info(holders={"distribution_percentage": {"top_10": "38.0"}}), now=NOW)
        self.assertEqual(statuses(fail)["top10_holders"], FAIL)

    def test_dev_holding_bands(self):
        warn = evaluate(pool(), info(developer_holding_percentage="5.0"), now=NOW)
        self.assertEqual(statuses(warn)["dev_holding"], WARN)
        fail = evaluate(pool(), info(developer_holding_percentage="12.0"), now=NOW)
        self.assertEqual(statuses(fail)["dev_holding"], FAIL)

    def test_liquidity_floor(self):
        fail = evaluate(pool(reserve_in_usd="500"), info(), now=NOW)
        self.assertEqual(statuses(fail)["liquidity"], FAIL)
        warn = evaluate(pool(reserve_in_usd="5000"), info(), now=NOW)
        self.assertEqual(statuses(warn)["liquidity"], WARN)

    def test_young_pool_warns(self):
        young = pool(pool_created_at=(NOW - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        v = evaluate(young, info(), now=NOW)
        self.assertEqual(statuses(v)["pool_age"], WARN)

    def test_wash_ratio_warns(self):
        v = evaluate(pool(transactions={"h24": {"buys": 900, "sells": 50}}), info(), now=NOW)
        self.assertEqual(statuses(v)["buy_sell_ratio"], WARN)

    def test_lp_locked_bands_when_present(self):
        ok = evaluate(pool(), info(lp_locked_percentage="100"), now=NOW,
                      rugcheck=dict(CLEAN_RC), mint=dict(CLEAN_MINT),
                      creator=dict(CLEAN_CREATOR),
                      launch=dict(CLEAN_LAUNCH),
                      trades=dict(CLEAN_TRADES),
                      sell_quote=dict(CLEAN_QUOTE),
                      ticker_matches=list(CLEAN_TICKER))
        self.assertEqual(statuses(ok)["lp_locked"], PASS)
        self.assertEqual(ok.overall, PASS)
        bad = evaluate(pool(), info(lp_locked_percentage="20"), now=NOW)
        self.assertEqual(statuses(bad)["lp_locked"], FAIL)

    def test_missing_info_is_unknown_not_pass(self):
        v = evaluate(pool(), {}, now=NOW)
        s = statuses(v)
        self.assertEqual(s["mint_authority"], UNKNOWN)
        self.assertEqual(s["top10_holders"], UNKNOWN)
        self.assertNotEqual(v.overall, PASS)

    # --- RugCheck lp_locked bands (dict form) --------------------------
    def test_rugcheck_lp_locked_bands(self):
        ok = evaluate(pool(), info(), now=NOW,
                      rugcheck={**CLEAN_RC, "lp_locked_pct": 95.0,
                                "burned_pct": 95.0},
                      mint=dict(CLEAN_MINT), creator=dict(CLEAN_CREATOR),
                      launch=dict(CLEAN_LAUNCH),
                      trades=dict(CLEAN_TRADES),
                      sell_quote=dict(CLEAN_QUOTE),
                      ticker_matches=list(CLEAN_TICKER))
        self.assertEqual(statuses(ok)["lp_locked"], PASS)
        self.assertEqual(ok.overall, PASS)
        mid = evaluate(pool(), info(), now=NOW, rugcheck={"lp_locked_pct": 34.11})
        self.assertEqual(statuses(mid)["lp_locked"], FAIL)
        warn = evaluate(pool(), info(), now=NOW, rugcheck={"lp_locked_pct": 70.0})
        self.assertEqual(statuses(warn)["lp_locked"], WARN)

    def test_rugcheck_missing_lp_stays_unknown(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck={"lp_locked_pct": None})
        self.assertEqual(statuses(v)["lp_locked"], UNKNOWN)
        self.assertNotEqual(v.overall, PASS)

    # --- RugCheck ex-pool top-10 ---------------------------------------
    def test_expool_top10_overrides_gt_upper_bound(self):
        # GT says 40% (incl. pools) but ex-pool is 12% -> PASS, both shown.
        v = evaluate(pool(), info(holders={"distribution_percentage": {"top_10": "40.6"}}),
                     now=NOW, rugcheck={"top10_ex_pool_pct": 12.0, "top10_raw_pct": 36.4})
        self.assertEqual(statuses(v)["top10_holders"], PASS)
        reason = {r.rule: r.reason for r in v.results}["top10_holders"]
        self.assertIn("ex-pool 12.0%", reason)
        self.assertIn("40.6%", reason)

    def test_expool_top10_fail_band(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck={"top10_ex_pool_pct": 36.35})
        self.assertEqual(statuses(v)["top10_holders"], FAIL)


def rugcheck_report(**over):
    base = {
        "mint": "TokenAddr111111111111111111111111111111111",
        "score_normalised": 1,
        "totalMarketLiquidity": 100000.0,
        "markets": [
            {"pubkey": "PoolAcct1111111111111111111111111111111111",
             "lp": {"lpLockedPct": 100.0, "baseUSD": 30000.0, "quoteUSD": 10000.0}},
            {"pubkey": "PoolAcct2222222222222222222222222222222222",
             "lp": {"lpLockedPct": 0.0, "baseUSD": 5000.0, "quoteUSD": 5000.0}},
        ],
        "topHolders": [
            {"address": "PoolAcct1111111111111111111111111111111111",
             "owner": "PoolOwner111111111111111111111111111111111",
             "pct": 40.0, "insider": False},
            {"address": "HolderAcct11111111111111111111111111111111",
             "owner": "HolderOwner1111111111111111111111111111111",
             "pct": 8.0, "insider": False},
            {"address": "HolderAcct22222222222222222222222222222222",
             "owner": "HolderOwner2222222222222222222222222222222",
             "pct": 4.0, "insider": False},
        ],
        "knownAccounts": {
            "PoolAcct1111111111111111111111111111111111": {"name": "Raydium Pool", "type": "AMM"},
        },
    }
    base.update(over)
    return base


class TestRugCheckParse(unittest.TestCase):
    def test_weighted_lp_locked(self):
        pct, used, weight = weighted_lp_locked_pct(rugcheck_report())
        # (100*40000 + 0*10000) / 50000 = 80.0
        self.assertAlmostEqual(pct, 80.0)
        self.assertEqual(used, 2)
        self.assertAlmostEqual(weight, 50000.0)

    def test_weighted_lp_no_markets_is_none(self):
        pct, used, _ = weighted_lp_locked_pct({"markets": []})
        self.assertIsNone(pct)
        self.assertEqual(used, 0)

    def test_expool_excludes_amm_holder(self):
        data = parse_report(rugcheck_report())
        self.assertAlmostEqual(data.top10_raw_pct, 52.0)   # 40+8+4
        self.assertAlmostEqual(data.top10_ex_pool_pct, 12.0)  # pool excluded
        self.assertEqual(data.holders_excluded, 1)
        self.assertAlmostEqual(data.lp_locked_pct, 80.0)

    def test_parse_then_evaluate_end_to_end(self):
        data = parse_report(rugcheck_report())
        v = evaluate(pool(), info(holders={"distribution_percentage": {"top_10": "52.0"}}),
                     now=NOW, rugcheck=data)
        s = statuses(v)
        self.assertEqual(s["top10_holders"], PASS)   # ex-pool 12% wins over GT 52%
        self.assertEqual(s["lp_locked"], WARN)       # 80% weighted


if __name__ == "__main__":
    unittest.main()
