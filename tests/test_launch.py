"""Offline tests for launch bundle + dev exit (round 3, 2026-12-04).

Covers pumpdata launch-payload bundle parsing, RPC token-account
balance parsing, dev_already_sold and bundle_still_held rule bands
(pass/warn/fail/unknown), settling and non-pump.fun gates, memo
rendering. No network.
"""

import unittest
from datetime import datetime, timedelta, timezone

from tailscout.launch_client import (
    LaunchData, aggregate_launch_window, parse_launch_payload,
    parse_multiple_accounts, parse_token_accounts,
    parse_tx_token_deltas)
from tailscout.memo import render_memo
from tailscout.rules import FAIL, PASS, UNKNOWN, WARN, evaluate

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
MINT = "9D45aLoVt6eVoRq7119kKp28Msg7AQh8E7T7VRZJpump"
PAYER = "FcSCwPNo9jEi6T2hpJyS6Qyf7gnbCQBMRp9j4EQq4G58"
OTHER = "69aiAKU3uJMxMLRkUEGFNt6nQ43PiVimE4ZbErJ7VSM1"


def pool(**over):
    base = {
        "address": "PoolAddr1111111111111111111111111111111111",
        "name": "TEST / SOL",
        "reserve_in_usd": "50000",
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
        "mint_authority": None,
        "freeze_authority": None,
        "holders": {"distribution_percentage": {"top_10": "10"}},
        "developer_holding_percentage": "1",
    }
    base.update(over)
    return base


def launch(**over):
    base = LaunchData(
        mint=MINT, payer_wallet=PAYER, is_pumpfun_launch=True,
        settling=False, bundle_buyers_first_10s=1,
        bundle_supply_share_pct=79.31, bundle_top_buyer=PAYER,
        bundle_top_buyer_share_pct=79.31,
        launching_hold_now_pct=0.0,
        dev_initial_share_pct=79.31, dev_current_pct=0.0,
        source="pumpdata-launch+solana-rpc-balance")
    for k, v in over.items():
        setattr(base, k, v)
    return base


def status(verdict, rule):
    for r in verdict.results:
        if r.rule == rule:
            return r.status, r.reason
    raise AssertionError(f"rule {rule} missing")


class TestParseLaunchPayload(unittest.TestCase):
    def payload(self, **over):
        base = {
            "mint": MINT,
            "deployer": {"address": PAYER, "launches": 3},
            "bundle_at_creation": {
                "buyers_first_10s": 1, "supply_share": 0.7931,
                "top_buyer": PAYER, "top_buyer_share": 0.7931},
            "curve_bought_at_launch": {
                "yes": True, "buyers": 1, "supply_share": 0.7931,
                "launching_wallets_hold_now": 0,
                "launching_wallets_hold_as_of": "2026-12-04T09:59:58Z"},
            "early_buyers_hold": {"window_s": 10, "wallets": 0,
                                  "share_at_graduation": 0},
            "sold_together": {"wallets": 3, "supply_share": 0.0202,
                              "at": "2026-12-03T20:13:43Z"},
            "settling": False,
        }
        base.update(over)
        return base

    def test_settled_pumpfun(self):
        d = parse_launch_payload(MINT, self.payload())
        self.assertTrue(d.is_pumpfun_launch)
        self.assertEqual(d.payer_wallet, PAYER)
        self.assertAlmostEqual(d.bundle_supply_share_pct, 79.31)
        self.assertAlmostEqual(d.launching_hold_now_pct, 0.0)
        # payer == top buyer -> initial buy identifiable
        self.assertAlmostEqual(d.dev_initial_share_pct, 79.31)
        self.assertEqual(d.sold_together["wallets"], 3)
        self.assertAlmostEqual(d.sold_together["supply_share_pct"], 2.02)

    def test_payer_in_wallets_list(self):
        p = self.payload()
        p["bundle_at_creation"] = {
            "buyers_first_10s": 2, "supply_share": 0.018884,
            "top_buyer": OTHER, "top_buyer_share": 0.018884,
            "wallets": [{"address": OTHER, "share": 0.018884},
                        {"address": PAYER, "share": 0.0}]}
        d = parse_launch_payload(MINT, p)
        self.assertAlmostEqual(d.dev_initial_share_pct, 0.0)
        self.assertEqual(len(d.bundle_wallets), 2)

    def test_payer_not_identifiable(self):
        p = self.payload()
        p["bundle_at_creation"]["top_buyer"] = OTHER
        d = parse_launch_payload(MINT, p)
        self.assertIsNone(d.dev_initial_share_pct)

    def test_non_pumpfun(self):
        d = parse_launch_payload(
            MINT, {"mint": MINT, "coverage": "token_only"})
        self.assertFalse(d.is_pumpfun_launch)
        self.assertIsNone(d.bundle_supply_share_pct)
        self.assertIsNone(d.dev_initial_share_pct)

    def test_settling_flag(self):
        d = parse_launch_payload(MINT, self.payload(settling=True))
        self.assertTrue(d.settling)
        self.assertIn("settling", d.note)

    def test_sold_together_not_measured(self):
        d = parse_launch_payload(
            MINT, self.payload(sold_together="not_measured"))
        self.assertIsNone(d.sold_together)


