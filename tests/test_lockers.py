"""Offline tests for on-chain lock-permission reads (2026-12-05 spike).

Covers tailscout.locker_client parsers (Jupiter Lock VestingEscrow,
Streamflow metadata, Raydium classification), aggregation, RugCheck
locker-entry retention, and the lp_lock_permissions rule with
locker-account data. Synthetic account bytes only. No network.
"""

import struct
import unittest
from datetime import datetime, timedelta, timezone

from tailscout.locker_client import (
    JUPITER_DISCRIMINATOR, JUPITER_LOCK_PROGRAM, RAYDIUM_AMM_V4_PROGRAM,
    RAYDIUM_LOCK_PROGRAM, STREAMFLOW_PROGRAM, LockEntry, aggregate,
    classify_raydium_entry, parse_jupiter_escrow,
    parse_streamflow_metadata)
from tailscout.pumpfun_client import b58decode
from tailscout.rugcheck_client import parse_report
from tailscout.rules import PASS, UNKNOWN, WARN, evaluate

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
NOW_TS = int(NOW.timestamp())
POOL_ADDR = "PoolAddr1111111111111111111111111111111111"
RECIPIENT = "9AhKqLR67hwapvG8SA2JFXaCshXc9nALJjpKaHZrsbkw"
CREATOR = "5SZEgtfqNmdg46BEdDWNojdhdW1eFS3CeK5wYkthCXdh"
MINT = "TokenAddr111111111111111111111111111111111"
ESCROW_TOKENS = "9SDAC1fHAk8j7gzMDCWWyPZ9NWsEwALEwnhk6GhchCUe"


def _pk(text: str) -> bytes:
    raw = b58decode(text)
    return raw.rjust(32, b"\x00")[-32:]


def jupiter_bytes(cancel_mode=0, update_mode=0, cliff=None,
                  cancelled_at=0, bump=254, size=296):
    cliff = NOW_TS + 100 * 86400 if cliff is None else cliff
    data = bytearray(296)
    data[0:8] = JUPITER_DISCRIMINATOR
    data[8:40] = _pk(RECIPIENT)
    data[40:72] = _pk(MINT)
    data[72:104] = _pk(CREATOR)
    data[104:136] = _pk(ESCROW_TOKENS)  # base
    data[136] = bump
    data[137] = update_mode
    data[138] = cancel_mode
    struct.pack_into("<Q", data, 144, cliff)
    struct.pack_into("<Q", data, 152, 86400)
    struct.pack_into("<Q", data, 160, 1000)
    struct.pack_into("<Q", data, 168, 100)
    struct.pack_into("<Q", data, 176, 10)
    struct.pack_into("<Q", data, 184, 0)
    struct.pack_into("<Q", data, 192, cliff)
    struct.pack_into("<Q", data, 200, cancelled_at)
    return bytes(data[:size])


def streamflow_bytes(cancel_sender=0, cancel_recipient=0,
                     transfer_sender=0, transfer_recipient=0,
                     start=None, end=None, canceled_at=0,
                     escrow_tokens=ESCROW_TOKENS, size=1104):
    start = NOW_TS if start is None else start
    end = NOW_TS + 200 * 86400 if end is None else end
    data = bytearray(1104)
    struct.pack_into("<Q", data, 0, 4)       # magic
    data[8] = 4                              # version
    struct.pack_into("<Q", data, 9, NOW_TS - 86400)
    struct.pack_into("<Q", data, 25, canceled_at)
    struct.pack_into("<Q", data, 33, end)
    data[49:81] = _pk(CREATOR)               # sender
    data[113:145] = _pk(RECIPIENT)
    data[177:209] = _pk(MINT)
    data[209:241] = _pk(escrow_tokens)
    struct.pack_into("<Q", data, 409, start)
    struct.pack_into("<Q", data, 417, 1_000_000)
    struct.pack_into("<Q", data, 425, 86400)
    struct.pack_into("<Q", data, 433, 1000)
    struct.pack_into("<Q", data, 441, start)  # cliff
    struct.pack_into("<Q", data, 449, 999_999)
    data[457] = cancel_sender
    data[458] = cancel_recipient
    data[460] = transfer_sender
    data[461] = transfer_recipient
    return bytes(data[:size])


