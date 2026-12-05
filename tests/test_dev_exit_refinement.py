"""Offline tests for the dev-exit refinement + top-10 presentation
(2026-12-05, dev-exit-refinement-2026-12-05.md, fud-review #3/#9).

Covers: dev_already_sold demotion to WARN when the token
demonstrably distributed after a full dev exit (holders >= 1,000,
liquidity >= $50,000, pool age >= 24h, top-10 ex-pool <= 30%, no
critical single holder, bundle not FAIL), the WARN verdict
ceiling while demoted, rugs staying FAIL (CAR / AnthropicAI /
HEHE shapes), top-10 reason wording (ex-infrastructure first
when labels exist, unlabeled wording when they do not), the
RugCheck cohort fields, and the memo FAIL headline naming the
authority class. No network.
"""

import unittest
from datetime import datetime, timedelta, timezone

from tailscout.memo import render_memo
from tailscout.rugcheck_client import parse_report
from tailscout.rules import (FAIL, PASS, WARN, RuleResult, Verdict,
                             evaluate)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def pool(**over):
    base = {
        "address": "PoolAddr1111111111111111111111111111111111",
        "name": "TEST / SOL",
        "reserve_in_usd": "118946",
        "fdv_usd": "3000000",
        "volume_usd": {"h24": "500000"},
        "pool_created_at": (NOW - timedelta(hours=37)).strftime(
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
        "developer_holding_percentage": "0.0",
        "holders": {"count": 9039,
                    "distribution_percentage": {"top_10": "24.2"}},
        "websites": ["https://example.com"],
    }
    base.update(over)
    return base


def launch(**over):
    base = {"is_pumpfun_launch": True, "settling": False,
            "bundle_buyers_first_10s": 20,
            "bundle_supply_share_pct": 79.3,
            "launching_hold_now_pct": 2.0,
            "dev_initial_share_pct": 79.3, "dev_current_pct": 0.0,
            "source": "test"}
    base.update(over)
    return base


def rc(**over):
    base = {"top10_ex_pool_pct": 24.2, "top10_raw_pct": 30.0,
            "top1_ex_pool_pct": 5.0}
    base.update(over)
    return base


def status(v, rule):
    return {r.rule: r.status for r in v.results}[rule]


def reason(v, rule):
    return {r.rule: r.reason for r in v.results}[rule]


class TestDevExitDemotion(unittest.TestCase):
    def test_qi_class_demotes_to_warn(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc(),
                     launch=launch())
        self.assertEqual(status(v, "dev_already_sold"), WARN)
        self.assertTrue(v.dev_exit_demoted)
        self.assertIn("demoted from fail", reason(v, "dev_already_sold"))
        self.assertIn("token distributed since",
                      reason(v, "dev_already_sold"))
        self.assertEqual(v.overall, WARN)
        self.assertEqual(v.critical_fails, [])
        self.assertTrue(v.to_dict()["dev_exit_demoted"])

    def test_car_rug_stays_fail(self):
        v = evaluate(
            pool(reserve_in_usd="136494",
                 pool_created_at=(NOW - timedelta(hours=15927)).strftime(
                     "%Y-%m-%dT%H:%M:%SZ")),
            info(holders={"count": 16555,
                          "distribution_percentage": {"top_10": "42.4"}}),
            now=NOW,
            rugcheck=rc(top10_ex_pool_pct=42.4, top1_ex_pool_pct=21.6),
            launch=launch(bundle_buyers_first_10s=1,
                          launching_hold_now_pct=79.3,
                          dev_current_pct=0.2))
        self.assertEqual(status(v, "dev_already_sold"), FAIL)
        self.assertEqual(status(v, "bundle_still_held"), FAIL)
        self.assertFalse(v.dev_exit_demoted)
        self.assertEqual(v.overall, FAIL)

    def test_anthropicai_rug_stays_fail(self):
        v = evaluate(
            pool(reserve_in_usd="1421",
                 pool_created_at=(NOW - timedelta(hours=529)).strftime(
                     "%Y-%m-%dT%H:%M:%SZ")),
            info(holders={"count": 52,
                          "distribution_percentage": {"top_10": "6.8"}}),
            now=NOW,
            rugcheck=rc(top10_ex_pool_pct=6.8, top1_ex_pool_pct=1.8),
            launch=launch(bundle_buyers_first_10s=1,
                          launching_hold_now_pct=79.3))
        self.assertEqual(status(v, "dev_already_sold"), FAIL)
        self.assertFalse(v.dev_exit_demoted)
        self.assertEqual(v.overall, FAIL)

    def test_hehe_rug_stays_fail(self):
        v = evaluate(
            pool(reserve_in_usd="1043",
                 pool_created_at=(NOW - timedelta(hours=48.5)).strftime(
                     "%Y-%m-%dT%H:%M:%SZ")),
            info(holders={"count": 28,
                          "distribution_percentage": {"top_10": "0.1"}}),
            now=NOW,
            rugcheck=rc(top10_ex_pool_pct=0.1, top1_ex_pool_pct=0.0),
            launch=launch(bundle_buyers_first_10s=32,
                          launching_hold_now_pct=11.1,
                          dev_initial_share_pct=11.1))
        self.assertEqual(status(v, "dev_already_sold"), FAIL)
        self.assertFalse(v.dev_exit_demoted)

    def test_reconcentrated_stays_fail(self):
        # ACT shape: broad holders and liquidity, but top-10 and
        # single holder both critical.
        v = evaluate(
            pool(reserve_in_usd="1007808"),
            info(holders={"count": 40093,
                          "distribution_percentage": {"top_10": "75.7"}}),
            now=NOW,
            rugcheck=rc(top10_ex_pool_pct=75.7, top1_ex_pool_pct=41.1),
            launch=launch(bundle_buyers_first_10s=4,
                          launching_hold_now_pct=13.6,
                          dev_initial_share_pct=12.6))
        self.assertEqual(status(v, "dev_already_sold"), FAIL)
        self.assertFalse(v.dev_exit_demoted)

    def test_thin_liquidity_stays_fail(self):
        # Suzy shape: everything passes except the $50k line.
        v = evaluate(
            pool(reserve_in_usd="30254",
                 pool_created_at=(NOW - timedelta(hours=25.4)).strftime(
                     "%Y-%m-%dT%H:%M:%SZ")),
            info(holders={"count": 1318,
                          "distribution_percentage": {"top_10": "18.9"}}),
            now=NOW,
            rugcheck=rc(top10_ex_pool_pct=18.9, top1_ex_pool_pct=3.5),
            launch=launch(bundle_buyers_first_10s=4,
                          launching_hold_now_pct=0.7,
                          dev_initial_share_pct=69.0,
                          dev_current_pct=0.06))
        self.assertEqual(status(v, "dev_already_sold"), FAIL)
        self.assertFalse(v.dev_exit_demoted)

    def test_no_rugcheck_no_demotion(self):
        # Without the ex-pool figure the distribution condition
        # cannot be verified, so the fail stands.
        v = evaluate(pool(), info(), now=NOW, launch=launch())
        self.assertEqual(status(v, "dev_already_sold"), FAIL)
        self.assertFalse(v.dev_exit_demoted)

    def test_young_pool_no_demotion(self):
        young = pool(pool_created_at=(NOW - timedelta(hours=10)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"))
        v = evaluate(young, info(), now=NOW, rugcheck=rc(),
                     launch=launch())
        self.assertEqual(status(v, "dev_already_sold"), FAIL)
        self.assertFalse(v.dev_exit_demoted)


class TestVerdictCeiling(unittest.TestCase):
    def test_demoted_caps_overall_at_warn(self):
        v = Verdict(token="T")
        v.results.append(RuleResult("pool_age", PASS, "r"))
        v.results.append(RuleResult("dev_already_sold", WARN, "r"))
        self.assertEqual(v.overall, PASS)
        v.dev_exit_demoted = True
        self.assertEqual(v.overall, WARN)

    def test_ceiling_never_lowers_a_fail(self):
        v = Verdict(token="T")
        v.results.append(RuleResult("mint_authority", FAIL, "r"))
        v.dev_exit_demoted = True
        self.assertEqual(v.overall, FAIL)


class TestTop10Presentation(unittest.TestCase):
    def test_labeled_leads_with_ex_infra(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc(
            top10_ex_pool_pct=20.0,
            top10_cohorts={"pool_lp": 40.0, "unlabeled": 20.0},
            top10_ex_infra_pct=20.0, top10_labeled_pct=40.0))
        text = reason(v, "top10_holders")
        self.assertIn("outside labeled infrastructure 20.0%", text)
        self.assertIn("40.0% in labeled", text)

    def test_all_unlabeled_wording(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc(
            top10_ex_pool_pct=77.9,
            top10_cohorts={"unlabeled": 77.9},
            top10_ex_infra_pct=77.9, top10_labeled_pct=0.0))
        text = reason(v, "top10_holders")
        self.assertIn("top-10 holders 77.9% in unlabeled wallets", text)
        self.assertIn("cannot separate exchange custody", text)
        self.assertIn("soft rule", text)
        self.assertEqual(status(v, "top10_holders"), FAIL)

    def test_no_cohort_data_keeps_old_wording(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc())
        self.assertIn("top-10 ex-pool 24.2%", reason(v, "top10_holders"))


class TestRugcheckCohortFields(unittest.TestCase):
    def test_parse_report_cohorts(self):
        report = {
            "mint": "Mint111",
            "token": {"supply": 1000},
            "topHolders": [
                {"address": "A1", "owner": "PoolOwner", "pct": 40.0,
                 "insider": False},
                {"address": "A2", "owner": "CexOwner", "pct": 5.0,
                 "insider": False},
                {"address": "A3", "owner": "Whale", "pct": 8.0,
                 "insider": True},
            ],
            "knownAccounts": {
                "PoolOwner": {"name": "Raydium AMM", "type": "AMM"},
                "CexOwner": {"name": "Some Exchange", "type": "EXCHANGE"},
            },
            "markets": [],
        }
        data = parse_report(report)
        self.assertEqual(data.top10_cohorts["pool_lp"], 40.0)
        self.assertEqual(data.top10_cohorts["exchange"], 5.0)
        self.assertEqual(data.top10_cohorts["unlabeled"], 8.0)
        self.assertAlmostEqual(data.top10_ex_infra_pct, 8.0)
        self.assertAlmostEqual(data.top10_labeled_pct, 45.0)
        d = data.to_dict()
        self.assertEqual(d["top10_cohorts"]["pool_lp"], 40.0)

    def test_parse_report_no_holders_none(self):
        data = parse_report({"mint": "Mint111", "token": {"supply": 1000}})
        self.assertIsNone(data.top10_cohorts)
        self.assertIsNone(data.top10_ex_infra_pct)
        self.assertIsNone(data.top10_labeled_pct)


class TestMemoHeadlines(unittest.TestCase):
    def test_fail_headline_names_authority_class(self):
        md = render_memo(
            {"token": "X", "verdict": "fail", "rules": [],
             "critical_fails": ["mint_authority"]}, now=NOW)
        self.assertIn("active mint/freeze authority", md)
        self.assertIn("regulated issuers keep this by design", md)

    def test_fail_headline_names_other_criticals(self):
        md = render_memo(
            {"token": "X", "verdict": "fail", "rules": [],
             "critical_fails": ["single_holder"]}, now=NOW)
        self.assertIn("(trap-class: single_holder)", md)

    def test_warn_headline_notes_demotion_ceiling(self):
        md = render_memo(
            {"token": "X", "verdict": "warn", "rules": [],
             "dev_exit_demoted": True}, now=NOW)
        self.assertIn("capped at warn", md)

    def test_holders_unlabeled_note(self):
        e = {"token": "X", "verdict": "warn", "rules": [],
             "holders": {"holders": [
                 {"rank": 1, "owner": "Whale111111111", "pct": 77.9}],
                 "top5_pct": 77.9, "total_holders": 100,
                 "top10_cohorts": {"unlabeled": 77.9},
                 "top10_ex_infra_pct": 77.9},
             "sources": {"holders": "rugcheck"}}
        md = render_memo(e, now=NOW)
        self.assertIn("cannot separate exchange custody", md)


if __name__ == "__main__":
    unittest.main()
