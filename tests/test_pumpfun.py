"""Offline tests for tailscout.pumpfun_client + memo curve caveats.

Known-answer pair verified live 2026-12-04: mint
82acEAEM7F5QA5NiLWb72zYDxPC4D9gVP7tW1TGWpump derives curve
FSudWqWRpnwgvX8BM4r6y4Z7Gkzv6mSDenZfki55rEUJ, which on-chain is a
pump-program-owned BondingCurve (supply 1e15, complete=false).
BONK's derived PDA HYdTodMngpgXxJAMxqiN5E8p1SMzTy24eNM2Y3yWpuj2
exists but is System-Program-owned (dust), hence not_pumpfun.
"""

import base64
import struct
import unittest
from datetime import datetime, timezone

from tailscout.memo import render_memo
from tailscout.pumpfun_client import (
    BONDING_CURVE_DISCRIMINATOR,
    EXPECTED_TOTAL_SUPPLY,
    GRADUATED,
    NOT_PUMPFUN,
    ON_CURVE,
    PUMP_PROGRAM_ID,
    UNKNOWN,
    b58decode,
    b58encode,
    bonding_curve_address,
    is_on_curve,
    parse_bonding_curve,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)

JESUS_MINT = "82acEAEM7F5QA5NiLWb72zYDxPC4D9gVP7tW1TGWpump"
JESUS_CURVE = "FSudWqWRpnwgvX8BM4r6y4Z7Gkzv6mSDenZfki55rEUJ"
BONK_MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
BONK_CURVE = "HYdTodMngpgXxJAMxqiN5E8p1SMzTy24eNM2Y3yWpuj2"


class TestBase58(unittest.TestCase):
    def test_roundtrip(self):
        for raw in (b"\x00" * 32, b"\x01\x02\x03", bytes(range(32))):
            self.assertEqual(b58decode(b58encode(raw)), raw)

    def test_system_program_is_32_zero_bytes(self):
        self.assertEqual(
            b58decode("11111111111111111111111111111111"), b"\x00" * 32)
        self.assertEqual(b58encode(b"\x00" * 32),
                         "11111111111111111111111111111111")

    def test_invalid_char_rejected(self):
        with self.assertRaises(ValueError):
            b58decode("0OIl")  # none of these are in the alphabet


class TestPdaDerivation(unittest.TestCase):
    def test_known_answer_on_curve_token(self):
        self.assertEqual(bonding_curve_address(JESUS_MINT), JESUS_CURVE)

    def test_known_answer_bonk(self):
        self.assertEqual(bonding_curve_address(BONK_MINT), BONK_CURVE)

    def test_derived_address_is_off_curve(self):
        self.assertFalse(is_on_curve(b58decode(JESUS_CURVE)))
        self.assertFalse(is_on_curve(b58decode(BONK_CURVE)))

    def test_ed25519_base_point_is_on_curve(self):
        # Compressed Edwards base point (y = 4/5, x even): 0x58 || 0x66*31.
        base_point = bytes([0x58]) + b"\x66" * 31
        self.assertTrue(is_on_curve(base_point))

    def test_bad_mint_rejected(self):
        with self.assertRaises(ValueError):
            bonding_curve_address("abc")  # decodes to <32 bytes
        with self.assertRaises(ValueError):
            bonding_curve_address("not!base58")


def account_bytes(complete: int, supply: int = EXPECTED_TOTAL_SUPPLY,
                  discriminator: bytes = BONDING_CURVE_DISCRIMINATOR,
                  creator: bool = True) -> bytes:
    raw = discriminator
    raw += struct.pack("<Q", 791_654_796_788_308)   # virtual_token_reserves
    raw += struct.pack("<Q", 823_789_472)           # virtual_sol_reserves
    raw += struct.pack("<Q", 511_754_796_788_308)   # real_token_reserves
    raw += struct.pack("<Q", 185_222_517)           # real_sol_reserves
    raw += struct.pack("<Q", supply)                # token_total_supply
    raw += bytes([complete])
    if creator:
        raw += b"\x07" * 32
    return raw


def rpc_value(raw: bytes, owner: str = PUMP_PROGRAM_ID) -> dict:
    return {"owner": owner, "lamports": 211220055,
            "data": [base64.b64encode(raw).decode(), "base64"]}