class TestParseTokenAccounts(unittest.TestCase):
    def acct(self, ui):
        return {"account": {"data": {"parsed": {"info": {
            "tokenAmount": {"uiAmount": ui}}}}}}

    def test_sum(self):
        self.assertEqual(
            parse_token_accounts({"value": [self.acct(1.5),
                                            self.acct(2.5)]}), 4.0)

    def test_empty(self):
        self.assertEqual(parse_token_accounts({"value": []}), 0.0)

    def test_none(self):
        self.assertIsNone(parse_token_accounts(None))
        self.assertIsNone(parse_token_accounts({}))


class TestDevAlreadySold(unittest.TestCase):
    def run_rule(self, **over):
        v = evaluate(pool(), info(), now=NOW, launch=launch(**over))
        return status(v, "dev_already_sold")

    def test_full_exit_fails(self):
        s, reason = self.run_rule(dev_current_pct=0.0)
        self.assertEqual(s, FAIL)
        self.assertIn("sold or moved", reason)

    def test_majority_exit_warns(self):
        s, _ = self.run_rule(dev_initial_share_pct=10.0,
                             dev_current_pct=4.0)  # 60% gone
        self.assertEqual(s, WARN)

    def test_holding_passes(self):
        s, _ = self.run_rule(dev_initial_share_pct=10.0,
                             dev_current_pct=9.0)  # 10% gone
        self.assertEqual(s, PASS)

    def test_holds_more_than_initial_passes(self):
        s, _ = self.run_rule(dev_initial_share_pct=5.0,
                             dev_current_pct=8.0)
        self.assertEqual(s, PASS)

    def test_no_launch_buy_passes(self):
        s, _ = self.run_rule(dev_initial_share_pct=0.0,
                             dev_current_pct=0.0)
        self.assertEqual(s, PASS)

    def test_initial_unknown(self):
        s, _ = self.run_rule(dev_initial_share_pct=None)
        self.assertEqual(s, UNKNOWN)

    def test_current_unknown(self):
        s, _ = self.run_rule(dev_current_pct=None)
        self.assertEqual(s, UNKNOWN)

    def test_no_launch_data(self):
        v = evaluate(pool(), info(), now=NOW, launch=None)
        s, _ = status(v, "dev_already_sold")
        self.assertEqual(s, UNKNOWN)

    def test_non_pumpfun_unknown(self):
        s, _ = self.run_rule(is_pumpfun_launch=False)
        self.assertEqual(s, UNKNOWN)

    def test_settling_unknown(self):
        s, _ = self.run_rule(settling=True)
        self.assertEqual(s, UNKNOWN)

    def test_dict_input(self):
        v = evaluate(pool(), info(), now=NOW, launch={
            "is_pumpfun_launch": True, "settling": False,
            "dev_initial_share_pct": 20.0, "dev_current_pct": 0.5,
            "launching_hold_now_pct": 1.0,
            "bundle_supply_share_pct": 30.0,
            "bundle_buyers_first_10s": 6, "source": "test"})
        s, _ = status(v, "dev_already_sold")
        self.assertEqual(s, FAIL)


class TestBundleStillHeld(unittest.TestCase):
    def run_rule(self, **over):
        v = evaluate(pool(), info(), now=NOW, launch=launch(**over))
        return status(v, "bundle_still_held")

    def test_high_hold_fails(self):
        s, reason = self.run_rule(launching_hold_now_pct=30.0)
        self.assertEqual(s, FAIL)
        self.assertIn("still hold", reason)

    def test_mid_hold_warns(self):
        s, _ = self.run_rule(launching_hold_now_pct=15.0)
        self.assertEqual(s, WARN)

    def test_low_hold_passes(self):
        s, _ = self.run_rule(launching_hold_now_pct=6.08)
        self.assertEqual(s, PASS)

    def test_hold_unknown(self):
        s, _ = self.run_rule(launching_hold_now_pct=None)
        self.assertEqual(s, UNKNOWN)

    def test_non_pumpfun_unknown(self):
        s, _ = self.run_rule(is_pumpfun_launch=False)
        self.assertEqual(s, UNKNOWN)

    def test_settling_unknown(self):
        s, _ = self.run_rule(settling=True)
        self.assertEqual(s, UNKNOWN)

    def test_rule_count_is_29(self):
        v = evaluate(pool(), info(), now=NOW, launch=launch())
        self.assertEqual(len(v.results), 29)


