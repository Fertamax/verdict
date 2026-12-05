"""Offline tests for sampled wash churn (spike 2026-12-05).

Covers GeckoTerminal trades parsing, churn math (pure wash,
one-way flow, slow round trip, unequal amounts, sell-first order),
rule bands + small-sample gates, memo rendering. No network.
Live evidence for the endpoint and the calibration numbers is in
wash-churn-spike-2026-12-05.md.
"""

import unittest
from datetime import datetime, timedelta, timezone

from tailscout.memo import render_memo
from tailscout.rules import FAIL, PASS, UNKNOWN, WARN, evaluate
from tailscout.trades_client import (
    ChurnData, Trade, compute_churn, parse_trades)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
POOL_ADDR = "PoolAddr1111111111111111111111111111111111"
W1 = "Wallet1111111111111111111111111111111111111"
W2 = "Wallet2222222222222222222222222222222222222"


def pool(**over):
    base = {
        "address": POOL_ADDR,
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


def trade(wallet, kind, vol, minutes_ago, anomalous=False):
    return Trade(wallet=wallet, kind=kind, volume_usd=vol,
                 timestamp=NOW - timedelta(minutes=minutes_ago),
                 anomalous=anomalous)


# ----------------------------------------------------------------------
# Parsing
# ----------------------------------------------------------------------

class TestParseTrades(unittest.TestCase):
    def payload(self):
        return {"data": [
            {"type": "trade", "id": "solana_1_x",
             "attributes": {
                 "tx_hash": "TxHash111",
                 "tx_from_address": W1,
                 "kind": "buy",
                 "from_token_address": "So111",
                 "to_token_address": "Tok111",
                 "volume_in_usd": "12.5",
                 "block_timestamp": "2026-12-05T11:59:00Z",
                 "is_anomalous": False}},
            {"type": "trade", "id": "solana_2_y",
             "attributes": {
                 "tx_hash": "TxHash222",
                 "tx_from_address": W2,
                 "kind": "sell",
                 "volume_in_usd": "3.25",
                 "block_timestamp": "2026-12-05T11:58:00Z",
                 "is_anomalous": True}},
        ]}

    def test_parses_fields(self):
        trades = parse_trades(self.payload())
        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0].wallet, W1)
        self.assertEqual(trades[0].kind, "buy")
        self.assertAlmostEqual(trades[0].volume_usd, 12.5)
        self.assertEqual(trades[0].tx_hash, "TxHash111")
        self.assertFalse(trades[0].anomalous)
        self.assertTrue(trades[1].anomalous)

    def test_bad_payloads_empty(self):
        self.assertEqual(parse_trades(None), [])
        self.assertEqual(parse_trades({}), [])
        self.assertEqual(parse_trades({"data": "nope"}), [])
        self.assertEqual(parse_trades({"data": [42, None]}), [])

    def test_missing_fields_stay_none(self):
        trades = parse_trades({"data": [{"attributes": {}}]})
        self.assertEqual(len(trades), 1)
        self.assertIsNone(trades[0].wallet)
        self.assertIsNone(trades[0].kind)
        self.assertIsNone(trades[0].volume_usd)
        self.assertIsNone(trades[0].timestamp)


# ----------------------------------------------------------------------
# Churn math
# ----------------------------------------------------------------------

