"""Offline tests for Option A2 verdict calibration (2026-12-05).

Covers: critical-vs-soft aggregation with the PASS budget,
not-applicable unknowns excluded, the LP pair counted once,
insider >100% demotion, creator_history Jupiter-fallback cap,
dev_already_sold size gate, holder_count age gate,
bundle_still_held context (concentrated vs dispersed), and the
Nansen-style holder cohort split. No network.
"""

import unittest
from datetime import datetime, timedelta, timezone

from tailscout.holders_client import from_rpc, from_rugcheck
from tailscout.rugcheck_client import RugCheckData
from tailscout.rules import (FAIL, PASS, UNKNOWN, WARN, RuleResult,
                             Verdict, evaluate)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def make_verdict(spec):
    """spec: list of (rule, status) or (rule, status, reason)."""
    v = Verdict(token="T")
    for item in spec:
        rule, status = item[0], item[1]
        reason = item[2] if len(item) > 2 else "r"
        v.results.append(RuleResult(rule, status, reason))
    return v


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


def launch(**over):
    base = {"is_pumpfun_launch": True, "settling": False,
            "bundle_buyers_first_10s": 20,
            "bundle_supply_share_pct": 40.0,
            "launching_hold_now_pct": 2.0,
            "dev_initial_share_pct": 2.0, "dev_current_pct": 2.0,
            "source": "test"}
    base.update(over)
    return base


def status(v, rule):
    return {r.rule: r.status for r in v.results}[rule]


class TestAggregation(unittest.TestCase):
    def test_critical_fail_fails_overall(self):
        v = make_verdict([("mint_authority", FAIL), ("pool_age", PASS)])
        self.assertEqual(v.overall, FAIL)
        self.assertEqual(v.critical_fails, ["mint_authority"])

    def test_soft_fails_within_budget_pass(self):
        v = make_verdict([("top10_holders", FAIL),
                          ("lp_locked", FAIL),
                          ("pool_age", PASS)])
        self.assertEqual(v.overall, PASS)

    def test_soft_fails_over_budget_warn(self):
        v = make_verdict([("top10_holders", FAIL),
                          ("dev_holding", FAIL),
                          ("wash_proxy", FAIL)])
        self.assertEqual(v.overall, WARN)

    def test_warns_over_budget_warn(self):
        v = make_verdict([("pool_age", WARN)] * 1 +
                         [(f"r{i}", WARN) for i in range(4)])
        self.assertEqual(v.overall, WARN)

    def test_unknowns_over_budget_warn(self):
        v = make_verdict([(f"r{i}", UNKNOWN, "missing") for i in range(4)])
        self.assertEqual(v.overall, WARN)

    def test_not_applicable_unknowns_excluded(self):
        v = make_verdict(
            [("dev_already_sold", UNKNOWN, "not applicable: no record"),
             ("bundle_still_held", UNKNOWN, "not applicable: no record"),
             ("sell_route", UNKNOWN, "not applicable: on curve"),
             ("pool_age", PASS)])
        self.assertEqual(v.overall, PASS)

    def test_lp_pair_counted_once(self):
        # Both LP rules fail = one soft fail, still within budget
        # even with one more soft fail elsewhere.
        v = make_verdict([("lp_locked", FAIL),
                          ("lp_lock_quality", FAIL),
                          ("top10_holders", FAIL),
                          ("pool_age", PASS)])
        self.assertEqual(v.overall, PASS)
        # And a third distinct soft fail tips it to WARN.
        v2 = make_verdict([("lp_locked", FAIL),
                           ("lp_lock_quality", FAIL),
                           ("top10_holders", FAIL),
                           ("dev_holding", FAIL)])
        self.assertEqual(v2.overall, WARN)

    def test_lp_pair_worst_status_counts(self):
        v = make_verdict([("lp_locked", PASS),
                          ("lp_lock_quality", FAIL),
                          ("top10_holders", FAIL),
                          ("dev_holding", FAIL)])
        self.assertEqual(v.overall, WARN)  # 3 effective soft fails


class TestDemotions(unittest.TestCase):
    def test_insider_over_100_warns(self):
        v = evaluate(pool(), info(), now=NOW,
                     rugcheck={"insider_total_pct": 400.8})
        self.assertEqual(status(v, "insider_network"), WARN)
        reason = {r.rule: r.reason for r in v.results}["insider_network"]
        self.assertIn("overlap", reason)

    def test_insider_45_still_fails(self):
        v = evaluate(pool(), info(), now=NOW,
                     rugcheck={"insider_total_pct": 45.0})
        self.assertEqual(status(v, "insider_network"), FAIL)

    def test_creator_devmints_fallback_capped_at_warn(self):
        v = evaluate(pool(), info(), now=NOW,
                     creator={"prior_launches": None,
                              "source": "pumpdata-launch",
                              "note": "not a pump.fun launch"},
                     jupiter={"dev_mints": 610})
        self.assertEqual(status(v, "creator_history"), WARN)

    def test_creator_pumpdata_path_still_fails(self):
        v = evaluate(pool(), info(), now=NOW,
                     creator={"payer_wallet": "Payer1111111111111111111111111111111111",
                              "prior_launches": 37,
                              "source": "pumpdata-launch"})
        self.assertEqual(status(v, "creator_history"), FAIL)


