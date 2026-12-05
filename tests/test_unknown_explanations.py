"""Every UNKNOWN must carry a detailed plain-language explanation.

User requirement 2026-12-05: bare UNKNOWN labels look careless.
Each unknown reason must start with one of four categories
("not applicable", "not published by <source>", "insufficient
data", "source unavailable"), explain why the data is missing,
and state what would resolve it. The note must flag the result
as an open gap, not a pass.
"""
import unittest
from datetime import datetime, timezone

from tailscout.rules import UNKNOWN, evaluate

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)

CATEGORIES = ("not applicable", "not published by",
              "insufficient data", "source unavailable")


def unknowns(verdict):
    return [r for r in verdict.results if r.status == UNKNOWN]


class TestUnknownExplanations(unittest.TestCase):
    def assert_explained(self, verdict):
        for r in unknowns(verdict):
            self.assertTrue(
                r.reason.startswith(CATEGORIES),
                f"{r.rule}: reason lacks category: {r.reason!r}")
            self.assertIn("What would resolve this:", r.reason,
                          r.rule)
            self.assertGreater(len(r.reason), 80, r.rule)
            self.assertIn("open gap", r.note, r.rule)
            self.assertNotIn("\u2014", r.reason, r.rule)
            self.assertNotIn("\u2013", r.reason, r.rule)

    def test_empty_inputs_all_unknowns_explained(self):
        v = evaluate({}, {}, now=NOW)
        self.assertTrue(unknowns(v))
        self.assert_explained(v)

    def test_minimal_pool_all_unknowns_explained(self):
        v = evaluate(
            {"address": "Pool111", "reserve_in_usd": 5000},
            {"address": "Mint111"}, now=NOW)
        self.assertTrue(unknowns(v))
        self.assert_explained(v)

    def test_all_four_categories_reachable(self):
        # Empty inputs exercise not-published / insufficient /
        # source-unavailable; a non-pump.fun launch record
        # exercises not-applicable.
        seen = set()
        for v in (evaluate({}, {}, now=NOW),
                  evaluate({"address": "Pool111"},
                           {"address": "Mint111"}, now=NOW,
                           launch={"is_pumpfun_launch": False,
                                   "source": "pumpdata"}),
                  evaluate({"address": "Pool111"},
                           {"address": "Mint111"}, now=NOW,
                           sell_quote={"routable": False},
                           curve_stage="on_curve")):
            for r in unknowns(v):
                for cat in CATEGORIES:
                    if r.reason.startswith(cat):
                        seen.add(cat)
        self.assertEqual(seen, set(CATEGORIES))

    def test_not_applicable_still_excluded_from_budget(self):
        # The aggregation budget keys on the "not applicable"
        # prefix; detailed reasons must keep it.
        v = evaluate({"address": "Pool111"},
                     {"address": "Mint111"}, now=NOW,
                     launch={"is_pumpfun_launch": False,
                             "source": "pumpdata"})
        na = [r for r in unknowns(v)
              if r.reason.startswith("not applicable")]
        self.assertTrue(na)
        self.assert_explained(v)


if __name__ == "__main__":
    unittest.main()