def entry(**over):
    base = {"key": "LockAcct111111111111111111111111111111111",
            "program_id": JUPITER_LOCK_PROGRAM,
            "locker_type": "jupiter_locker",
            "token_account": ESCROW_TOKENS,
            "usdc_locked": 1000.0, "rugcheck_unlock_ts": 0}
    base.update(over)
    return LockEntry(**base)


def pool(**over):
    base = {
        "address": POOL_ADDR, "name": "TEST / SOL",
        "reserve_in_usd": "50000", "volume_usd": {"h24": "5000"},
        "pool_created_at": (NOW - timedelta(hours=30)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "transactions": {"h24": {"buys": 120, "sells": 100}},
    }
    base.update(over)
    return base


def info(**over):
    base = {
        "address": MINT, "symbol": "TEST",
        "mint_authority": None, "freeze_authority": None,
        "developer_holding_percentage": "1.5",
        "holders": {"distribution_percentage": {"top_10": "9.2"}},
    }
    base.update(over)
    return base


def rc_dict(**over):
    base = {
        "lp_locked_pct": 95.0, "burned_pct": 0.0,
        "locked_usd": 50000.0, "soon_unlock_usd": 0.0,
        "expired_lock_usd": 0.0, "lockers_present": True,
        "earliest_unlock_ts": NOW_TS + 200 * 86400,
        "insider_total_pct": 0.0, "metadata_mutable": False,
        "market_pubkeys": [POOL_ADDR],
        "single_sided_pools": [], "near_single_sided_pools": [],
        "locker_types": ["jupiter_locker"], "cliff_share_pct": 40.0,
    }
    base.update(over)
    return base


def mint_dict(**over):
    base = {
        "program": "spl-token", "extensions": [],
        "permanent_delegate": None, "transfer_hook_program": None,
        "transfer_hook_authority": None, "pausable": False,
        "paused": None, "non_transferable": False,
        "default_account_state": None, "transfer_fee_bps": None,
        "transfer_fee_authority": None,
    }
    base.update(over)
    return base


def agg(entries):
    return aggregate(entries, now_ts=NOW_TS)


def statuses(v):
    return {r.rule: r.status for r in v.results}


def reasons(v):
    return {r.rule: r.reason for r in v.results}


class TestJupiterParser(unittest.TestCase):
    def test_non_cancelable(self):
        e = parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM,
                                 jupiter_bytes())
        self.assertTrue(e.parsed)
        self.assertFalse(e.cancelable_by_creator)
        self.assertFalse(e.cancelable_by_recipient)
        self.assertFalse(e.recipient_changeable_by_creator)
        self.assertFalse(e.cancelled)
        self.assertEqual(e.onchain_unlock_ts, NOW_TS + 100 * 86400)

    def test_creator_cancelable(self):
        e = parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM,
                                 jupiter_bytes(cancel_mode=1))
        self.assertTrue(e.cancelable_by_creator)
        self.assertFalse(e.cancelable_by_recipient)

    def test_either_mode(self):
        e = parse_jupiter_escrow(
            entry(), JUPITER_LOCK_PROGRAM,
            jupiter_bytes(cancel_mode=3, update_mode=2))
        self.assertTrue(e.cancelable_by_creator)
        self.assertTrue(e.cancelable_by_recipient)
        self.assertFalse(e.recipient_changeable_by_creator)
        self.assertTrue(e.recipient_changeable_by_recipient)

    def test_cancelled(self):
        e = parse_jupiter_escrow(
            entry(), JUPITER_LOCK_PROGRAM,
            jupiter_bytes(cancel_mode=1, cancelled_at=NOW_TS))
        self.assertTrue(e.parsed)
        self.assertTrue(e.cancelled)

    def test_bad_discriminator_rejected(self):
        data = bytearray(jupiter_bytes())
        data[0] ^= 0xFF
        e = parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM, bytes(data))
        self.assertFalse(e.parsed)

    def test_wrong_owner_rejected(self):
        e = parse_jupiter_escrow(entry(), STREAMFLOW_PROGRAM,
                                 jupiter_bytes())
        self.assertFalse(e.parsed)

    def test_mode_out_of_range_rejected(self):
        e = parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM,
                                 jupiter_bytes(cancel_mode=9))
        self.assertFalse(e.parsed)

    def test_short_account_rejected(self):
        e = parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM,
                                 jupiter_bytes(size=100))
        self.assertFalse(e.parsed)


