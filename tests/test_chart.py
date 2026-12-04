"""Tests for tailscout.chart_client OHLCV parsing (no network)."""

import unittest

from tailscout.chart_client import parse_ohlcv


def payload(rows):
    return {"data": {"attributes": {"ohlcv_list": rows}}}


class ParseOhlcvTests(unittest.TestCase):
    def test_newest_first_input_becomes_oldest_first(self):
        rows = [
            [2000, 2.0, 3.0, 1.5, 2.5, 10.0],
            [1000, 1.0, 2.0, 0.5, 1.5, 5.0],
        ]
        candles = parse_ohlcv(payload(rows))
        self.assertEqual([c["time"] for c in candles], [1000, 2000])
        self.assertEqual(candles[0]["open"], 1.0)
        self.assertEqual(candles[1]["close"], 2.5)
        self.assertEqual(candles[1]["volume"], 10.0)

    def test_duplicate_timestamps_collapse(self):
        rows = [
            [1000, 1.0, 2.0, 0.5, 1.5, 5.0],
            [1000, 9.0, 9.0, 9.0, 9.0, 9.0],
        ]
        candles = parse_ohlcv(payload(rows))
        self.assertEqual(len(candles), 1)

    def test_malformed_rows_skipped(self):
        rows = [
            [1000, 1.0, 2.0, 0.5, 1.5, 5.0],
            ["bad", 1.0, 2.0, 0.5, 1.5, 5.0],
            [2000, 1.0, 2.0],
            [0, 1.0, 2.0, 0.5, 1.5, 5.0],
            None,
        ]
        candles = parse_ohlcv(payload(rows))
        self.assertEqual([c["time"] for c in candles], [1000])

    def test_empty_and_missing_payloads(self):
        self.assertEqual(parse_ohlcv({}), [])
        self.assertEqual(parse_ohlcv(payload([])), [])
        self.assertEqual(parse_ohlcv(None), [])


if __name__ == "__main__":
    unittest.main()