class TestComputeChurn(unittest.TestCase):
    def test_pure_wash_is_100pct_rapid(self):
        # One wallet alternating buy/sell $100 every 2 minutes.
        trades = []
        for i in range(10):
            trades.append(trade(W1, "buy", 100.0, 20 - 2 * i))
            trades.append(trade(W1, "sell", 100.0, 19 - 2 * i))
        c = compute_churn(POOL_ADDR, trades)
        self.assertEqual(c.sample_n, 20)
        self.assertEqual(c.unique_wallets, 1)
        self.assertAlmostEqual(c.both_sides_share_pct, 100.0)
        self.assertAlmostEqual(c.matched_share_pct, 100.0)
        self.assertAlmostEqual(c.rapid_share_pct, 100.0)
        self.assertAlmostEqual(c.top_wallet_share_pct, 100.0)

    def test_one_way_flow_is_zero(self):
        trades = [trade(f"Wallet{i:04d}", "buy", 10.0, 30 - i)
                  for i in range(10)]
        trades += [trade(f"Wallet{100 + i:04d}", "sell", 10.0, 30 - i)
                   for i in range(10)]
        c = compute_churn(POOL_ADDR, trades)
        self.assertAlmostEqual(c.both_sides_share_pct, 0.0)
        self.assertAlmostEqual(c.matched_share_pct, 0.0)
        self.assertAlmostEqual(c.rapid_share_pct, 0.0)

    def test_slow_round_trip_matches_but_not_rapid(self):
        trades = [trade(W1, "buy", 100.0, 180),
                  trade(W1, "sell", 100.0, 60),  # 2h later
                  trade(W2, "buy", 100.0, 30)]
        c = compute_churn(POOL_ADDR, trades)
        # total 300; matched = 200/300; rapid window 5 min -> 0.
        self.assertAlmostEqual(c.matched_share_pct, 200.0 / 300.0 * 100)
        self.assertAlmostEqual(c.rapid_share_pct, 0.0)
        self.assertAlmostEqual(c.window_span_min, 150.0)

    def test_unequal_amounts_match_min_side(self):
        trades = [trade(W1, "buy", 100.0, 5),
                  trade(W1, "sell", 40.0, 3),
                  trade(W2, "buy", 60.0, 4)]
        c = compute_churn(POOL_ADDR, trades)
        # total 200; rapid matched = 2*40 = 80 -> 40%.
        self.assertAlmostEqual(c.rapid_share_pct, 40.0)
        self.assertAlmostEqual(c.matched_share_pct, 40.0)

    def test_sell_first_order_counts(self):
        trades = [trade(W1, "sell", 100.0, 5),
                  trade(W1, "buy", 100.0, 3),
                  trade(W2, "buy", 100.0, 4)]
        c = compute_churn(POOL_ADDR, trades)
        self.assertAlmostEqual(c.rapid_share_pct, 200.0 / 300.0 * 100)

    def test_unusable_trades_excluded(self):
        trades = [trade(W1, "buy", 100.0, 5),
                  Trade(wallet=None, kind="buy", volume_usd=50.0,
                        timestamp=NOW),
                  Trade(wallet=W1, kind=None, volume_usd=50.0,
                        timestamp=NOW),
                  Trade(wallet=W1, kind="sell", volume_usd=None,
                        timestamp=NOW)]
        c = compute_churn(POOL_ADDR, trades)
        self.assertEqual(c.sample_n, 1)
        self.assertAlmostEqual(c.total_volume_usd, 100.0)

    def test_empty_sample(self):
        c = compute_churn(POOL_ADDR, [])
        self.assertEqual(c.sample_n, 0)
        self.assertIsNone(c.rapid_share_pct)
        self.assertIsNone(c.window_span_min)

    def test_anomalous_counted(self):
        trades = [trade(W1, "buy", 10.0, 5, anomalous=True),
                  trade(W2, "sell", 10.0, 4)]
        c = compute_churn(POOL_ADDR, trades)
        self.assertEqual(c.anomalous_count, 1)


# ----------------------------------------------------------------------
# Rule bands + gates
# ----------------------------------------------------------------------

def churn_dict(**over):
    base = {
        "sample_n": 300, "unique_wallets": 100,
        "total_volume_usd": 5000.0, "window_span_min": 36.0,
        "both_sides_share_pct": 79.5, "matched_share_pct": 45.0,
        "rapid_share_pct": 23.9, "rapid_window_min": 5.0,
    }
    base.update(over)
    return base


