"""Offline tests for round-2 gap rules (2026-12-04): wash proxy,
single-sided pool, LP lock permissions (cliff), pool provenance,
Token-2022 latent authorities.

Covers RugCheck market-side + locker-cliff parsing, rule bands
(pass/warn/fail/unknown per rule), mint latent-authority parsing
(jsonParsed + base64 TLV), memo rendering. No network.
"""

import base64
import struct
import unittest
from datetime import datetime, timedelta, timezone

from tailscout.memo import render_memo
from tailscout.mint_client import (
    TOKEN_2022_PROGRAM, parse_mint_base64, parse_mint_jsonparsed)
from tailscout.rugcheck_client import parse_report
from tailscout.rules import FAIL, PASS, UNKNOWN, WARN, evaluate

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
NOW_TS = NOW.timestamp()
SOME_PUBKEY = "9AhKqLR67hwapvG8SA2JFXaCshXc9nALJjpKaHZrsbkw"
POOL_ADDR = "PoolAddr1111111111111111111111111111111111"


def pool(**over):
    base = {
        "address": POOL_ADDR,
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


def rc_dict(**over):
    base = {
        "lp_locked_pct": 100.0, "burned_pct": 100.0,
        "locked_usd": 50000.0, "soon_unlock_usd": 0.0,
        "expired_lock_usd": 0.0, "lockers_present": False,
        "earliest_unlock_ts": None, "insider_total_pct": 0.0,
        "metadata_mutable": False,
        "market_pubkeys": [POOL_ADDR],
        "single_sided_pools": [], "near_single_sided_pools": [],
        "locker_types": [], "cliff_share_pct": None,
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


# ----------------------------------------------------------------------
# wash_proxy
# ----------------------------------------------------------------------

class TestWashProxy(unittest.TestCase):
    def ev(self, p):
        return evaluate(p, info(), now=NOW, rugcheck=rc_dict(),
                        mint=mint_dict())

    def test_normal_turnover_passes(self):
        v = self.ev(pool())  # 5000/50000 = 0.1x
        self.assertEqual(statuses(v)["wash_proxy"], PASS)

    def test_warn_band(self):
        v = self.ev(pool(volume_usd={"h24": "3000000"}))  # 60x
        self.assertEqual(statuses(v)["wash_proxy"], WARN)
        self.assertIn("60x", reasons(v)["wash_proxy"])

    def test_fail_band(self):
        v = self.ev(pool(volume_usd={"h24": "20000000"}))  # 400x
        self.assertEqual(statuses(v)["wash_proxy"], FAIL)
        self.assertIn("200x", reasons(v)["wash_proxy"])

    def test_missing_volume_unknown(self):
        p = pool()
        del p["volume_usd"]
        self.assertEqual(statuses(self.ev(p))["wash_proxy"], UNKNOWN)

    def test_zero_reserve_unknown(self):
        v = self.ev(pool(reserve_in_usd="0"))
        self.assertEqual(statuses(v)["wash_proxy"], UNKNOWN)

    def test_scalar_volume_accepted(self):
        v = self.ev(pool(volume_usd="3000000"))
        self.assertEqual(statuses(v)["wash_proxy"], WARN)


# ----------------------------------------------------------------------
# single_sided_pool: parsing + rule
# ----------------------------------------------------------------------

def sides_report(**over):
    base = {
        "mint": "TokenAddr111111111111111111111111111111111",
        "token": {"supply": 1_000_000_000_000, "decimals": 6},
        "markets": [
            {"pubkey": POOL_ADDR,
             "lp": {"lpLockedPct": 100.0, "baseUSD": 30000.0,
                    "quoteUSD": 10000.0}},
            {"pubkey": "SingleSidedPool111111111111111111111111111",
             "lp": {"lpLockedPct": 100.0, "baseUSD": 50000.0,
                    "quoteUSD": 0.0}},
            {"pubkey": "NearSinglePool1111111111111111111111111111",
             "lp": {"lpLockedPct": 100.0, "baseUSD": 100000.0,
                    "quoteUSD": 10.0}},  # 0.01% < 0.1% line
            {"pubkey": "NoFieldsPool111111111111111111111111111111",
             "lp": {"lpLockedPct": 100.0}},
        ],
        "topHolders": [],
        "knownAccounts": {},
    }
    base.update(over)
    return base


class TestSingleSided(unittest.TestCase):
    def test_market_sides_parsing(self):
        data = parse_report(sides_report(), now_ts=NOW_TS)
        self.assertEqual(len(data.market_pubkeys), 4)
        self.assertEqual(data.single_sided_pools,
                         ["SingleSidedPool111111111111111111111111111"])
        self.assertEqual(data.near_single_sided_pools,
                         ["NearSinglePool1111111111111111111111111111"])

    def test_both_sides_pass(self):
        data = parse_report(sides_report(), now_ts=NOW_TS)
        v = evaluate(pool(), info(), now=NOW, rugcheck=data,
                     mint=mint_dict())
        self.assertEqual(statuses(v)["single_sided_pool"], PASS)

    def test_single_sided_fails(self):
        data = parse_report(sides_report(), now_ts=NOW_TS)
        v = evaluate(pool(address="SingleSidedPool111111111111111111111111111"),
                     info(), now=NOW, rugcheck=data, mint=mint_dict())
        self.assertEqual(statuses(v)["single_sided_pool"], FAIL)
        self.assertIn("LIBRA", reasons(v)["single_sided_pool"])

    def test_near_single_sided_fails_proposal(self):
        data = parse_report(sides_report(), now_ts=NOW_TS)
        v = evaluate(pool(address="NearSinglePool1111111111111111111111111111"),
                     info(), now=NOW, rugcheck=data, mint=mint_dict())
        self.assertEqual(statuses(v)["single_sided_pool"], FAIL)
        self.assertIn("PROPOSAL", reasons(v)["single_sided_pool"])

    def test_pool_not_in_markets_unknown(self):
        data = parse_report(sides_report(), now_ts=NOW_TS)
        v = evaluate(pool(address="OtherPool1111111111111111111111111111111"),
                     info(), now=NOW, rugcheck=data, mint=mint_dict())
        self.assertEqual(statuses(v)["single_sided_pool"], UNKNOWN)

    def test_no_rugcheck_unknown(self):
        v = evaluate(pool(), info(), now=NOW, mint=mint_dict())
        self.assertEqual(statuses(v)["single_sided_pool"], UNKNOWN)


# ----------------------------------------------------------------------
# lp_lock_permissions: cliff parsing + rule
# ----------------------------------------------------------------------

def cliff_report(lockers):
    return {
        "mint": "TokenAddr111111111111111111111111111111111",
        "token": {"supply": 1_000_000_000_000, "decimals": 6},
        "markets": [
            {"pubkey": POOL_ADDR,
             "lp": {"lpLockedPct": 100.0, "lpLockedUSD": 10000.0,
                    "baseUSD": 6000.0, "quoteUSD": 4000.0,
                    "lpTotalSupply": 100.0, "lpCurrentSupply": 100.0}},
        ],
        "lockers": lockers,
        "topHolders": [],
        "knownAccounts": {},
    }


class TestLockPermissions(unittest.TestCase):
    def test_cliff_parsing_concentrated(self):
        rep = cliff_report({
            "L1": {"type": "jupiter_locker", "usdcLocked": 8000.0,
                   "unlockDate": int(NOW_TS + 100 * 86400)},
            "L2": {"type": "streamflow", "usdcLocked": 2000.0,
                   "unlockDate": int(NOW_TS + 200 * 86400)},
        })
        data = parse_report(rep, now_ts=NOW_TS)
        self.assertAlmostEqual(data.cliff_share_pct, 80.0)
        self.assertEqual(data.cliff_unlock_ts, int(NOW_TS + 100 * 86400))
        self.assertEqual(data.locker_types, ["jupiter_locker", "streamflow"])
        self.assertAlmostEqual(data.total_locker_usd, 10000.0)

    def test_cliff_warns(self):
        rep = cliff_report({
            "L1": {"type": "jupiter_locker", "usdcLocked": 8000.0,
                   "unlockDate": int(NOW_TS + 100 * 86400)},
            "L2": {"type": "streamflow", "usdcLocked": 2000.0,
                   "unlockDate": int(NOW_TS + 200 * 86400)},
        })
        data = parse_report(rep, now_ts=NOW_TS)
        v = evaluate(pool(), info(), now=NOW, rugcheck=data,
                     mint=mint_dict())
        self.assertEqual(statuses(v)["lp_lock_permissions"], WARN)
        self.assertIn("not published", reasons(v)["lp_lock_permissions"])

    def test_spread_lockers_unknown_permissions(self):
        rep = cliff_report({
            "L1": {"type": "jupiter_locker", "usdcLocked": 4000.0,
                   "unlockDate": int(NOW_TS + 100 * 86400)},
            "L2": {"type": "streamflow", "usdcLocked": 3000.0,
                   "unlockDate": int(NOW_TS + 200 * 86400)},
            "L3": {"type": "raydium_locker", "usdcLocked": 3000.0,
                   "unlockDate": int(NOW_TS + 300 * 86400)},
        })
        data = parse_report(rep, now_ts=NOW_TS)
        self.assertAlmostEqual(data.cliff_share_pct, 40.0)
        v = evaluate(pool(), info(), now=NOW, rugcheck=data,
                     mint=mint_dict())
        self.assertEqual(statuses(v)["lp_lock_permissions"], UNKNOWN)
        self.assertIn("cannot be verified", reasons(v)["lp_lock_permissions"])

    def test_burned_passes(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc_dict(),
                     mint=mint_dict())
        self.assertEqual(statuses(v)["lp_lock_permissions"], PASS)

    def test_no_lockers_no_burn_unknown(self):
        v = evaluate(pool(), info(), now=NOW,
                     rugcheck=rc_dict(burned_pct=0.0), mint=mint_dict())
        self.assertEqual(statuses(v)["lp_lock_permissions"], UNKNOWN)


# ----------------------------------------------------------------------
# pool_provenance
# ----------------------------------------------------------------------

class TestPoolProvenance(unittest.TestCase):
    def ev(self, rc, stage, dex="pumpswap"):
        return evaluate(pool(), info(), now=NOW, rugcheck=rc,
                        mint=mint_dict(), curve_stage=stage, dex_id=dex)

    def test_graduated_passes(self):
        v = self.ev(rc_dict(burned_pct=0.0, lp_locked_pct=95.0), "graduated")
        self.assertEqual(statuses(v)["pool_provenance"], PASS)

    def test_burned_passes_without_stage(self):
        v = self.ev(rc_dict(), None)
        self.assertEqual(statuses(v)["pool_provenance"], PASS)

    def test_on_curve_unknown(self):
        v = self.ev(rc_dict(burned_pct=0.0), "on_curve")
        self.assertEqual(statuses(v)["pool_provenance"], UNKNOWN)

    def test_manual_low_lock_warns(self):
        v = self.ev(rc_dict(burned_pct=0.0, lp_locked_pct=22.0),
                    "not_pumpfun", dex="raydium")
        self.assertEqual(statuses(v)["pool_provenance"], WARN)
        self.assertIn("manual-pool", reasons(v)["pool_provenance"])

    def test_not_pumpfun_high_lock_unknown(self):
        v = self.ev(rc_dict(burned_pct=0.0, lp_locked_pct=95.0),
                    "not_pumpfun")
        self.assertEqual(statuses(v)["pool_provenance"], UNKNOWN)

    def test_no_stage_no_burn_unknown(self):
        v = self.ev(rc_dict(burned_pct=0.0, lp_locked_pct=95.0), None)
        self.assertEqual(statuses(v)["pool_provenance"], UNKNOWN)

    def test_other_launchpad_low_lock_warns_named(self):
        v = evaluate(pool(), info(), now=NOW,
                     rugcheck=rc_dict(burned_pct=0.0, lp_locked_pct=22.0),
                     mint=mint_dict(), curve_stage="not_pumpfun",
                     dex_id="raydium",
                     jupiter={"launchpad": "letsbonk.fun"})
        self.assertEqual(statuses(v)["pool_provenance"], WARN)
        self.assertIn("letsbonk.fun launch",
                      reasons(v)["pool_provenance"])

    def test_other_launchpad_high_lock_unknown_named(self):
        v = evaluate(pool(), info(), now=NOW,
                     rugcheck=rc_dict(burned_pct=0.0, lp_locked_pct=95.0),
                     mint=mint_dict(), curve_stage="not_pumpfun",
                     jupiter={"launchpad": "raydium-launchlab"})
        self.assertEqual(statuses(v)["pool_provenance"], UNKNOWN)
        self.assertIn("launched on raydium-launchlab",
                      reasons(v)["pool_provenance"])

    def test_other_launchpad_graduated_passes(self):
        v = evaluate(pool(), info(), now=NOW,
                     rugcheck=rc_dict(burned_pct=0.0, lp_locked_pct=22.0),
                     mint=mint_dict(), curve_stage="not_pumpfun",
                     jupiter={"launchpad": "met-dbc",
                              "graduated_pool": "Pool111"})
        self.assertEqual(statuses(v)["pool_provenance"], PASS)


# ----------------------------------------------------------------------
# token2022_latent_authority
# ----------------------------------------------------------------------

def jsonparsed_account(extensions, owner=TOKEN_2022_PROGRAM):
    return {
        "owner": owner,
        "data": {"parsed": {"type": "mint", "info": {
            "decimals": 6, "extensions": extensions}}},
    }


class TestLatentAuthority(unittest.TestCase):
    def ev(self, mint):
        return evaluate(pool(), info(), now=NOW, rugcheck=rc_dict(),
                        mint=mint)

    def test_spl_passes(self):
        v = self.ev(mint_dict())
        self.assertEqual(statuses(v)["token2022_latent_authority"], PASS)

    def test_missing_mint_unknown(self):
        v = evaluate(pool(), info(), now=NOW, rugcheck=rc_dict())
        self.assertEqual(statuses(v)["token2022_latent_authority"], UNKNOWN)

    def test_latent_hook_warns(self):
        v = self.ev(mint_dict(
            program="token-2022", extensions=["transferHook"],
            transfer_hook_authority=SOME_PUBKEY))
        self.assertEqual(statuses(v)["token2022_latent_authority"], WARN)
        self.assertIn("null programId",
                      reasons(v)["token2022_latent_authority"])
        # Active-state rule does not fail: hook program is null.
        self.assertEqual(statuses(v)["token2022_extensions"], PASS)

    def test_latent_fee_warns(self):
        v = self.ev(mint_dict(
            program="token-2022", extensions=["transferFeeConfig"],
            transfer_fee_bps=0, transfer_fee_authority=SOME_PUBKEY))
        self.assertEqual(statuses(v)["token2022_latent_authority"], WARN)
        self.assertIn("0 bps", reasons(v)["token2022_latent_authority"])

    def test_active_hook_not_latent(self):
        v = self.ev(mint_dict(
            program="token-2022", extensions=["transferHook"],
            transfer_hook_program=SOME_PUBKEY,
            transfer_hook_authority=SOME_PUBKEY))
        self.assertEqual(statuses(v)["token2022_latent_authority"], PASS)
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)

    def test_active_fee_not_latent(self):
        v = self.ev(mint_dict(
            program="token-2022", extensions=["transferFeeConfig"],
            transfer_fee_bps=250, transfer_fee_authority=SOME_PUBKEY))
        self.assertEqual(statuses(v)["token2022_latent_authority"], PASS)
        self.assertEqual(statuses(v)["token2022_extensions"], WARN)

    def test_no_authority_no_latent(self):
        v = self.ev(mint_dict(
            program="token-2022",
            extensions=["transferHook", "transferFeeConfig"],
            transfer_fee_bps=0))
        self.assertEqual(statuses(v)["token2022_latent_authority"], PASS)

    def test_pyusd_like_jsonparsed(self):
        # Mirrors live PYUSD: hook programId null + authority set;
        # fee 0 bps + authority set; permanent delegate also present.
        acct = jsonparsed_account([
            {"extension": "permanentDelegate",
             "state": {"delegate": SOME_PUBKEY}},
            {"extension": "transferHook", "state": {
                "authority": SOME_PUBKEY, "programId": None}},
            {"extension": "transferFeeConfig", "state": {
                "olderTransferFee": {"transferFeeBasisPoints": 0},
                "newerTransferFee": {"transferFeeBasisPoints": 0},
                "transferFeeConfigAuthority": SOME_PUBKEY}},
        ])
        data = parse_mint_jsonparsed("MintX", acct)
        self.assertIsNone(data.transfer_hook_program)
        self.assertEqual(data.transfer_hook_authority, SOME_PUBKEY)
        self.assertEqual(data.transfer_fee_bps, 0)
        v = self.ev(data)
        self.assertEqual(statuses(v)["token2022_latent_authority"], WARN)
        self.assertEqual(statuses(v)["token2022_extensions"], FAIL)

    def test_latent_hook_tlv(self):
        # TransferHook TLV: authority(32) + programId(32, zero = unset).
        authority = bytes(range(1, 33))
        buf = bytearray(82)
        buf.append(1)
        buf += struct.pack("<HH", 14, 64) + authority + bytes(32)
        buf += struct.pack("<HH", 0, 0)
        acct = {"owner": TOKEN_2022_PROGRAM,
                "data": [base64.b64encode(bytes(buf)).decode(), "base64"]}
        data = parse_mint_base64("MintX", acct)
        self.assertIn("transferHook", data.extensions)
        self.assertIsNone(data.transfer_hook_program)
        self.assertIsNotNone(data.transfer_hook_authority)
        v = self.ev(data)
        self.assertEqual(statuses(v)["token2022_latent_authority"], WARN)


# ----------------------------------------------------------------------
# Memo rendering with round-2 figures
# ----------------------------------------------------------------------

class TestMemoGap2Figures(unittest.TestCase):
    def test_memo_renders_new_rows_and_sources(self):
        entry = {
            "token": "TokenAddr111111111111111111111111111111111",
            "symbol": "TEST", "pool_name": "TEST / SOL",
            "pool_address": POOL_ADDR,
            "verdict": "warn", "reserve_in_usd": "50000",
            "pool_created_at": "2026-12-03T00:00:00Z",
            "price_usd": "0.001", "fdv_usd": "1000000",
            "volume_usd": {"h24": "3000000"}, "gt_score": 80,
            "curve_stage": "not_pumpfun", "dex_id": "raydium",
            "rugcheck": {"lp_locked_pct": 95.0, "burned_pct": 0.0,
                         "top10_ex_pool_pct": 9.2, "top10_raw_pct": 9.2,
                         "insider_total_pct": 5.0,
                         "metadata_mutable": False,
                         "cliff_share_pct": 80.0},
            "mint": {"program": "token-2022",
                     "extensions": ["transferHook"]},
            "sources": {"pools": "geckoterminal",
                        "token_info": "geckoterminal",
                        "lp_locked": "rugcheck",
                        "lp_lock_quality": "rugcheck-lockers",
                        "top10": "rugcheck-ex-pool",
                        "insider": "rugcheck-insiders",
                        "token2022": "solana-rpc-mint",
                        "metadata": "rugcheck-tokenmeta",
                        "curve_stage": "solana-rpc-pumpfun",
                        "wash": "geckoterminal",
                        "single_sided": "rugcheck-markets",
                        "lock_permissions": "rugcheck-lockers",
                        "provenance": "solana-rpc-pumpfun",
                        "latent_authority": "solana-rpc-mint"},
            "rules": [
                {"rule": "wash_proxy", "status": "warn",
                 "reason": "24h volume/liquidity 60x"},
                {"rule": "single_sided_pool", "status": "pass",
                 "reason": "both pool sides hold reserves"},
                {"rule": "lp_lock_permissions", "status": "warn",
                 "reason": "80% cliff"},
                {"rule": "pool_provenance", "status": "unknown",
                 "reason": "provenance unverifiable"},
                {"rule": "token2022_latent_authority", "status": "warn",
                 "reason": "latent hook authority"},
            ],
        }
        md = render_memo(entry, now=NOW)
        self.assertIn("| Volume/liquidity 24h | 60.0x | GeckoTerminal |", md)
        self.assertIn("| Lock cliff share | 80.0% | RugCheck (lockers) |", md)
        self.assertIn("| wash_proxy | warn | 24h volume/liquidity 60x | "
                      "This compares trading volume to the money in the pool. "
                      "Volume many times larger than the pool usually means "
                      "the same money is being traded back and forth to fake "
                      "activity. | GeckoTerminal |", md)
        self.assertIn("| single_sided_pool | pass | both pool sides hold reserves | "
                      "A healthy pool holds both the token and the money to "
                      "trade against it. If one side is empty, the pool is a "
                      "shell that can be used to fake a price or trap buyers. "
                      "| RugCheck (markets) |", md)
        self.assertIn("Solana RPC (pump.fun BondingCurve)", md)


if __name__ == "__main__":
    unittest.main()
