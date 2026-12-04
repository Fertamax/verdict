"""Offline tests for tailscout.memo + tailscout.brief (no network)."""

import unittest
from datetime import datetime, timezone

from tailscout.brief import build_brief
from tailscout.memo import memo_filename, proof_hash, render_memo

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def entry(**over):
    base = {
        "token": "MintAddr11111111111111111111111111111111111",
        "verdict": "warn",
        "rules": [
            {"rule": "mint_authority", "status": "pass",
             "reason": "mint authority revoked"},
            {"rule": "top10_holders", "status": "warn",
             "reason": "top-10 ex-pool 19.2% (RugCheck owners); GT 71.0% incl. pools (upper bound) (15-30%)"},
            {"rule": "liquidity", "status": "pass",
             "reason": "liquidity $44,854"},
            {"rule": "lp_locked", "status": "pass",
             "reason": "LP locked 98.9% (>=90%; RugCheck)"},
        ],
        "pool_name": "TEST / SOL",
        "pool_address": "PoolAddr1111111111111111111111111111111111",
        "reserve_in_usd": "44853.74",
        "pool_created_at": "2026-11-07T15:59:16Z",
        "price_usd": "0.00123",
        "fdv_usd": "123456.0",
        "volume_usd": {"h24": "9876.5"},
        "gt_score": 36.38,
        "symbol": "TEST",
        "sources": {"pools": "geckoterminal", "token_info": "geckoterminal",
                    "lp_locked": "rugcheck", "top10": "rugcheck-ex-pool"},
        "rugcheck": {"source": "rugcheck", "lp_locked_pct": 98.88,
                     "top10_raw_pct": 74.63, "top10_ex_pool_pct": 19.18},
    }
    base.update(over)
    return base


class TestMemo(unittest.TestCase):
    def test_memo_has_figures_sources_and_verdict(self):
        md = render_memo(entry(), now=NOW)
        self.assertIn("# Verdict memo: TEST", md)
        self.assertIn("**Verdict:** WARN", md)
        self.assertIn("$44,853.74", md)          # liquidity figure
        self.assertIn("98.9%", md)               # LP figure
        self.assertIn("19.2%", md)               # ex-pool figure
        self.assertIn("GeckoTerminal", md)       # source labels
        self.assertIn("RugCheck", md)
        self.assertIn("Data provided by CoinGecko / GeckoTerminal", md)
        self.assertIn("2026-12-04 12:00 UTC", md)

    def test_memo_curve_caveat_on_young_full_lp(self):
        young = entry(pool_created_at="2026-12-04T10:00:00Z",
                      rugcheck={"lp_locked_pct": 100.0,
                                "top10_raw_pct": 99.0,
                                "top10_ex_pool_pct": 0.7})
        md = render_memo(young, now=NOW)
        self.assertIn("bonding curve", md)
        self.assertIn("uninformative until migration", md)
        self.assertIn("understated", md)  # raw-vs-ex-pool gap caveat

    def test_memo_missing_data_is_unknown_no_crash(self):
        md = render_memo({"token": "X", "verdict": "warn", "rules": []}, now=NOW)
        self.assertIn("unknown", md)
        self.assertIn("not financial advice", md)

    def test_memo_unknown_rules_listed_as_gaps(self):
        e = entry(rules=[{"rule": "dev_holding", "status": "unknown",
                          "reason": "developer holding missing"}])
        md = render_memo(e, now=NOW)
        self.assertIn("Open gaps", md)
        self.assertIn("dev_holding", md)

    def test_proof_hash_is_deterministic_and_verifiable(self):
        md1 = render_memo(entry(), now=NOW)
        md2 = render_memo(entry(), now=NOW)
        self.assertEqual(md1, md2)
        marker = "Proof hash (SHA-256, hash ready to anchor): `"
        self.assertIn(marker, md1)
        digest = md1.split(marker)[1].split("`")[0]
        self.assertEqual(len(digest), 64)
        body = md1.split(marker)[0].rstrip("\n")
        self.assertEqual(proof_hash(body + "\n"), digest)
        md3 = render_memo(entry(verdict="fail"), now=NOW)
        digest3 = md3.split(marker)[1].split("`")[0]
        self.assertNotEqual(digest, digest3)

    def test_memo_filename(self):
        self.assertEqual(memo_filename(entry()), "memo_TEST_MintAddr.md")


class TestBrief(unittest.TestCase):
    def test_brief_counts_and_sections(self):
        results = [
            entry(verdict="pass", symbol="AAA"),
            entry(verdict="warn", symbol="BBB"),
            entry(verdict="fail", symbol="CCC",
                  rules=[{"rule": "mint_authority", "status": "fail",
                          "reason": "mint authority ACTIVE"}]),
        ]
        md, txt = build_brief(results, now=NOW, source="trending pools on solana")
        self.assertIn("Evaluated 3: 1 pass, 1 warn, 1 fail", md)
        self.assertIn("Evaluated 3: 1 pass, 1 warn, 1 fail", txt)
        self.assertIn("AAA", md)
        self.assertIn("CCC", txt)
        self.assertIn("mint authority ACTIVE", txt)  # failure reason shown
        self.assertIn("Data provided by CoinGecko / GeckoTerminal", txt)
        self.assertIn("2026-12-04 12:00 UTC", txt)

    def test_brief_empty_results(self):
        md, txt = build_brief([], now=NOW)
        self.assertIn("Evaluated 0: 0 pass, 0 warn, 0 fail", md)
        self.assertIn("- none", txt)


if __name__ == "__main__":
    unittest.main()