class TestGates(unittest.TestCase):
    def test_dev_sold_small_initial_caps_at_warn(self):
        v = evaluate(pool(), info(), now=NOW, launch=launch(
            dev_initial_share_pct=6.7, dev_current_pct=0.0))
        self.assertEqual(status(v, "dev_already_sold"), WARN)

    def test_dev_sold_material_initial_fails(self):
        v = evaluate(pool(), info(), now=NOW, launch=launch(
            dev_initial_share_pct=79.3, dev_current_pct=0.0))
        self.assertEqual(status(v, "dev_already_sold"), FAIL)

    def test_dev_sold_borderline_11pct_fails(self):
        v = evaluate(pool(), info(), now=NOW, launch=launch(
            dev_initial_share_pct=11.1, dev_current_pct=0.0))
        self.assertEqual(status(v, "dev_already_sold"), FAIL)

    def test_holder_count_young_pool_warns(self):
        young = pool(pool_created_at=(NOW - timedelta(hours=2)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"))
        v = evaluate(young, info(holders={"count": 10,
                                          "distribution_percentage": {}}),
                     now=NOW)
        self.assertEqual(status(v, "holder_count"), WARN)

    def test_holder_count_old_pool_fails(self):
        v = evaluate(pool(), info(holders={"count": 10,
                                           "distribution_percentage": {}}),
                     now=NOW)
        self.assertEqual(status(v, "holder_count"), FAIL)


class TestBundleContext(unittest.TestCase):
    def test_concentrated_high_hold_fails(self):
        v = evaluate(pool(), info(), now=NOW, launch=launch(
            bundle_buyers_first_10s=2, launching_hold_now_pct=65.0,
            dev_initial_share_pct=79.3, dev_current_pct=0.0))
        self.assertEqual(status(v, "bundle_still_held"), FAIL)

    def test_dispersed_high_hold_warns(self):
        v = evaluate(pool(), info(), now=NOW, launch=launch(
            bundle_buyers_first_10s=20, launching_hold_now_pct=30.0))
        self.assertEqual(status(v, "bundle_still_held"), WARN)
        reason = {r.rule: r.reason for r in v.results}["bundle_still_held"]
        self.assertIn("floor", reason)

    def test_dev_exited_makes_high_hold_fail(self):
        v = evaluate(pool(), info(), now=NOW, launch=launch(
            bundle_buyers_first_10s=20, launching_hold_now_pct=30.0,
            dev_initial_share_pct=50.0, dev_current_pct=0.0))
        self.assertEqual(status(v, "bundle_still_held"), FAIL)

    def test_mid_hold_warns_and_low_passes(self):
        mid = evaluate(pool(), info(), now=NOW, launch=launch(
            launching_hold_now_pct=13.0))
        self.assertEqual(status(mid, "bundle_still_held"), WARN)
        low = evaluate(pool(), info(), now=NOW, launch=launch(
            launching_hold_now_pct=6.0))
        self.assertEqual(status(low, "bundle_still_held"), PASS)


class TestHolderCohorts(unittest.TestCase):
    def _rc(self):
        rc = RugCheckData(
            mint="Mint111",
            top_holders=[
                {"address": "A1", "owner": "PoolOwner", "pct": 40.0,
                 "insider": False},
                {"address": "A2", "owner": "LockOwner", "pct": 10.0,
                 "insider": False},
                {"address": "A3", "owner": "CexOwner", "pct": 5.0,
                 "insider": False},
                {"address": "A4", "owner": "WhaleOwner", "pct": 8.0,
                 "insider": True},
            ],
            known_accounts={
                "PoolOwner": {"name": "Raydium AMM", "type": "AMM"},
                "LockOwner": {"name": "", "type": "LOCKER"},
                "CexOwner": {"name": "Some Exchange", "type": "EXCHANGE"},
            },
            market_pubkeys=[],
        )
        rc.total_holders = 999
        return rc

    def test_cohort_split_and_ex_infra(self):
        d = from_rugcheck(self._rc()).to_dict()
        self.assertEqual(d["top10_cohorts"]["pool_lp"], 40.0)
        self.assertEqual(d["top10_cohorts"]["locker"], 10.0)
        self.assertEqual(d["top10_cohorts"]["exchange"], 5.0)
        self.assertEqual(d["top10_cohorts"]["unlabeled"], 8.0)
        self.assertAlmostEqual(d["top10_ex_infra_pct"], 8.0)

    def test_rpc_path_cohorts_unknown(self):
        data = from_rpc("Mint111",
                        [{"address": "A", "uiAmount": 10.0}],
                        {"A": "Owner"}, supply_ui=100.0)
        d = data.to_dict()
        self.assertIsNone(d["top10_cohorts"])
        self.assertIsNone(d["top10_ex_infra_pct"])
        self.assertIsNone(d["holders"][0]["cohort"])


if __name__ == "__main__":
    unittest.main()