class TestStreamflowParser(unittest.TestCase):
    def test_lock_flags(self):
        e = parse_streamflow_metadata(entry(), STREAMFLOW_PROGRAM,
                                      streamflow_bytes())
        self.assertTrue(e.parsed)
        self.assertFalse(e.cancelable_by_creator)
        self.assertFalse(e.cancelable_by_recipient)
        self.assertEqual(e.onchain_unlock_ts, NOW_TS + 200 * 86400)

    def test_sender_cancelable(self):
        e = parse_streamflow_metadata(
            entry(), STREAMFLOW_PROGRAM,
            streamflow_bytes(cancel_sender=1, transfer_recipient=1))
        self.assertTrue(e.cancelable_by_creator)
        self.assertTrue(e.recipient_changeable_by_recipient)

    def test_escrow_mismatch_rejected(self):
        e = parse_streamflow_metadata(
            entry(), STREAMFLOW_PROGRAM,
            streamflow_bytes(escrow_tokens=CREATOR))
        self.assertFalse(e.parsed)

    def test_wrong_length_rejected(self):
        e = parse_streamflow_metadata(entry(), STREAMFLOW_PROGRAM,
                                      streamflow_bytes(size=320))
        self.assertFalse(e.parsed)

    def test_flag_out_of_range_rejected(self):
        data = bytearray(streamflow_bytes())
        data[457] = 7
        e = parse_streamflow_metadata(entry(), STREAMFLOW_PROGRAM,
                                      bytes(data))
        self.assertFalse(e.parsed)

    def test_canceled(self):
        e = parse_streamflow_metadata(
            entry(), STREAMFLOW_PROGRAM,
            streamflow_bytes(canceled_at=NOW_TS))
        self.assertTrue(e.parsed)
        self.assertTrue(e.cancelled)


class TestRaydiumClassification(unittest.TestCase):
    def test_amm_v4_mint_aggregate(self):
        e = classify_raydium_entry(
            entry(program_id=RAYDIUM_AMM_V4_PROGRAM),
            "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", bytes(82))
        self.assertEqual(e.kind, "raydium_aggregate")
        self.assertFalse(e.parsed)

    def test_burn_earn_permanent(self):
        e = classify_raydium_entry(
            entry(program_id=RAYDIUM_LOCK_PROGRAM),
            RAYDIUM_LOCK_PROGRAM, bytes(200))
        self.assertEqual(e.kind, "raydium_burn_earn")
        self.assertTrue(e.parsed)
        self.assertFalse(e.cancelable_by_creator)

    def test_burn_earn_wrong_owner_unverified(self):
        e = classify_raydium_entry(
            entry(program_id=RAYDIUM_LOCK_PROGRAM),
            "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", bytes(82))
        self.assertFalse(e.parsed)


