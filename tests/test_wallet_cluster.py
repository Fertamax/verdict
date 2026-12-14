"""Offline tests for tailscout.wallet_cluster_client + rules 30-31."""

import time
import unittest
from datetime import datetime, timedelta, timezone

from tailscout.holders_client import HoldersData
from tailscout.rules import evaluate
from tailscout.wallet_cluster_client import (
    WalletClusterClient, age_from_signatures, aggregate_cluster,
    funder_from_tx, sample_holders,
)

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
NOW_TS = NOW.timestamp()
DAY = 86400
BINANCE = "5tzFkiKscXHK5ZXCGbXZxdw7gTjjD1mBwuoFbhUvuAi9"


def sig(ts):
    return {"signature": f"sig{int(ts)}", "blockTime": ts}


class TestAgeFromSignatures(unittest.TestCase):
    def test_genesis_fresh(self):
        out = age_from_signatures([sig(NOW_TS - 3600)], True, NOW_TS)
        self.assertTrue(out["resolved"])
        self.assertTrue(out["fresh_7d"])
        self.assertTrue(out["fresh_24h"])

    def test_genesis_old(self):
        out = age_from_signatures([sig(NOW_TS - 30 * DAY)], True, NOW_TS)
        self.assertTrue(out["resolved"])
        self.assertFalse(out["fresh_7d"])

    def test_no_genesis_oldest_beyond_week_resolves_not_fresh(self):
        out = age_from_signatures(
            [sig(NOW_TS - 100), sig(NOW_TS - 8 * DAY)], False, NOW_TS)
        self.assertTrue(out["resolved"])
        self.assertFalse(out["fresh_7d"])
        self.assertIsNone(out["first_ts"])  # lower bound only

    def test_no_genesis_recent_unresolved(self):
        out = age_from_signatures([sig(NOW_TS - 100)], False, NOW_TS)
        self.assertFalse(out["resolved"])
        self.assertIsNone(out["fresh_7d"])

    def test_empty_unresolved(self):
        out = age_from_signatures([], False, NOW_TS)
        self.assertFalse(out["resolved"])


def make_tx(keys, pre, post, err=None):
    return {
        "meta": {"err": err, "preBalances": pre, "postBalances": post},
        "transaction": {"message": {
            "accountKeys": [{"pubkey": k} for k in keys]}},
    }


class TestFunderFromTx(unittest.TestCase):
    def test_largest_loser_is_funder(self):
        tx = make_tx(["WalletA", "FunderB", "OtherC"],
                     [0, 10_000_000, 5_000_000],
                     [9_000_000, 1_000_000, 5_000_000])
        self.assertEqual(funder_from_tx(tx, "WalletA"), "FunderB")

    def test_no_gain_no_funder(self):
        tx = make_tx(["WalletA", "FunderB"], [100, 100], [100, 100])
        self.assertIsNone(funder_from_tx(tx, "WalletA"))

    def test_failed_tx_ignored(self):
        tx = make_tx(["WalletA", "FunderB"], [0, 100], [100, 0],
                     err={"x": 1})
        self.assertIsNone(funder_from_tx(tx, "WalletA"))

    def test_missing_addr(self):
        tx = make_tx(["X", "Y"], [0, 100], [100, 0])
        self.assertIsNone(funder_from_tx(tx, "WalletA"))