class TestMemoLaunch(unittest.TestCase):
    def test_memo_rows(self):
        entry = {
            "token": MINT, "symbol": "TEST", "verdict": "fail",
            "pool_name": "TEST / SOL", "pool_address": "Pool111",
            "reserve_in_usd": "50000", "price_usd": "0.001",
            "fdv_usd": "100000", "volume_usd": {"h24": "5000"},
            "pool_created_at": "2026-12-03T00:00:00Z",
            "curve_stage": "graduated", "gt_score": 50,
            "sources": {"pools": "geckoterminal",
                        "dev_sold": "pumpdata-launch+solana-rpc-balance",
                        "launch_bundle": "pumpdata-launch"},
            "launch": launch().to_dict(),
            "rules": [{"rule": "dev_already_sold", "status": "fail",
                       "reason": "dev bought 79.3% at launch"}],
        }
        md = render_memo(entry, now=NOW)
        self.assertIn("Dev launch buy vs now", md)
        self.assertIn("bought 79.3% at launch, holds 0.00% now", md)
        self.assertIn("Launch bundle still held", md)
        self.assertIn("0.0% still held", md)
        self.assertIn("pumpdata.fun (launch record) + Solana RPC", md)


CURVE = "CurveVault1111111111111111111111111111111111"
BUYER = "BuyerWallet111111111111111111111111111111111"


def creation_tx(**over):
    """Creation tx: payer mints 1B; 800M to curve, 200M retained."""
    base = {
        "slot": 100, "blockTime": 1_700_000_000,
        "meta": {"err": None, "preTokenBalances": [],
                 "postTokenBalances": [
                     {"accountIndex": 1, "mint": MINT, "owner": CURVE,
                      "uiTokenAmount": {"uiAmount": 800_000_000.0}},
                     {"accountIndex": 2, "mint": MINT, "owner": PAYER,
                      "uiTokenAmount": {"uiAmount": 200_000_000.0}}]},
        "transaction": {"message": {"accountKeys": [
            {"pubkey": PAYER, "signer": True},
            {"pubkey": "CurveAcct1111111111111111111111111111111111",
             "signer": False},
            {"pubkey": "PayerAcct1111111111111111111111111111111111",
             "signer": False}]}},
    }
    base.update(over)
    return base


def buy_tx(owner=BUYER, amount=50_000_000.0):
    return {
        "slot": 101, "blockTime": 1_700_000_005,
        "meta": {"err": None,
                 "preTokenBalances": [
                     {"accountIndex": 1, "mint": MINT, "owner": CURVE,
                      "uiTokenAmount": {"uiAmount": 800_000_000.0}}],
                 "postTokenBalances": [
                     {"accountIndex": 1, "mint": MINT, "owner": CURVE,
                      "uiTokenAmount": {"uiAmount": 800_000_000.0 - amount}},
                     {"accountIndex": 2, "mint": MINT, "owner": owner,
                      "uiTokenAmount": {"uiAmount": amount}}]},
        "transaction": {"message": {"accountKeys": [
            {"pubkey": owner, "signer": True},
            {"pubkey": "CurveAcct1111111111111111111111111111111111",
             "signer": False},
            {"pubkey": "BuyerAcct1111111111111111111111111111111111",
             "signer": False}]}},
    }


