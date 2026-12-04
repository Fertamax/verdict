"""Offline tests for gap-closing rules (2026-12-04): Token-2022
extensions, LP lock quality, insider networks, mutable metadata.

Covers mint parsing (jsonParsed + synthetic base64 TLV buffer),
RugCheck lockers/burned/insider parsing, rule bands, memo rendering.
No network.
"""

import base64
import struct
import unittest
from datetime import datetime, timedelta, timezone

from tailscout.memo import render_memo
from tailscout.mint_client import (
    TOKEN_2022_PROGRAM, parse_mint_base64, parse_mint_jsonparsed)
from tailscout.rugcheck_client import parse_report, weighted_burned_pct
from tailscout.rules import FAIL, PASS, UNKNOWN, WARN, evaluate

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
NOW_TS = NOW.timestamp()
SOME_PUBKEY = "9AhKqLR67hwapvG8SA2JFXaCshXc9nALJjpKaHZrsbkw"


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
        "address": "TokenAddr111111111111111111111111111111111",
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


def mint_dict(**over):
    base = {
        "program": "token-2022", "extensions": [],
        "permanent_delegate": None, "transfer_hook_program": None,
        "pausable": False, "paused": None, "non_transferable": False,
        "default_account_state": None, "transfer_fee_bps": None,
    }
    base.update(over)
    return base


def rc_dict(**over):
    base = {
        "lp_locked_pct": 100.0, "burned_pct": 100.0,
        "locked_usd": 50000.0, "soon_unlock_usd": 0.0,
        "expired_lock_usd": 0.0, "lockers_present": False,
        "earliest_unlock_ts": None, "insider_total_pct": 0.0,
        "metadata_mutable": False,
    }
    base.update(over)
    return base


# ----------------------------------------------------------------------
# Token-2022 rule bands (dict form)
# ----------------------------------------------------------------------

class TestToken2022Rule(unittest.TestCase):
    def ev(self, mint):
        return evaluate(pool(), info(), now=NOW,
                        rugcheck=rc_dict(), mint=mint)

    def test_classic_spl_passes(self):
        v = self.ev(mint_dict(program="spl-token"))
        self.assertEqual(statuses(v)["token2022_extensions"], PASS)

    def test_missing_mint_is_unknown(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc_dict())
        self.assertEqual(statuses(v)["token2022_extensions"], UNKNOWN)

    def test_permanent_delegate_fails(self):
        v = self.ev(mint_dict(permanent_delegate=SOME_PUBKEY,
                              extensions=["permanentDelegate"]))
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)
        self.assertIn("permanent delegate", reasons(v)["token2022_extensions"])

    def test_transfer_hook_fails(self):
        v = self.ev(mint_dict(transfer_hook_program=SOME_PUBKEY))
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)

    def test_pausable_fails(self):
        v = self.ev(mint_dict(pausable=True, paused=False))
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)
        v2 = self.ev(mint_dict(pausable=True, paused=True))
        self.assertIn("currently paused", reasons(v2)["token2022_extensions"])

    def test_non_transferable_fails(self):
        v = self.ev(mint_dict(non_transferable=True))
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)

    def test_default_frozen_fails(self):
        v = self.ev(mint_dict(default_account_state="frozen"))
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)

    def test_transfer_fee_bands(self):
        warn = self.ev(mint_dict(transfer_fee_bps=500))
        self.assertEqual(statuses(warn)["token2022_extensions"], WARN)
        self.assertIn("500 bps", reasons(warn)["token2022_extensions"])
        fail = self.ev(mint_dict(transfer_fee_bps=2000))
        self.assertEqual(statuses(fail)["token2022_extensions"], FAIL)
        self.assertIn("PROPOSAL", reasons(fail)["token2022_extensions"])

    def test_clean_token2022_passes(self):
        v = self.ev(mint_dict(extensions=["metadataPointer", "tokenMetadata"]))
        self.assertEqual(statuses(v)["token2022_extensions"], PASS)


# ----------------------------------------------------------------------
# Mint parsing: jsonParsed + synthetic base64 TLV buffer
# ----------------------------------------------------------------------

def jsonparsed_account(extensions, owner=TOKEN_2022_PROGRAM):
    return {
        "owner": owner,
        "data": {"parsed": {"type": "mint", "info": {
            "decimals": 6, "extensions": extensions}}},
    }