class TestAggregateCluster(unittest.TestCase):
    def _entry(self, owner, pct, fresh=None, funder=None):
        age = {"resolved": fresh is not None, "fresh_7d": fresh,
               "fresh_24h": fresh, "first_ts": None}
        return {"owner": owner, "pct": pct, "age": age,
                "funder": funder}

    def test_fresh_shares_and_cluster(self):
        sample = [
            self._entry("W1", 20.0, fresh=True, funder="F1"),
            self._entry("W2", 15.0, fresh=True, funder="F1"),
            self._entry("W3", 10.0, fresh=False, funder="F1"),
            self._entry("W4", 5.0, fresh=False, funder=BINANCE),
            self._entry("W5", 5.0, fresh=None, funder=None),
        ]
        agg = aggregate_cluster(sample)
        self.assertEqual(agg["sampled_holders"], 5)
        self.assertAlmostEqual(agg["sampled_share_pct"], 55.0)
        self.assertEqual(agg["age_resolved"], 4)
        self.assertAlmostEqual(agg["fresh_7d_share_pct"], 35.0)
        self.assertEqual(agg["funder_resolved"], 4)
        self.assertAlmostEqual(agg["largest_funder_share_pct"], 45.0)
        self.assertEqual(agg["largest_funder_wallets"], 3)
        self.assertAlmostEqual(agg["exchange_funded_share_pct"], 5.0)

    def test_self_funded_not_a_cluster(self):
        sample = [self._entry("W1", 30.0, fresh=False, funder="W1")]
        agg = aggregate_cluster(sample)
        self.assertEqual(agg["largest_funder_share_pct"], 0.0)
        self.assertEqual(agg["largest_funder_wallets"], 0)

    def test_empty_sample(self):
        agg = aggregate_cluster([])
        self.assertIsNone(agg["fresh_7d_share_pct"])
        self.assertIsNone(agg["largest_funder_share_pct"])


class TestSampleHolders(unittest.TestCase):
    def test_excludes_infra_and_dedupes(self):
        holders = HoldersData(mint="M", holders=[
            {"owner": "PoolOwner", "pct": 40.0, "cohort": "pool_lp"},
            {"owner": "ExchOwner", "pct": 30.0, "cohort": "exchange"},
            {"owner": "W1", "pct": 10.0, "cohort": "unlabeled"},
            {"owner": "W1", "pct": 9.0, "cohort": "unlabeled"},
            {"owner": "W2", "pct": 5.0, "cohort": None},
            {"owner": None, "pct": 5.0, "cohort": "unlabeled"},
        ])
        out = sample_holders(holders)
        self.assertEqual([o["owner"] for o in out], ["W1", "W2"])


class TestClusterClientMocked(unittest.TestCase):
    def test_bounded_reads_and_cache(self):
        client = WalletClusterClient(min_interval=0.0)
        calls = []

        state = {"addr": None}

        def fake_rpc(method, params):
            calls.append(method)
            if method == "getSignaturesForAddress":
                state["addr"] = params[0]
                # The client ages wallets against the real clock,
                # so this fixture must use real now, not NOW_TS.
                if params[0] == "W1":
                    return [sig(time.time() - 3600)]  # genesis, fresh
                return [sig(time.time() - 40 * DAY)]  # genesis, old
            if method == "getTransaction":
                return make_tx([state["addr"], "FunderB"],
                               [0, 1000], [900, 100])
            return None

        client._rpc = fake_rpc
        holders = HoldersData(mint="M", holders=[
            {"owner": "W1", "pct": 25.0, "cohort": "unlabeled"},
            {"owner": "W2", "pct": 20.0, "cohort": "unlabeled"},
        ])
        data = client.get("M", holders=holders)
        self.assertEqual(data.sampled_holders, 2)
        self.assertEqual(data.age_resolved, 2)
        self.assertAlmostEqual(data.fresh_7d_share_pct, 25.0)
        self.assertEqual(data.funder_resolved, 2)
        again = client.get("M", holders=holders)
        self.assertIs(data, again)  # cached

    def test_no_holders_honest_note(self):
        client = WalletClusterClient(min_interval=0.0)
        data = client.get("M", holders=None)
        self.assertEqual(data.sampled_holders, 0)
        self.assertIn("no non-infrastructure", data.note)


def base_pool(age_days=30):
    created = (NOW - timedelta(days=age_days)).isoformat()
    return {"address": "Pool111", "reserve_in_usd": 50000.0,
            "pool_created_at": created,
            "transactions": {"h24": {"buys": 100, "sells": 50}},
            "volume_usd": {"h24": 100000.0}}