class TestRpcWindowParsers(unittest.TestCase):
    def test_parse_creation_deltas(self):
        parsed = parse_tx_token_deltas(creation_tx(), MINT)
        self.assertEqual(parsed["payer"], PAYER)
        self.assertEqual(parsed["deltas"][CURVE], 800_000_000.0)
        self.assertEqual(parsed["deltas"][PAYER], 200_000_000.0)
        self.assertEqual(parsed["token_accounts"][PAYER],
                         ["PayerAcct1111111111111111111111111111111111"])

    def test_failed_tx_rejected(self):
        tx = creation_tx()
        tx["meta"]["err"] = {"InstructionError": [0, "Custom"]}
        self.assertIsNone(parse_tx_token_deltas(tx, MINT))

    def test_aggregate_excludes_curve_and_counts_dev(self):
        creation = parse_tx_token_deltas(creation_tx(), MINT)
        window = [parse_tx_token_deltas(buy_tx(), MINT)]
        agg = aggregate_launch_window(creation, window, 1_000_000_000.0)
        self.assertEqual(agg["curve_account_excluded"], CURVE)
        self.assertEqual(agg["bundle_buyers_first_10s"], 2)
        self.assertAlmostEqual(agg["dev_initial_share_pct"], 20.0)
        self.assertAlmostEqual(agg["bundle_supply_share_pct"], 25.0)
        self.assertEqual(agg["bundle_top_buyer"], PAYER)
        self.assertIn("BuyerAcct1111111111111111111111111111111111",
                      agg["buyer_token_accounts"][BUYER])

    def test_aggregate_without_supply_keeps_shares_none(self):
        creation = parse_tx_token_deltas(creation_tx(), MINT)
        agg = aggregate_launch_window(creation, [], None)
        self.assertNotIn("dev_initial_share_pct", agg)
        # Without supply the curve vault cannot be identified by
        # share, so nothing is excluded (conservative).
        self.assertIsNone(agg["curve_account_excluded"])
        self.assertEqual(agg["bundle_buyers_first_10s"], 2)

    def test_parse_multiple_accounts_positional(self):
        result = {"value": [
            {"data": {"parsed": {"info": {"tokenAmount":
                                          {"uiAmount": 12.5}}}}},
            None,
            {"data": {"parsed": {"info": {"tokenAmount":
                                          {"uiAmountString": "3"}}}}}]}
        out = parse_multiple_accounts(result, ["A", "B", "C"])
        self.assertEqual(out, {"A": 12.5, "C": 3.0})

    def test_parse_multiple_accounts_all_closed_is_empty(self):
        # Closed token accounts come back as null values; the
        # client treats an answered RPC with no balances as a
        # real 0 held, not as unavailable.
        out = parse_multiple_accounts({"value": [None, None]},
                                      ["A", "B"])
        self.assertEqual(out, {})


class TestRpcWindowRules(unittest.TestCase):
    def rpc_launch(self, **over):
        base = LaunchData(
            mint=MINT, payer_wallet=PAYER, is_pumpfun_launch=False,
            launchpad="letsbonk.fun", launch_record_kind="rpc-window",
            bundle_buyers_first_10s=2, bundle_supply_share_pct=25.0,
            launching_hold_now_pct=25.0, dev_initial_share_pct=20.0,
            dev_current_pct=0.0, source="solana-rpc-launch-window")
        for k, v in over.items():
            setattr(base, k, v)
        return base

    def test_rpc_window_record_passes_gate_and_fails_dev_exit(self):
        v = evaluate(pool(), info(), now=NOW, launch=self.rpc_launch())
        st, reason = status(v, "dev_already_sold")
        self.assertEqual(st, FAIL)
        self.assertIn("received 20.0% in the launch window", reason)
        self.assertIn("solana-rpc-launch-window", reason)

    def test_rpc_window_bundle_concentrated_fails(self):
        v = evaluate(pool(), info(), now=NOW, launch=self.rpc_launch())
        st, _reason = status(v, "bundle_still_held")
        self.assertEqual(st, FAIL)

    def test_uncovered_launchpad_wording_names_it(self):
        data = LaunchData(mint=MINT, launchpad="met-dbc",
                          source="solana-rpc-launch-window",
                          note="RPC launch-window reconstruction "
                               "unavailable: signature history "
                               "exceeds the 3000-signature cap")
        v = evaluate(pool(), info(), now=NOW, launch=data)
        st, reason = status(v, "dev_already_sold")
        self.assertEqual(st, UNKNOWN)
        self.assertTrue(reason.startswith("not applicable"))
        self.assertIn("launchpad met-dbc is not covered", reason)

    def test_no_launchpad_keeps_generic_wording(self):
        data = LaunchData(mint=MINT, source="pumpdata-launch",
                          note="not a pump.fun launch")
        v = evaluate(pool(), info(), now=NOW, launch=data)
        st, reason = status(v, "bundle_still_held")
        self.assertEqual(st, UNKNOWN)
        self.assertIn("no pump.fun launch record", reason)


if __name__ == "__main__":
    unittest.main()
