"""Offline tests for tailscout.holders_client + memo/web wiring."""

import unittest
from datetime import datetime, timezone
from pathlib import Path

from tailscout.holders_client import (
    HoldersClient, HoldersData, from_rpc, from_rugcheck, truncate_address,
)
from tailscout.memo import render_memo
from tailscout.rugcheck_client import RugCheckData

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parent.parent


def rc_fixture() -> RugCheckData:
    rc = RugCheckData(
        mint="Mint111",
        top_holders=[
            {"address": "PoolVault1111111111111111111111111111111",
             "owner": "PoolAuth11111111111111111111111111111111",
             "pct": 40.0, "insider": False},
            {"address": "LockAcct11111111111111111111111111111111",
             "owner": "Locker1111111111111111111111111111111111",
             "pct": 10.0, "insider": False},
            {"address": "WhaleAcct1111111111111111111111111111111",
             "owner": "Whale111111111111111111111111111111111111",
             "pct": 8.0, "insider": True},
            {"address": "PlainAcct1111111111111111111111111111111",
             "owner": "Plain111111111111111111111111111111111111",
             "pct": 2.0, "insider": False},
        ],
        known_accounts={
            "PoolAuth11111111111111111111111111111111":
                {"name": "Raydium AMM", "type": "AMM"},
            "Locker1111111111111111111111111111111111":
                {"name": "", "type": "LOCKER"},
        },
        market_pubkeys=["PoolPubkey111111111111111111111111111111"],
    )
    # total_holders is a round-4 RugCheckData field; set it as a plain
    # attribute so the fixture also works on trees without the field.
    rc.total_holders = 12345
    return rc


class TestFromRugCheck(unittest.TestCase):
    def test_labels_from_known_accounts_and_insider(self):
        data = from_rugcheck(rc_fixture())
        self.assertEqual(data.source, "rugcheck")
        self.assertEqual(data.total_holders, 12345)
        h = data.holders
        self.assertEqual([x["rank"] for x in h], [1, 2, 3, 4])
        self.assertEqual(h[0]["label"], "Raydium AMM")       # known name
        self.assertEqual(h[1]["label"], "Locker")            # type fallback
        self.assertIsNone(h[2]["label"])                     # no tag
        self.assertTrue(h[2]["insider"])                     # insider flag
        self.assertIsNone(h[3]["label"])                     # stays unlabeled
        self.assertFalse(h[3]["insider"])

    def test_market_pubkey_match_labels_pool(self):
        rc = rc_fixture()
        rc.top_holders = [{"address": "PoolPubkey111111111111111111111111111111",
                           "owner": "Someone11111111111111111111111111111111",
                           "pct": 5.0, "insider": False}]
        data = from_rugcheck(rc)
        self.assertEqual(data.holders[0]["label"], "Pool / LP account")

    def test_shares_top5_top10(self):
        d = from_rugcheck(rc_fixture()).to_dict()
        self.assertAlmostEqual(d["top5_pct"], 60.0)
        self.assertAlmostEqual(d["top10_pct"], 60.0)

    def test_empty_holders_note(self):
        data = from_rugcheck(RugCheckData(mint="M"))
        self.assertEqual(data.holders, [])
        self.assertIn("no holder list", data.note)


class TestFromRpc(unittest.TestCase):
    def test_pct_math_and_unknown_labels(self):
        largest = [
            {"address": "AcctA", "uiAmount": 250.0},
            {"address": "AcctB", "uiAmount": 50.0},
        ]
        owners = {"AcctA": "OwnerA", "AcctB": None}
        data = from_rpc("Mint111", largest, owners, supply_ui=1000.0)
        self.assertEqual(data.source, "solana-rpc")
        self.assertAlmostEqual(data.holders[0]["pct"], 25.0)
        self.assertEqual(data.holders[0]["owner"], "OwnerA")
        self.assertIsNone(data.holders[0]["label"])    # never invented
        self.assertIsNone(data.holders[0]["insider"])  # unknown, not False
        self.assertIsNone(data.holders[1]["owner"])

    def test_missing_supply_keeps_pct_unknown(self):
        data = from_rpc("Mint111", [{"address": "A", "uiAmount": 5.0}],
                        {}, supply_ui=None)
        self.assertIsNone(data.holders[0]["pct"])