def base_info():
    return {"address": "Mint111", "symbol": "TEST",
            "mint_authority": None, "freeze_authority": None,
            "holders": {"distribution_percentage": {"top_10": 10.0},
                        "count": 5000},
            "developer_holding_percentage": 1.0}


def cluster_dict(**over):
    d = {"sampled_holders": 8, "sampled_share_pct": 60.0,
         "age_resolved": 8, "fresh_7d_share_pct": 10.0,
         "fresh_24h_share_pct": 5.0, "funder_resolved": 8,
         "largest_funder_share_pct": 5.0, "largest_funder_wallets": 1,
         "exchange_funded_share_pct": 0.0,
         "source": "solana-rpc-wallet-cluster via solana-rpc-public"}
    d.update(over)
    return d


def rule_status(verdict, name):
    for r in verdict.results:
        if r.rule == name:
            return r
    raise AssertionError(f"rule {name} missing")


class TestClusterRules(unittest.TestCase):
    def test_pass_both(self):
        v = evaluate(base_pool(), base_info(), now=NOW,
                     cluster=cluster_dict())
        self.assertEqual(rule_status(v, "fresh_wallet_share").status,
                         "pass")
        self.assertEqual(rule_status(v, "same_funder_cluster").status,
                         "pass")
        self.assertEqual(len(v.results), 31)

    def test_fresh_fail_on_old_pool(self):
        v = evaluate(base_pool(age_days=30), base_info(), now=NOW,
                     cluster=cluster_dict(fresh_7d_share_pct=60.0))
        self.assertEqual(rule_status(v, "fresh_wallet_share").status,
                         "fail")

    def test_fresh_caps_at_warn_on_young_pool(self):
        v = evaluate(base_pool(age_days=1), base_info(), now=NOW,
                     cluster=cluster_dict(fresh_7d_share_pct=60.0))
        self.assertEqual(rule_status(v, "fresh_wallet_share").status,
                         "warn")

    def test_fresh_warn_band(self):
        v = evaluate(base_pool(), base_info(), now=NOW,
                     cluster=cluster_dict(fresh_7d_share_pct=40.0))
        self.assertEqual(rule_status(v, "fresh_wallet_share").status,
                         "warn")

    def test_cluster_fail(self):
        v = evaluate(base_pool(), base_info(), now=NOW,
                     cluster=cluster_dict(
                         largest_funder_share_pct=45.0,
                         largest_funder_wallets=4))
        self.assertEqual(rule_status(v, "same_funder_cluster").status,
                         "fail")

    def test_cluster_warn(self):
        v = evaluate(base_pool(), base_info(), now=NOW,
                     cluster=cluster_dict(
                         largest_funder_share_pct=25.0,
                         largest_funder_wallets=2))
        self.assertEqual(rule_status(v, "same_funder_cluster").status,
                         "warn")

    def test_thin_sample_unknown(self):
        v = evaluate(base_pool(), base_info(), now=NOW,
                     cluster=cluster_dict(age_resolved=3,
                                          funder_resolved=2))
        r = rule_status(v, "fresh_wallet_share")
        self.assertEqual(r.status, "unknown")
        self.assertIn("insufficient data", r.reason)
        self.assertIn("What would resolve this", r.reason)
        self.assertEqual(rule_status(v, "same_funder_cluster").status,
                         "unknown")

    def test_no_cluster_unknown(self):
        v = evaluate(base_pool(), base_info(), now=NOW)
        self.assertEqual(rule_status(v, "fresh_wallet_share").status,
                         "unknown")
        self.assertIn("source unavailable",
                      rule_status(v, "same_funder_cluster").reason)

    def test_new_rules_are_soft_not_critical(self):
        v = evaluate(base_pool(), base_info(), now=NOW,
                     cluster=cluster_dict(
                         fresh_7d_share_pct=60.0,
                         largest_funder_share_pct=45.0,
                         largest_funder_wallets=4))
        self.assertNotIn("fresh_wallet_share", v.critical_fails)
        self.assertNotIn("same_funder_cluster", v.critical_fails)


if __name__ == "__main__":
    unittest.main()