class TestParseBondingCurve(unittest.TestCase):
    def test_on_curve_flag(self):
        d = parse_bonding_curve(JESUS_MINT, JESUS_CURVE,
                                rpc_value(account_bytes(0)))
        self.assertEqual(d.stage, ON_CURVE)
        self.assertFalse(d.complete)
        self.assertTrue(d.layout_sane)
        self.assertEqual(d.virtual_token_reserves, 791_654_796_788_308)
        self.assertEqual(d.real_token_reserves, 511_754_796_788_308)
        self.assertEqual(d.token_total_supply, EXPECTED_TOTAL_SUPPLY)

    def test_graduated_flag(self):
        d = parse_bonding_curve(JESUS_MINT, JESUS_CURVE,
                                rpc_value(account_bytes(1)))
        self.assertEqual(d.stage, GRADUATED)
        self.assertTrue(d.complete)

    def test_legacy_49_byte_account(self):
        d = parse_bonding_curve(JESUS_MINT, JESUS_CURVE,
                                rpc_value(account_bytes(0, creator=False)))
        self.assertEqual(d.stage, ON_CURVE)

    def test_wrong_owner_is_not_pumpfun(self):
        d = parse_bonding_curve(
            BONK_MINT, BONK_CURVE,
            rpc_value(b"", owner="11111111111111111111111111111111"))
        self.assertEqual(d.stage, NOT_PUMPFUN)
        self.assertIn("not the pump.fun program", d.note)

    def test_wrong_discriminator_is_unknown(self):
        d = parse_bonding_curve(
            JESUS_MINT, JESUS_CURVE,
            rpc_value(account_bytes(0, discriminator=b"\x00" * 8)))
        self.assertEqual(d.stage, UNKNOWN)
        self.assertIn("discriminator", d.note)

    def test_wrong_supply_is_unknown(self):
        d = parse_bonding_curve(JESUS_MINT, JESUS_CURVE,
                                rpc_value(account_bytes(1, supply=999)))
        self.assertEqual(d.stage, UNKNOWN)
        self.assertFalse(d.layout_sane)

    def test_short_account_is_unknown(self):
        d = parse_bonding_curve(JESUS_MINT, JESUS_CURVE,
                                rpc_value(b"\x17\xb7\xf8"))
        self.assertEqual(d.stage, UNKNOWN)


def memo_entry(**over):
    base = {
        "token": JESUS_MINT,
        "verdict": "warn",
        "rules": [{"rule": "lp_locked", "status": "pass",
                   "reason": "LP locked 100.0% (>=90%; RugCheck)"}],
        "pool_name": "TEST / SOL",
        "pool_address": "PoolAddr1111111111111111111111111111111111",
        "reserve_in_usd": "5000",
        "pool_created_at": "2026-12-04T10:00:00Z",  # 2h before NOW
        "price_usd": "0.0001",
        "fdv_usd": "100000",
        "volume_usd": {"h24": "1000"},
        "gt_score": 50,
        "symbol": "TEST",
        "sources": {"pools": "geckoterminal", "token_info": "geckoterminal",
                    "lp_locked": "rugcheck", "top10": "rugcheck-ex-pool",
                    "curve_stage": "solana-rpc-pumpfun"},
        "rugcheck": {"lp_locked_pct": 100.0, "top10_raw_pct": 99.0,
                     "top10_ex_pool_pct": 0.7},
    }
    base.update(over)
    return base


class TestMemoCurveCaveat(unittest.TestCase):
    def test_on_curve_ground_truth_caveat(self):
        md = render_memo(memo_entry(curve_stage="on_curve"), now=NOW)
        self.assertIn("on curve (complete=false)", md)
        self.assertIn("Solana RPC (pump.fun BondingCurve)", md)
        self.assertIn("still on the pump.fun bonding curve", md)
        self.assertNotIn("Heuristic only", md)

    def test_graduated_no_curve_caveat(self):
        md = render_memo(memo_entry(curve_stage="graduated"), now=NOW)
        self.assertIn("graduated (complete=true)", md)
        self.assertNotIn("still on the pump.fun bonding curve", md)
        self.assertNotIn("Heuristic only", md)

    def test_not_pumpfun_no_heuristic(self):
        # Stage is known (not pump.fun): heuristic must not fire even
        # though the pool is young with LP 100%.
        md = render_memo(memo_entry(curve_stage="not_pumpfun"), now=NOW)
        self.assertIn("not a pump.fun token", md)
        self.assertNotIn("Heuristic only", md)
        self.assertNotIn("bonding curve, which RugCheck counts", md)

    def test_unknown_stage_falls_back_to_labeled_heuristic(self):
        md = render_memo(memo_entry(curve_stage="unknown"), now=NOW)
        self.assertIn("Heuristic only", md)
        self.assertIn("bonding curve", md)
        self.assertIn("uninformative until migration", md)

    def test_missing_stage_falls_back_to_labeled_heuristic(self):
        md = render_memo(memo_entry(), now=NOW)
        self.assertIn("Heuristic only", md)


if __name__ == "__main__":
    unittest.main()
