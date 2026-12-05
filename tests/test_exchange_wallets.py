"""Offline tests for tailscout.exchange_wallets + cohort wiring (WS3)."""

import unittest

from tailscout.exchange_wallets import (
    EXCHANGE_WALLETS, exchange_label, is_exchange_wallet,
)
from tailscout.holders_client import from_rpc, from_rugcheck
from tailscout.rugcheck_client import RugCheckData, parse_report

BINANCE = "5tzFkiKscXHK5ZXCGbXZxdw7gTjjD1mBwuoFbhUvuAi9"
KRAKEN = "6LY1JzAFVZsP2a2xKrtU6znQMQ5h4i7tocWdgrkZzkzF"
PLAIN = "Plain111111111111111111111111111111111111"


class TestCuratedList(unittest.TestCase):
    def test_known_entries(self):
        self.assertTrue(is_exchange_wallet(BINANCE))
        self.assertTrue(is_exchange_wallet(KRAKEN))
        self.assertEqual(exchange_label(BINANCE),
                         "Binance hot wallet (curated public list)")
        self.assertEqual(exchange_label(KRAKEN),
                         "Kraken hot wallet (curated public list)")

    def test_unknown_and_bad_inputs(self):
        self.assertFalse(is_exchange_wallet(PLAIN))
        self.assertFalse(is_exchange_wallet(None))
        self.assertFalse(is_exchange_wallet(""))
        self.assertIsNone(exchange_label(PLAIN))
        self.assertIsNone(exchange_label(None))

    def test_every_entry_has_exchange_and_name(self):
        for addr, (exchange, name) in EXCHANGE_WALLETS.items():
            self.assertTrue(exchange)
            self.assertTrue(name)
            self.assertGreaterEqual(len(addr), 32)


class TestHoldersCohortWiring(unittest.TestCase):
    def _rc(self, known=None):
        return RugCheckData(
            mint="Mint111",
            top_holders=[
                {"address": "AcctExch", "owner": BINANCE,
                 "pct": 30.0, "insider": False},
                {"address": "AcctPlain", "owner": PLAIN,
                 "pct": 20.0, "insider": False},
            ],
            known_accounts=known or {},
            market_pubkeys=[],
        )

    def test_curated_owner_is_exchange_cohort(self):
        data = from_rugcheck(self._rc())
        self.assertEqual(data.holders[0]["cohort"], "exchange")
        self.assertEqual(
            data.holders[0]["label"],
            "Binance hot wallet (curated public list)")
        self.assertEqual(data.holders[1]["cohort"], "unlabeled")
        d = data.to_dict()
        self.assertEqual(d["top10_cohorts"],
                         {"exchange": 30.0, "unlabeled": 20.0})
        # Exchange custody is infrastructure: excluded ex-infra.
        self.assertAlmostEqual(d["top10_ex_infra_pct"], 20.0)

    def test_rugcheck_type_tag_wins_over_curated(self):
        rc = self._rc(known={BINANCE: {"name": "", "type": "AMM"}})
        data = from_rugcheck(rc)
        self.assertEqual(data.holders[0]["cohort"], "pool_lp")

    def test_curated_wins_over_name_only_tag(self):
        rc = self._rc(known={BINANCE: {"name": "Some Name", "type": ""}})
        data = from_rugcheck(rc)
        self.assertEqual(data.holders[0]["cohort"], "exchange")
        # The RugCheck name still wins for the display label.
        self.assertEqual(data.holders[0]["label"], "Some Name")


class TestRpcPathLabels(unittest.TestCase):
    def test_curated_owner_labeled_others_unknown(self):
        largest = [{"address": "AcctA", "uiAmount": 300.0},
                   {"address": "AcctB", "uiAmount": 100.0}]
        owners = {"AcctA": KRAKEN, "AcctB": PLAIN}
        data = from_rpc("Mint111", largest, owners, supply_ui=1000.0)
        self.assertEqual(data.holders[0]["cohort"], "exchange")
        self.assertEqual(
            data.holders[0]["label"],
            "Kraken hot wallet (curated public list)")
        self.assertIsNone(data.holders[1]["cohort"])
        self.assertIsNone(data.holders[1]["label"])

    def test_partial_tagging_keeps_cohort_split_unknown(self):
        largest = [{"address": "AcctA", "uiAmount": 300.0},
                   {"address": "AcctB", "uiAmount": 100.0}]
        owners = {"AcctA": KRAKEN, "AcctB": PLAIN}
        d = from_rpc("Mint111", largest, owners,
                     supply_ui=1000.0).to_dict()
        # One untagged holder: no honest ex-infra figure.
        self.assertIsNone(d["top10_cohorts"])
        self.assertIsNone(d["top10_ex_infra_pct"])
        self.assertAlmostEqual(d["top10_pct"], 40.0)


class TestRugCheckParseCohorts(unittest.TestCase):
    def test_curated_owner_counts_as_exchange(self):
        report = {
            "mint": "Mint111",
            "topHolders": [
                {"address": "AcctExch", "owner": BINANCE,
                 "pct": 25.0, "insider": False},
                {"address": "AcctPlain", "owner": PLAIN,
                 "pct": 15.0, "insider": False},
            ],
            "knownAccounts": {},
            "markets": [],
        }
        data = parse_report(report)
        self.assertEqual(data.top10_cohorts,
                         {"exchange": 25.0, "unlabeled": 15.0})
        self.assertAlmostEqual(data.top10_ex_infra_pct, 15.0)
        self.assertAlmostEqual(data.top10_labeled_pct, 25.0)
        # Banding inputs are unchanged by curated labels.
        self.assertAlmostEqual(data.top10_ex_pool_pct, 40.0)


if __name__ == "__main__":
    unittest.main()