class TestMintParsing(unittest.TestCase):
    def test_jsonparsed_permanent_delegate_and_fee(self):
        acct = jsonparsed_account([
            {"extension": "permanentDelegate",
             "state": {"delegate": SOME_PUBKEY}},
            {"extension": "transferFeeConfig", "state": {
                "olderTransferFee": {"transferFeeBasisPoints": 100},
                "newerTransferFee": {"transferFeeBasisPoints": 250},
                "transferFeeConfigAuthority": SOME_PUBKEY}},
        ])
        data = parse_mint_jsonparsed("MintX", acct)
        self.assertEqual(data.program, "token-2022")
        self.assertEqual(data.permanent_delegate, SOME_PUBKEY)
        self.assertEqual(data.transfer_fee_bps, 250)  # max of the two

    def test_jsonparsed_zero_hook_program_is_unset(self):
        acct = jsonparsed_account([
            {"extension": "transferHook", "state": {
                "authority": SOME_PUBKEY,
                "programId": "11111111111111111111111111111111"}},
        ])
        data = parse_mint_jsonparsed("MintX", acct)
        self.assertIsNone(data.transfer_hook_program)

    def test_base64_tlv_permanent_delegate(self):
        # 82-byte mint base + account-type byte (1=Mint) + TLV entries:
        # permanentDelegate (type 12, 32-byte value), then padding.
        delegate = bytes(range(32))
        buf = bytearray(82)
        buf.append(1)
        buf += struct.pack("<HH", 12, 32) + delegate
        buf += struct.pack("<HH", 0, 0)
        acct = {"owner": TOKEN_2022_PROGRAM,
                "data": [base64.b64encode(bytes(buf)).decode(), "base64"]}
        data = parse_mint_base64("MintX", acct)
        self.assertEqual(data.program, "token-2022")
        self.assertIn("permanentDelegate", data.extensions)
        self.assertIsNotNone(data.permanent_delegate)
        # And the rule fires on the parsed object.
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc_dict(), mint=data)
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)

    def test_base64_tlv_transfer_fee_and_frozen_default(self):
        fee_value = bytearray(108)
        struct.pack_into("<H", fee_value, 88, 50)    # older bps
        struct.pack_into("<H", fee_value, 106, 300)  # newer bps
        buf = bytearray(82)
        buf.append(1)
        buf += struct.pack("<HH", 1, 108) + bytes(fee_value)
        buf += struct.pack("<HH", 6, 1) + bytes([2])  # default frozen
        buf += struct.pack("<HH", 0, 0)
        acct = {"owner": TOKEN_2022_PROGRAM,
                "data": [base64.b64encode(bytes(buf)).decode(), "base64"]}
        data = parse_mint_base64("MintX", acct)
        self.assertEqual(data.transfer_fee_bps, 300)
        self.assertEqual(data.default_account_state, "frozen")

    def test_base64_classic_spl_has_no_extensions(self):
        buf = bytes(82)
        acct = {"owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                "data": [base64.b64encode(buf).decode(), "base64"]}
        data = parse_mint_base64("MintX", acct)
        self.assertEqual(data.program, "spl-token")
        self.assertEqual(data.extensions, [])


# ----------------------------------------------------------------------
# LP lock quality rule
# ----------------------------------------------------------------------

class TestLpLockQuality(unittest.TestCase):
    def ev(self, rc):
        return evaluate(pool(), info(), now=NOW, rugcheck=rc,
                        mint=mint_dict(program="spl-token"))

    def test_burned_passes(self):
        v = self.ev(rc_dict())
        self.assertEqual(statuses(v)["lp_lock_quality"], PASS)
        self.assertIn("burned", reasons(v)["lp_lock_quality"])

    def test_long_lock_passes_proposal(self):
        v = self.ev(rc_dict(
            burned_pct=0.0, lockers_present=True,
            earliest_unlock_ts=int(NOW_TS + 200 * 86400)))
        self.assertEqual(statuses(v)["lp_lock_quality"], PASS)
        self.assertIn("PROPOSAL", reasons(v)["lp_lock_quality"])

    def test_short_lock_warns(self):
        v = self.ev(rc_dict(
            burned_pct=0.0, lockers_present=True,
            earliest_unlock_ts=int(NOW_TS + 30 * 86400)))
        self.assertEqual(statuses(v)["lp_lock_quality"], WARN)

    def test_material_expired_lock_fails(self):
        v = self.ev(rc_dict(
            burned_pct=0.0, lockers_present=True,
            expired_lock_usd=20000.0, soon_unlock_usd=20000.0))
        self.assertEqual(statuses(v)["lp_lock_quality"], FAIL)

    def test_small_expired_lock_warns_not_fails(self):
        v = self.ev(rc_dict(
            burned_pct=0.0, lockers_present=True,
            expired_lock_usd=600.0, soon_unlock_usd=600.0))
        self.assertEqual(statuses(v)["lp_lock_quality"], WARN)

    def test_unlocked_fails(self):
        v = self.ev(rc_dict(lp_locked_pct=20.0, burned_pct=0.0))
        self.assertEqual(statuses(v)["lp_lock_quality"], FAIL)

    def test_absent_data_is_unknown(self):
        v = self.ev({"lp_locked_pct": 95.0})
        self.assertEqual(statuses(v)["lp_lock_quality"], UNKNOWN)

    def test_missing_rugcheck_is_unknown(self):
        v = evaluate(pool(), info(), now=NOW,
                     mint=mint_dict(program="spl-token"))
        self.assertEqual(statuses(v)["lp_lock_quality"], UNKNOWN)


# ----------------------------------------------------------------------
# Insider network + mutable metadata rules
# ----------------------------------------------------------------------

class TestInsiderAndMetadata(unittest.TestCase):
    def ev(self, rc):
        return evaluate(pool(), info(), now=NOW, rugcheck=rc,
                        mint=mint_dict(program="spl-token"))

    def test_insider_bands(self):
        self.assertEqual(statuses(self.ev(rc_dict(
            insider_total_pct=5.0)))["insider_network"], PASS)
        self.assertEqual(statuses(self.ev(rc_dict(
            insider_total_pct=20.0)))["insider_network"], WARN)
        fail = self.ev(rc_dict(insider_total_pct=45.0))
        self.assertEqual(statuses(fail)["insider_network"], FAIL)
        self.assertIn("PROPOSAL", reasons(fail)["insider_network"])

    def test_insider_absent_is_unknown(self):
        v = self.ev({"lp_locked_pct": 100.0})
        self.assertEqual(statuses(v)["insider_network"], UNKNOWN)

    def test_mutable_metadata_warns(self):
        v = self.ev(rc_dict(metadata_mutable=True))
        self.assertEqual(statuses(v)["mutable_metadata"], WARN)

    def test_immutable_metadata_passes(self):
        v = self.ev(rc_dict(metadata_mutable=False))
        self.assertEqual(statuses(v)["mutable_metadata"], PASS)

    def test_metadata_absent_is_unknown(self):
        v = self.ev({"lp_locked_pct": 100.0})
        self.assertEqual(statuses(v)["mutable_metadata"], UNKNOWN)


# ----------------------------------------------------------------------
# RugCheck parsing: lockers / burned / insiders / metadata
# ----------------------------------------------------------------------

def gap_report(**over):
    base = {
        "mint": "TokenAddr111111111111111111111111111111111",
        "token": {"supply": 1_000_000_000_000, "decimals": 6},
        "tokenProgram": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        "tokenMeta": {"mutable": True, "updateAuthority": SOME_PUBKEY},
        "markets": [
            {"pubkey": "PoolAcct1111111111111111111111111111111111",
             "lp": {"lpLockedPct": 100.0, "lpLockedUSD": 40000.0,
                    "baseUSD": 30000.0, "quoteUSD": 10000.0,
                    "lpTotalSupply": 100.0, "lpCurrentSupply": 0.0}},
            {"pubkey": "PoolAcct2222222222222222222222222222222222",
             "lp": {"lpLockedPct": 50.0, "lpLockedUSD": 5000.0,
                    "baseUSD": 5000.0, "quoteUSD": 5000.0,
                    "lpTotalSupply": 100.0, "lpCurrentSupply": 50.0}},
        ],
        "lockers": {
            "LockerFuture111111111111111111111111111111": {
                "type": "jupiter_locker", "usdcLocked": 3000.0,
                "unlockDate": int(NOW_TS + 200 * 86400)},
            "LockerExpired11111111111111111111111111111": {
                "type": "raydium_locker", "usdcLocked": 500.0,
                "unlockDate": int(NOW_TS - 86400)},
            "LockerNoExpiry1111111111111111111111111111": {
                "type": "streamflow", "usdcLocked": 100.0, "unlockDate": 0},
        },
        "insiderNetworks": [
            {"id": "net-a", "type": "transfer", "size": 5,
             "currentHolding": 150_000_000_000},
            {"id": "net-b", "type": "trade", "size": 3,
             "currentHolding": 50_000_000_000},
        ],
        "topHolders": [],
        "knownAccounts": {},
    }
    base.update(over)
    return base


class TestGapParsing(unittest.TestCase):
    def test_weighted_burned_pct(self):
        # (100*40000 + 50*10000) / 50000 = 90.0
        self.assertAlmostEqual(weighted_burned_pct(gap_report()), 90.0)

    def test_locker_classification(self):
        data = parse_report(gap_report(), now_ts=NOW_TS)
        self.assertTrue(data.lockers_present)
        self.assertEqual(data.lockers_count, 3)
        self.assertAlmostEqual(data.time_locked_usd, 3000.0)
        self.assertAlmostEqual(data.expired_lock_usd, 500.0)
        self.assertAlmostEqual(data.no_expiry_lock_usd, 100.0)
        self.assertAlmostEqual(data.soon_unlock_usd, 500.0)
        self.assertEqual(data.earliest_unlock_ts, int(NOW_TS + 200 * 86400))
        self.assertAlmostEqual(data.locked_usd, 45000.0)
        self.assertAlmostEqual(data.burned_pct, 90.0)

    def test_insider_pct_and_metadata(self):
        data = parse_report(gap_report(), now_ts=NOW_TS)
        # (150e9 + 50e9) / 1e12 = 20%
        self.assertAlmostEqual(data.insider_total_pct, 20.0)
        self.assertEqual(data.insider_networks_count, 2)
        self.assertTrue(data.metadata_mutable)

    def test_empty_insider_list_is_zero_not_none(self):
        data = parse_report(gap_report(insiderNetworks=[]), now_ts=NOW_TS)
        self.assertEqual(data.insider_total_pct, 0.0)

    def test_absent_insider_field_is_none(self):
        rep = gap_report()
        del rep["insiderNetworks"]
        data = parse_report(rep, now_ts=NOW_TS)
        self.assertIsNone(data.insider_total_pct)

    def test_parse_then_evaluate_gap_rules(self):
        data = parse_report(gap_report(), now_ts=NOW_TS)
        v = evaluate(pool(), info(), now=NOW, rugcheck=data,
                     mint=mint_dict(program="spl-token"))
        s = statuses(v)
        # weighted lp = (100*40000+50*10000)/50000 = 90 -> PASS band
        self.assertEqual(s["lp_locked"], PASS)
        # burned 90 >= 0.9*90 -> burned PASS despite small expired lock
        self.assertEqual(s["lp_lock_quality"], PASS)
        self.assertEqual(s["insider_network"], WARN)   # 20%
        self.assertEqual(s["mutable_metadata"], WARN)  # mutable


# ----------------------------------------------------------------------
# Memo rendering with new figures
# ----------------------------------------------------------------------

class TestMemoGapFigures(unittest.TestCase):
    def test_memo_renders_new_figures_and_sources(self):
        entry = {
            "token": "TokenAddr111111111111111111111111111111111",
            "symbol": "TEST", "pool_name": "TEST / SOL",
            "pool_address": "PoolAddr1111111111111111111111111111111111",
            "verdict": "warn", "reserve_in_usd": "50000",
            "pool_created_at": "2026-12-03T00:00:00Z",
            "price_usd": "0.001", "fdv_usd": "1000000",
            "volume_usd": {"h24": "5000"}, "gt_score": 80,
            "curve_stage": "not_pumpfun",
            "rugcheck": {"lp_locked_pct": 100.0, "burned_pct": 100.0,
                         "top10_ex_pool_pct": 9.2, "top10_raw_pct": 9.2,
                         "insider_total_pct": 20.0,
                         "metadata_mutable": True},
            "mint": {"program": "token-2022",
                     "extensions": ["permanentDelegate"]},
            "sources": {"pools": "geckoterminal",
                        "token_info": "geckoterminal",
                        "lp_locked": "rugcheck",
                        "lp_lock_quality": "rugcheck-lockers",
                        "top10": "rugcheck-ex-pool",
                        "insider": "rugcheck-insiders",
                        "token2022": "solana-rpc-mint",
                        "metadata": "rugcheck-tokenmeta",
                        "curve_stage": "solana-rpc-pumpfun"},
            "rules": [
                {"rule": "token2022_extensions", "status": "fail",
                 "reason": "permanent delegate set"},
                {"rule": "lp_lock_quality", "status": "pass",
                 "reason": "LP burned 100.0%"},
                {"rule": "insider_network", "status": "warn",
                 "reason": "insider networks hold 20.0%"},
                {"rule": "mutable_metadata", "status": "warn",
                 "reason": "metadata mutable"},
            ],
        }
        md = render_memo(entry, now=NOW)
        self.assertIn("| LP burned | 100.0% | RugCheck (lockers) |", md)
        self.assertIn("| Insider networks | 20.0% | RugCheck (insider networks) |", md)
        self.assertIn("token-2022 (permanentDelegate)", md)
        self.assertIn("Solana RPC (mint account)", md)
        self.assertIn("| Metadata | mutable | RugCheck (token metadata) |", md)
        self.assertIn("PROPOSAL", md)  # proposal-threshold caveat


if __name__ == "__main__":
    unittest.main()