class TestAggregate(unittest.TestCase):
    def test_all_non_cancelable(self):
        entries = [
            parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM,
                                 jupiter_bytes()),
            parse_streamflow_metadata(entry(), STREAMFLOW_PROGRAM,
                                      streamflow_bytes()),
        ]
        data = agg(entries)
        self.assertEqual(data.locks_total, 2)
        self.assertEqual(data.locks_active, 2)
        self.assertTrue(data.all_verified_non_cancelable)

    def test_unverified_blocks_full_verification(self):
        entries = [
            parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM,
                                 jupiter_bytes()),
            entry(key="OtherLock1111111111111111111111111111111",
                  program_id="UnknownProg1111111111111111111111111111"),
        ]
        data = agg(entries)
        self.assertEqual(data.locks_unverified, 1)
        self.assertFalse(data.all_verified_non_cancelable)

    def test_cancelled_excluded_from_active(self):
        entries = [
            parse_jupiter_escrow(
                entry(), JUPITER_LOCK_PROGRAM,
                jupiter_bytes(cancel_mode=1, cancelled_at=NOW_TS)),
            parse_jupiter_escrow(
                entry(key="Lock2Acct1111111111111111111111111111111"),
                JUPITER_LOCK_PROGRAM, jupiter_bytes()),
        ]
        data = agg(entries)
        self.assertEqual(data.locks_cancelled, 1)
        self.assertEqual(data.locks_active, 1)
        self.assertFalse(data.any_creator_cancelable)
        self.assertTrue(data.all_verified_non_cancelable)

    def test_aggregates_not_counted_as_locks(self):
        entries = [classify_raydium_entry(
            entry(program_id=RAYDIUM_AMM_V4_PROGRAM),
            "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", bytes(82))]
        data = agg(entries)
        self.assertEqual(data.locks_total, 0)
        self.assertEqual(data.aggregates, 1)

    def test_expired_excluded_from_active(self):
        entries = [
            parse_streamflow_metadata(
                entry(), STREAMFLOW_PROGRAM,
                streamflow_bytes(cancel_sender=1,
                                 start=NOW_TS - 300 * 86400,
                                 end=NOW_TS - 86400)),
            parse_jupiter_escrow(
                entry(key="Lock2Acct1111111111111111111111111111111"),
                JUPITER_LOCK_PROGRAM, jupiter_bytes()),
        ]
        data = agg(entries)
        self.assertEqual(data.locks_expired, 1)
        self.assertEqual(data.locks_active, 1)
        self.assertFalse(data.any_creator_cancelable)
        self.assertTrue(data.all_verified_non_cancelable)


class TestRugCheckLockerEntries(unittest.TestCase):
    def test_entries_retained(self):
        rep = {
            "mint": MINT,
            "token": {"supply": 1_000_000_000, "decimals": 6},
            "markets": [],
            "lockers": {
                "LockAcct111111111111111111111111111111111": {
                    "programID": JUPITER_LOCK_PROGRAM,
                    "tokenAccount": ESCROW_TOKENS,
                    "owner": JUPITER_LOCK_PROGRAM,
                    "unlockDate": NOW_TS + 100 * 86400,
                    "usdcLocked": 1234.5,
                    "type": "jupiter_locker",
                },
            },
            "topHolders": [], "knownAccounts": {},
        }
        data = parse_report(rep, now_ts=NOW_TS)
        self.assertEqual(len(data.lockers), 1)
        e = data.lockers[0]
        self.assertEqual(e["program_id"], JUPITER_LOCK_PROGRAM)
        self.assertEqual(e["token_account"], ESCROW_TOKENS)
        self.assertEqual(e["unlock_ts"], NOW_TS + 100 * 86400)
        self.assertAlmostEqual(e["usdc_locked"], 1234.5)
        self.assertEqual(data.to_dict()["lockers"], data.lockers)