class TestWashChurnRule(unittest.TestCase):
    def ev(self, trades):
        return evaluate(pool(), info(), now=NOW, trades=trades)

    def test_bonk_like_sample_passes(self):
        v = self.ev(churn_dict())
        self.assertEqual(statuses(v)["wash_churn"], PASS)
        reason = reasons(v)["wash_churn"]
        self.assertIn("sampled", reason)
        self.assertIn("fee payer", reason)
        self.assertIn("23.9%", reason)

    def test_warn_band(self):
        v = self.ev(churn_dict(rapid_share_pct=45.0))
        self.assertEqual(statuses(v)["wash_churn"], WARN)
        self.assertIn("PROPOSAL", reasons(v)["wash_churn"])

    def test_fail_band(self):
        v = self.ev(churn_dict(rapid_share_pct=85.0))
        self.assertEqual(statuses(v)["wash_churn"], FAIL)
        self.assertIn("PROPOSAL", reasons(v)["wash_churn"])

    def test_boundaries(self):
        self.assertEqual(
            statuses(self.ev(churn_dict(rapid_share_pct=35.0)))["wash_churn"],
            PASS)
        self.assertEqual(
            statuses(self.ev(churn_dict(rapid_share_pct=35.1)))["wash_churn"],
            WARN)
        self.assertEqual(
            statuses(self.ev(churn_dict(rapid_share_pct=65.0)))["wash_churn"],
            WARN)
        self.assertEqual(
            statuses(self.ev(churn_dict(rapid_share_pct=65.1)))["wash_churn"],
            FAIL)

    def test_not_fetched_unknown(self):
        v = evaluate(pool(), info(), now=NOW)
        self.assertEqual(statuses(v)["wash_churn"], UNKNOWN)
        self.assertIn("not fetched", reasons(v)["wash_churn"])

    def test_too_few_trades_unknown(self):
        v = self.ev(churn_dict(sample_n=2, unique_wallets=1,
                               total_volume_usd=5.39))
        self.assertEqual(statuses(v)["wash_churn"], UNKNOWN)
        self.assertIn("sample is too small", reasons(v)["wash_churn"])

    def test_too_few_wallets_unknown(self):
        v = self.ev(churn_dict(unique_wallets=4))
        self.assertEqual(statuses(v)["wash_churn"], UNKNOWN)

    def test_too_little_volume_unknown(self):
        v = self.ev(churn_dict(total_volume_usd=49.0))
        self.assertEqual(statuses(v)["wash_churn"], UNKNOWN)

    def test_accepts_churndata_object(self):
        data = ChurnData(pool_address=POOL_ADDR, sample_n=300,
                         unique_wallets=100, total_volume_usd=5000.0,
                         window_span_min=36.0, both_sides_share_pct=75.0,
                         matched_share_pct=45.0, rapid_share_pct=23.9)
        v = self.ev(data)
        self.assertEqual(statuses(v)["wash_churn"], PASS)

    def test_matched_share_never_gates(self):
        # High matched share with low rapid share still passes:
        # arbitrage bots match round trips slowly on healthy pools.
        v = self.ev(churn_dict(matched_share_pct=95.0,
                               both_sides_share_pct=99.0,
                               rapid_share_pct=5.0))
        self.assertEqual(statuses(v)["wash_churn"], PASS)


# ----------------------------------------------------------------------
# Memo rendering
# ----------------------------------------------------------------------

class TestMemoWashChurn(unittest.TestCase):
    def test_memo_rows_and_source(self):
        entry = {
            "token": "TokenAddr111111111111111111111111111111111",
            "symbol": "TEST", "pool_name": "TEST / SOL",
            "pool_address": POOL_ADDR,
            "verdict": "warn", "reserve_in_usd": "50000",
            "pool_created_at": "2026-12-03T00:00:00Z",
            "price_usd": "0.001", "fdv_usd": "1000000",
            "volume_usd": {"h24": "5000"}, "gt_score": 80,
            "curve_stage": "not_pumpfun", "dex_id": "orca",
            "trades": {"rapid_share_pct": 23.9, "sample_n": 300},
            "sources": {"pools": "geckoterminal",
                        "token_info": "geckoterminal",
                        "wash": "geckoterminal",
                        "wash_churn": "geckoterminal-trades"},
            "rules": [
                {"rule": "wash_churn", "status": "pass",
                 "reason": "sampled rapid churn 23.9%"},
            ],
        }
        md = render_memo(entry, now=NOW)
        self.assertIn(
            "| Sampled wash churn | 23.9% rapid round trips (sampled) | "
            "GeckoTerminal (sampled trades) |", md)
        self.assertIn("| wash_churn | pass | sampled rapid churn 23.9% |", md)
        self.assertIn("GeckoTerminal (sampled trades)", md)


if __name__ == "__main__":
    unittest.main()
