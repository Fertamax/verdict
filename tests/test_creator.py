"""Offline tests for creator history (round 3, 2026-12-04).

Covers pumpdata launch/deployer parsing, RugCheck creator-field
parsing, RPC creation-tx payer parsing, creator_history rule bands
(pass/warn/fail/unknown), RugCheckData creator fields, memo
rendering. No network.
"""

import unittest
from datetime import datetime, timedelta, timezone

from tailscout.creator_client import (
    CreatorData, parse_creation_tx, parse_pumpdata_deployer,
    parse_pumpdata_launch, parse_rugcheck_creator, short_wallet)
from tailscout.memo import render_memo
from tailscout.rugcheck_client import parse_report
from tailscout.rules import FAIL, PASS, UNKNOWN, WARN, evaluate

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
MINT = "8sBRSSTx39w9uoLJ3kHhedWkrLX17ZoZV7d6Jm45pump"
PAYER = "5SZEgtfqNmdg46BEdDWNojdhdW1eFS3CeK5wYkthCXdh"


def pool(**over):
    base = {
        "address": "PoolAddr1111111111111111111111111111111111",
        "name": "TEST / SOL",
        "reserve_in_usd": "50000",
        "volume_usd": {"h24": "5000"},
        "pool_created_at": (NOW - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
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
        "developer_holding_percentage": "1.5",
        "holders": {"distribution_percentage": {"top_10": "9.2"}},
    }
    base.update(over)
    return base


def statuses(v):
    return {r.rule: r.status for r in v.results}


def reasons(v):
    return {r.rule: r.reason for r in v.results}


def creator_dict(**over):
    base = {"payer_wallet": PAYER, "prior_launches": 2,
            "prior_graduations": 1, "prior_rug": None,
            "source": "pumpdata-launch", "note": None}
    base.update(over)
    return base


# ----------------------------------------------------------------------
# pumpdata parsing
# ----------------------------------------------------------------------

class TestPumpdataLaunchParse(unittest.TestCase):
    def test_serial_deployer_record(self):
        # Live-shaped payload (FOMOCAT probe, 2026-12-04).
        payload = {"mint": MINT, "deployer": {
            "address": PAYER, "as_of": "launch", "launches": 50,
            "graduations": 0, "now": {"launches": 51, "graduations": 0}}}
        d = parse_pumpdata_launch(MINT, payload)
        self.assertEqual(d.payer_wallet, PAYER)
        self.assertEqual(d.prior_launches, 50)
        self.assertEqual(d.prior_graduations, 0)
        self.assertEqual(d.total_launches, 51)
        self.assertEqual(d.source, "pumpdata-launch")

    def test_first_launch(self):
        payload = {"mint": MINT, "deployer": {
            "address": PAYER, "launches": 0, "graduations": 0,
            "now": {"launches": 1}}}
        d = parse_pumpdata_launch(MINT, payload)
        self.assertEqual(d.prior_launches, 0)

    def test_non_pumpfun_token_only(self):
        payload = {"mint": MINT, "coverage": "token_only",
                   "launchpad": None}
        d = parse_pumpdata_launch(MINT, payload)
        self.assertIsNone(d.payer_wallet)
        self.assertIsNone(d.prior_launches)
        self.assertIn("not a pump.fun launch", d.note)

    def test_prior_derived_from_now_when_missing(self):
        payload = {"mint": MINT, "deployer": {
            "address": PAYER, "now": {"launches": 7}}}
        d = parse_pumpdata_launch(MINT, payload)
        self.assertEqual(d.prior_launches, 6)


class TestPumpdataDeployerParse(unittest.TestCase):
    def test_total_and_prior(self):
        payload = {"address": PAYER, "record": {
            "launches": 41, "launches_after_build": 15,
            "graduations": 2}}
        d = parse_pumpdata_deployer(MINT, payload, PAYER)
        self.assertEqual(d.total_launches, 56)
        self.assertEqual(d.prior_launches, 55)
        self.assertEqual(d.prior_graduations, 2)
        self.assertEqual(d.source, "pumpdata-deployer")

    def test_zero_total_is_unknown_not_zero_prior(self):
        payload = {"address": PAYER, "record": {
            "launches": 0, "launches_after_build": 0}}
        d = parse_pumpdata_deployer(MINT, payload, PAYER)
        self.assertIsNone(d.prior_launches)
        self.assertIn("no recorded", d.note)

    def test_missing_record(self):
        d = parse_pumpdata_deployer(MINT, {}, PAYER)
        self.assertIsNone(d.prior_launches)


# ----------------------------------------------------------------------
# RugCheck creator parsing
# ----------------------------------------------------------------------

class TestRugcheckCreatorParse(unittest.TestCase):
    def test_creator_tokens_null_live_shape(self):
        # Live BONK shape: creator set, creatorTokens null.
        report = {"mint": MINT, "creator": PAYER, "creatorTokens": None}
        d = parse_rugcheck_creator(MINT, report)
        self.assertEqual(d.creator_wallet, PAYER)
        self.assertIsNone(d.prior_launches)
        self.assertIsNone(d.payer_wallet)

    def test_creator_tokens_list_excludes_self(self):
        report = {"mint": MINT, "creator": PAYER, "creatorTokens": [
            {"mint": "OtherMint111111111111111111111111111111111"},
            {"mint": MINT},
            "ThirdMint111111111111111111111111111111111",
        ]}
        d = parse_rugcheck_creator(MINT, report)
        self.assertEqual(d.prior_launches, 2)
        self.assertEqual(d.payer_wallet, PAYER)
        self.assertIn("rotation-blind", d.note)

    def test_creator_tokens_rugged_flag(self):
        report = {"mint": MINT, "creator": PAYER, "creatorTokens": [
            {"mint": "OtherMint111111111111111111111111111111111",
             "rugged": True}]}
        d = parse_rugcheck_creator(MINT, report)
        self.assertIs(d.prior_rug, True)

    def test_parse_report_carries_creator_fields(self):
        report = {"mint": MINT, "creator": PAYER, "creatorTokens": None,
                  "rugged": False, "token": {"supply": 1000}}
        data = parse_report(report)
        self.assertEqual(data.creator, PAYER)
        self.assertIsNone(data.creator_tokens_count)
        self.assertIs(data.rugged, False)
        self.assertEqual(data.to_dict()["creator"], PAYER)


# ----------------------------------------------------------------------
# RPC creation-tx payer parsing
# ----------------------------------------------------------------------

class TestCreationTxParse(unittest.TestCase):
    def _tx(self, err=None, keys=None):
        return {"meta": {"err": err},
                "transaction": {"message": {"accountKeys": keys or []}}}

    def test_fee_payer_is_first_signer(self):
        tx = self._tx(keys=[
            {"pubkey": PAYER, "signer": True},
            {"pubkey": MINT, "signer": True}])
        payer, note = parse_creation_tx(tx, MINT)
        self.assertEqual(payer, PAYER)
        self.assertIn("mint signed", note)

    def test_failed_tx_rejected(self):
        tx = self._tx(err={"InstructionError": [0, "Custom"]}, keys=[
            {"pubkey": PAYER, "signer": True}])
        payer, _note = parse_creation_tx(tx, MINT)
        self.assertIsNone(payer)

    def test_empty_result(self):
        payer, _note = parse_creation_tx({}, MINT)
        self.assertIsNone(payer)

    def test_short_wallet(self):
        self.assertEqual(short_wallet(PAYER), "5SZE…CXdh")
        self.assertEqual(short_wallet(None), "unknown payer")


# ----------------------------------------------------------------------
# creator_history rule bands
# ----------------------------------------------------------------------

class TestCreatorHistoryRule(unittest.TestCase):
    def ev(self, creator):
        return evaluate(pool(), info(), now=NOW, creator=creator)

    def test_first_time_passes(self):
        v = self.ev(creator_dict(prior_launches=0))
        self.assertEqual(statuses(v)["creator_history"], PASS)
        self.assertIn("5SZE…CXdh", reasons(v)["creator_history"])

    def test_five_prior_still_passes(self):
        v = self.ev(creator_dict(prior_launches=5))
        self.assertEqual(statuses(v)["creator_history"], PASS)

    def test_warn_band(self):
        v = self.ev(creator_dict(prior_launches=6))
        self.assertEqual(statuses(v)["creator_history"], WARN)
        v19 = self.ev(creator_dict(prior_launches=19))
        self.assertEqual(statuses(v19)["creator_history"], WARN)

    def test_serial_fails(self):
        v = self.ev(creator_dict(prior_launches=20))
        self.assertEqual(statuses(v)["creator_history"], FAIL)
        v50 = self.ev(creator_dict(prior_launches=50))
        self.assertEqual(statuses(v50)["creator_history"], FAIL)
        self.assertIn("50 prior", reasons(v50)["creator_history"])

    def test_prior_rug_fails_even_with_few_launches(self):
        v = self.ev(creator_dict(prior_launches=1, prior_rug=True))
        self.assertEqual(statuses(v)["creator_history"], FAIL)

    def test_unknown_count(self):
        v = self.ev(creator_dict(prior_launches=None,
                                 note="not a pump.fun launch"))
        self.assertEqual(statuses(v)["creator_history"], UNKNOWN)

    def test_not_fetched_is_unknown(self):
        v = evaluate(pool(), info(), now=NOW)
        self.assertEqual(statuses(v)["creator_history"], UNKNOWN)

    def test_creator_data_object_accepted(self):
        data = CreatorData(mint=MINT, payer_wallet=PAYER,
                           prior_launches=50, prior_graduations=0,
                           source="pumpdata-launch")
        v = evaluate(pool(), info(), now=NOW, creator=data)
        self.assertEqual(statuses(v)["creator_history"], FAIL)


# ----------------------------------------------------------------------
# memo rendering
# ----------------------------------------------------------------------

class TestCreatorMemo(unittest.TestCase):
    def test_key_figure_and_source_label(self):
        entry = {
            "token": MINT, "symbol": "TEST", "pool_name": "TEST / SOL",
            "pool_address": "PoolAddr", "verdict": "fail",
            "reserve_in_usd": "50000", "price_usd": "0.001",
            "fdv_usd": "1000000", "volume_usd": {"h24": "5000"},
            "gt_score": 50, "curve_stage": "on_curve",
            "creator": {"payer_wallet": PAYER, "prior_launches": 50,
                        "source": "pumpdata-launch"},
            "sources": {"creator": "pumpdata-launch", "pools": "geckoterminal",
                        "curve_stage": "solana-rpc-pumpfun"},
            "rules": [{"rule": "creator_history", "status": "fail",
                       "reason": "payer 5SZE…CXdh: 50 prior pump.fun "
                                 "launches (>=20 serial-launcher line; "
                                 "pumpdata-launch)"}],
        }
        memo = render_memo(entry, now=NOW)
        self.assertIn("Creator prior launches | 50 prior launches "
                      "(payer 5SZE…CXdh)", memo)
        self.assertIn("pumpdata.fun (launch record)", memo)
        self.assertIn("creator_history | fail", memo)

    def test_missing_creator_renders_unknown(self):
        entry = {"token": MINT, "symbol": "TEST", "verdict": "warn",
                 "sources": {}, "rules": []}
        memo = render_memo(entry, now=NOW)
        self.assertIn("Creator prior launches | unknown", memo)


if __name__ == "__main__":
    unittest.main()