class TestLockPermissionsRule(unittest.TestCase):
    def ev(self, locker, rc=None):
        return evaluate(pool(), info(), now=NOW,
                        rugcheck=rc or rc_dict(), mint=mint_dict(),
                        locker=locker)

    def test_creator_cancelable_warns(self):
        locker = agg([parse_jupiter_escrow(
            entry(), JUPITER_LOCK_PROGRAM, jupiter_bytes(cancel_mode=1))])
        v = self.ev(locker)
        self.assertEqual(statuses(v)["lp_lock_permissions"], WARN)
        self.assertIn("cancelled by its creator",
                      reasons(v)["lp_lock_permissions"])

    def test_recipient_cancelable_warns(self):
        locker = agg([parse_streamflow_metadata(
            entry(), STREAMFLOW_PROGRAM,
            streamflow_bytes(cancel_recipient=1))])
        v = self.ev(locker)
        self.assertEqual(statuses(v)["lp_lock_permissions"], WARN)
        self.assertIn("cancelled by its recipient",
                      reasons(v)["lp_lock_permissions"])

    def test_all_non_cancelable_passes(self):
        locker = agg([parse_jupiter_escrow(
            entry(), JUPITER_LOCK_PROGRAM, jupiter_bytes())])
        v = self.ev(locker)
        self.assertEqual(statuses(v)["lp_lock_permissions"], PASS)
        self.assertIn("no active lock can be cancelled",
                      reasons(v)["lp_lock_permissions"])

    def test_cliff_still_warns_when_non_cancelable(self):
        locker = agg([parse_jupiter_escrow(
            entry(), JUPITER_LOCK_PROGRAM, jupiter_bytes())])
        v = self.ev(locker, rc=rc_dict(cliff_share_pct=80.0))
        self.assertEqual(statuses(v)["lp_lock_permissions"], WARN)
        self.assertIn("single date", reasons(v)["lp_lock_permissions"])

    def test_partial_verification_unknown(self):
        locker = agg([
            parse_jupiter_escrow(entry(), JUPITER_LOCK_PROGRAM,
                                 jupiter_bytes()),
            entry(key="OtherLock1111111111111111111111111111111",
                  program_id="UnknownProg1111111111111111111111111111"),
        ])
        v = self.ev(locker)
        self.assertEqual(statuses(v)["lp_lock_permissions"], UNKNOWN)
        self.assertIn("could not be read",
                      reasons(v)["lp_lock_permissions"])

    def test_all_cancelled_unknown(self):
        locker = agg([parse_jupiter_escrow(
            entry(), JUPITER_LOCK_PROGRAM,
            jupiter_bytes(cancel_mode=1, cancelled_at=NOW_TS))])
        v = self.ev(locker)
        self.assertEqual(statuses(v)["lp_lock_permissions"], UNKNOWN)
        self.assertIn("already cancelled",
                      reasons(v)["lp_lock_permissions"])

    def test_raydium_aggregate_only_unknown(self):
        locker = agg([classify_raydium_entry(
            entry(program_id=RAYDIUM_AMM_V4_PROGRAM),
            "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", bytes(82))])
        v = self.ev(locker)
        self.assertEqual(statuses(v)["lp_lock_permissions"], UNKNOWN)
        self.assertIn("per-market LP aggregates",
                      reasons(v)["lp_lock_permissions"])

    def test_no_locker_data_keeps_old_unknown(self):
        v = self.ev(None)
        self.assertEqual(statuses(v)["lp_lock_permissions"], UNKNOWN)
        self.assertIn("cannot be verified",
                      reasons(v)["lp_lock_permissions"])

    def test_burned_cover_still_passes(self):
        locker = agg([parse_jupiter_escrow(
            entry(), JUPITER_LOCK_PROGRAM, jupiter_bytes(cancel_mode=1))])
        v = self.ev(locker, rc=rc_dict(lp_locked_pct=100.0,
                                       burned_pct=100.0))
        self.assertEqual(statuses(v)["lp_lock_permissions"], PASS)

    def test_dict_form_accepted(self):
        locker = {
            "locks_total": 1, "locks_active": 1, "locks_cancelled": 0,
            "locks_unverified": 0, "aggregates": 0,
            "any_creator_cancelable": False,
            "any_recipient_cancelable": False,
            "any_recipient_changeable": True,
            "all_verified_non_cancelable": True,
        }
        v = self.ev(locker)
        self.assertEqual(statuses(v)["lp_lock_permissions"], PASS)
        self.assertIn("recipient can be changed",
                      reasons(v)["lp_lock_permissions"])


if __name__ == "__main__":
    unittest.main()