class TestHoldersClient(unittest.TestCase):
    def test_rugcheck_path_skips_rpc_and_caches(self):
        client = HoldersClient()
        calls = []
        client._rpc = lambda m, p: calls.append(m) or {}
        first = client.get("Mint111", rugcheck=rc_fixture())
        second = client.get("Mint111", rugcheck=rc_fixture())
        self.assertIs(first, second)
        self.assertEqual(calls, [])  # RugCheck path: no RPC at all

    def test_rpc_fallback_builds_holders(self):
        client = HoldersClient()

        def fake_rpc(method, params):
            if method == "getTokenLargestAccounts":
                return {"value": [{"address": "AcctA", "uiAmount": 100.0}]}
            if method == "getTokenSupply":
                return {"value": {"uiAmount": 400.0}}
            if method == "getMultipleAccounts":
                return {"value": [{"data": {"parsed": {"info": {
                    "owner": "OwnerA"}}}}]}
            return {}

        client._rpc = fake_rpc
        data = client.get("Mint111", rugcheck=None)
        self.assertEqual(data.source, "solana-rpc")
        self.assertAlmostEqual(data.holders[0]["pct"], 25.0)
        self.assertEqual(data.holders[0]["owner"], "OwnerA")

    def test_all_sources_fail_returns_none(self):
        client = HoldersClient()
        client._rpc = lambda m, p: None
        self.assertIsNone(client.get("Mint111", rugcheck=None))


class TestTruncate(unittest.TestCase):
    def test_truncate(self):
        self.assertEqual(
            truncate_address("DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"),
            "DezX…B263")
        self.assertEqual(truncate_address("short"), "short")
        self.assertEqual(truncate_address(None), "unknown")


def memo_entry(**over):
    base = {
        "token": "MintAddr11111111111111111111111111111111111",
        "verdict": "warn",
        "rules": [{"rule": "mint_authority", "status": "pass",
                   "reason": "mint authority revoked"}],
        "pool_name": "TEST / SOL",
        "pool_address": "PoolAddr1111111111111111111111111111111111",
        "symbol": "TEST",
        "sources": {"pools": "geckoterminal", "holders": "rugcheck"},
        "rugcheck": {"top10_ex_pool_pct": 19.18},
        "holders": from_rugcheck(rc_fixture()).to_dict(),
    }
    base.update(over)
    return base


class TestMemoHolders(unittest.TestCase):
    def test_memo_holders_section_top5_and_concentration(self):
        md = render_memo(memo_entry(), now=NOW)
        self.assertIn("## Top holders", md)
        self.assertIn("Who holds this token. Big holders can move the price.", md)
        self.assertIn("Raydium AMM", md)
        self.assertIn("Insider (RugCheck)", md)
        self.assertIn("Top 5 listed holders control 60.0% of supply", md)
        self.assertIn("top-10 ex-pool 19.2%", md)
        self.assertIn("12,345 holders in total", md)
        self.assertIn("Source: RugCheck.", md)
        # truncated, never the full owner address in the table
        self.assertIn("Pool…1111", md)
        self.assertNotIn("PoolAuth11111111111111111111111111111111", md)

    def test_memo_holders_unavailable(self):
        md = render_memo(memo_entry(holders=None), now=NOW)
        self.assertIn("## Top holders", md)
        self.assertIn("Holder list unavailable", md)


class TestWebHolders(unittest.TestCase):
    def test_index_has_holders_section(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("holders-box", html)
        self.assertIn("Top holders", html)
        self.assertIn("Who holds this token. Big holders can move the price.", html)
        self.assertIn("holdersData", html)


if __name__ == "__main__":
    unittest.main()
