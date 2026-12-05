"""Token-type classification tests (token-type-research-2026-12-05.md).

Labeled sample fixtures mirror the live-verified research sample:
RAY/JUP/PYTH/ORCA (defi tags), BONK/WIF/Fartcoin/POPCAT (meme
tags), USDC (stable), fresh pump.fun (unknown), and the QRL
impostor (copied website + description, must NOT read project).

HARD RULE under test: classification never feeds the risk
verdict. evaluate() takes no token_type input, and attaching a
classification to an entry leaves verdict and rule results
byte-identical.
"""

import inspect
import unittest
from datetime import datetime, timedelta, timezone

from tailscout import token_type as tt
from tailscout.coingecko_client import parse_categories
from tailscout.jupiter_client import parse_token
from tailscout.memo import render_memo
from tailscout.rules import evaluate
from tests.test_rules import (
    CLEAN_CREATOR, CLEAN_LAUNCH, CLEAN_MINT, CLEAN_QUOTE, CLEAN_RC,
    CLEAN_TICKER, CLEAN_TRADES, NOW, info, pool)

OLD_H = 400 * 24.0  # pool older than the 180-day prior line

PROJECT_FIXTURES = [
    # symbol, jupiter tags, coingecko categories, description
    ("RAY", ["birdeye-trending", "community", "strict", "verified", "defi"],
     ["Decentralized Exchange (DEX)", "Decentralized Finance (DeFi)",
      "Automated Market Maker (AMM)"],
     "Raydium is an automated market maker (AMM) and liquidity "
     "provider built on the Solana blockchain."),
    ("JUP", ["community", "strict", "verified", "defi"],
     ["Decentralized Exchange (DEX)", "Decentralized Finance (DeFi)"],
     "Jupiter is a liquidity aggregator and swap platform."),
    ("PYTH", ["community", "strict", "verified", "defi"],
     ["Oracle", "Decentralized Finance (DeFi)"],
     "Pyth Network is a decentralised oracle network."),
    ("ORCA", ["community", "strict", "verified", "defi"],
     ["Decentralized Exchange (DEX)", "Automated Market Maker (AMM)"],
     "Orca is a decentralized exchange protocol."),
]

MEME_FIXTURES = [
    ("BONK", ["moonshot-verified", "strict", "verified", "meme",
              "birdeye-trending", "community"],
     ["Meme", "Dog-Themed", "Solana Meme"],
     "Bonk is a dog-themed memecoin on the Solana blockchain."),
    ("WIF", ["strict", "verified", "meme", "community"],
     ["Meme", "Dog-Themed"],
     "dogwifhat is a meme coin with a dog wearing a hat."),
    ("Fartcoin", ["strict", "verified", "meme", "community", "launchpad"],
     ["Meme"],
     "Fartcoin is a meme-driven cryptocurrency."),
    ("POPCAT", ["strict", "verified", "meme", "community"],
     ["Meme", "Cat-Themed"],
     "Popcat is a cat-themed memecoin."),
]


class TestLabeledSample(unittest.TestCase):
    def test_project_tokens(self):
        for sym, tags, cats, desc in PROJECT_FIXTURES:
            with self.subTest(sym=sym):
                out = tt.classify(jupiter_tags=tags, cg_categories=cats,
                                  description=desc, pool_age_h=OLD_H,
                                  holder_count=100_000, has_website=True)
                self.assertEqual(out["label"], tt.PROJECT)
                self.assertEqual(out["short"], "project")

    def test_meme_tokens(self):
        for sym, tags, cats, desc in MEME_FIXTURES:
            with self.subTest(sym=sym):
                out = tt.classify(jupiter_tags=tags, cg_categories=cats,
                                  description=desc, pool_age_h=OLD_H,
                                  holder_count=100_000, has_website=True)
                self.assertEqual(out["label"], tt.MEME)
                self.assertEqual(out["short"], "meme")

    def test_usdc_stablecoin(self):
        out = tt.classify(
            jupiter_tags=["verified", "stable", "community", "strict"],
            cg_categories=["Stablecoins", "USD Stablecoin"],
            description="USD Coin is a fully collateralized US dollar "
                        "stablecoin.",
            pool_age_h=OLD_H, holder_count=2_000_000, has_website=True)
        self.assertEqual(out["label"], tt.STABLECOIN)

    def test_stablecoin_from_category_only(self):
        out = tt.classify(jupiter_tags=["verified"],
                          cg_categories=["Stablecoins"],
                          pool_age_h=OLD_H, holder_count=5000)
        self.assertEqual(out["label"], tt.STABLECOIN)

    def test_fresh_pumpfun_too_new(self):
        out = tt.classify(jupiter_tags=["token-2022", "unknown"],
                          cg_categories=None, description="",
                          launchpad="pump.fun", pool_age_h=0.2,
                          holder_count=5, has_website=False)
        self.assertEqual(out["label"], tt.TOO_NEW)
        self.assertEqual(out["short"], "new")

    def test_qrl_impostor_fresh_not_project(self):
        # Copied website + copied product description, fresh token:
        # must never read as a project (research doc failure mode).
        out = tt.classify(
            jupiter_tags=["unknown"], cg_categories=None,
            description="Quantum Resistant Ledger is a post-quantum "
                        "secure protocol and payments platform.",
            launchpad="pump.fun", pool_age_h=2.0, holder_count=30,
            has_website=True)
        self.assertNotEqual(out["label"], tt.PROJECT)
        self.assertEqual(out["label"], tt.TOO_NEW)
        web = [s for s in out["signals"] if "Website" in s["signal"]]
        self.assertTrue(web)
        self.assertEqual(web[0]["points"], 0)

    def test_qrl_impostor_aged_still_not_project(self):
        # Same impostor, aged past the too-new gate: description
        # (+1 project) vs launchpad prior (+1 meme) cannot reach
        # the margin, so Unclear, never Project.
        out = tt.classify(
            jupiter_tags=["unknown"], cg_categories=None,
            description="Quantum Resistant Ledger is a post-quantum "
                        "secure protocol and payments platform.",
            launchpad="pump.fun", pool_age_h=10 * 24.0,
            holder_count=500, has_website=True)
        self.assertNotEqual(out["label"], tt.PROJECT)
        self.assertEqual(out["label"], tt.UNCLEAR)

    def test_website_alone_never_classifies(self):
        out = tt.classify(jupiter_tags=None, cg_categories=None,
                          description=None, pool_age_h=OLD_H,
                          holder_count=5000, has_website=True)
        self.assertEqual(out["label"], tt.UNCLEAR)

    def test_vendor_disagreement_is_unclear(self):
        out = tt.classify(jupiter_tags=["meme"],
                          cg_categories=["Decentralized Finance (DeFi)"],
                          pool_age_h=OLD_H, holder_count=50_000)
        self.assertEqual(out["label"], tt.UNCLEAR)

    def test_community_signals(self):
        out = tt.classify(
            jupiter_tags=["community", "launchpad"],
            cg_categories=None,
            description="A community takeover token, fully "
                        "community-owned and community driven.",
            launchpad="pump.fun", pool_age_h=30 * 24.0,
            holder_count=6000, has_website=True)
        self.assertEqual(out["label"], tt.COMMUNITY)

    def test_no_data_is_too_new_not_a_guess(self):
        out = tt.classify()
        self.assertEqual(out["label"], tt.TOO_NEW)
        self.assertEqual(out["signals"], [])

    def test_every_signal_source_linked(self):
        out = tt.classify(jupiter_tags=["defi", "community"],
                          cg_categories=["Oracle"],
                          description="An oracle protocol.",
                          pool_age_h=OLD_H, holder_count=9000,
                          has_website=True)
        for s in out["signals"]:
            self.assertTrue(s["source"])
            self.assertIn(s["side"],
                          ("project", "meme", "community", "stablecoin",
                           "none"))
        self.assertEqual(out["note"], "Token type is not a safety signal.")


class TestParsers(unittest.TestCase):
    def test_jupiter_tags_parsed(self):
        mint = "MintAddr111111111111111111111111111111111"
        payload = [{"id": mint, "tags": ["meme", "verified", 7, ""],
                    "audit": {}}]
        tok = parse_token(mint, payload)
        self.assertEqual(tok.tags, ["meme", "verified"])
        self.assertEqual(tok.to_dict()["tags"], ["meme", "verified"])

    def test_jupiter_tags_absent_stays_none(self):
        mint = "MintAddr111111111111111111111111111111111"
        tok = parse_token(mint, [{"id": mint, "audit": {}}])
        self.assertIsNone(tok.tags)

    def test_parse_categories(self):
        self.assertEqual(parse_categories({"categories": ["Meme", "DeFi"]}),
                         ["Meme", "DeFi"])
        self.assertEqual(parse_categories({"categories": []}), [])
        self.assertIsNone(parse_categories({"categories": "Meme"}))
        self.assertIsNone(parse_categories(None))
        self.assertIsNone(parse_categories({}))

    def test_pool_age_hours(self):
        now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        created = (now - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertAlmostEqual(tt.pool_age_hours(created, now), 30.0)
        self.assertIsNone(tt.pool_age_hours(None, now))
        self.assertIsNone(tt.pool_age_hours("not-a-date", now))


class TestHardRuleVerdictUnchanged(unittest.TestCase):
    """Classification must never move the risk verdict."""

    def _clean_verdict(self):
        return evaluate(pool(), info(), now=NOW, rugcheck=CLEAN_RC,
                        mint=CLEAN_MINT, curve_stage="graduated",
                        dex_id="raydium", creator=CLEAN_CREATOR,
                        launch=CLEAN_LAUNCH, jupiter=None,
                        trades=CLEAN_TRADES, sell_quote=CLEAN_QUOTE,
                        ticker_matches=CLEAN_TICKER)

    def test_evaluate_takes_no_token_type_input(self):
        params = inspect.signature(evaluate).parameters
        self.assertNotIn("token_type", params)
        self.assertNotIn("token_type", inspect.getsource(evaluate))

    def test_classification_does_not_change_verdict(self):
        verdict = self._clean_verdict()
        before = verdict.to_dict()
        # Classify with inputs that would label any type; the
        # verdict object must be untouched.
        for tags in (["defi"], ["meme"], ["stable"], ["community"]):
            tt.classify(jupiter_tags=tags, pool_age_h=OLD_H,
                        holder_count=100_000)
            self.assertEqual(verdict.to_dict(), before)

    def test_entry_with_token_type_keeps_verdict_and_rules(self):
        verdict = self._clean_verdict()
        entry = verdict.to_dict()
        entry.update({
            "symbol": "TEST", "token": "MintAddr",
            "pool_name": "TEST / SOL", "pool_address": "PoolAddr",
            "sources": {}, "holders": {},
        })
        memo_before = render_memo(entry, now=NOW)
        entry["token_type"] = tt.classify(
            jupiter_tags=["meme", "community"], pool_age_h=OLD_H,
            holder_count=100_000, has_website=True)
        memo_after = render_memo(entry, now=NOW)
        # Verdict line and every rule row identical; only the new
        # Token type section appears.
        for line in memo_before.splitlines():
            if line.startswith("- **Verdict:**") or line.startswith("| "):
                self.assertIn(line, memo_after)
        self.assertIn("Token type unavailable", memo_before)
        self.assertIn("## Token type", memo_after)
        self.assertIn("Token type is not a safety signal.", memo_after)
        self.assertEqual(entry["verdict"], verdict.overall)

    def test_memo_without_token_type_says_unavailable(self):
        entry = {"symbol": "TEST", "token": "MintAddr",
                 "verdict": "warn", "rules": [], "sources": {},
                 "holders": {}}
        memo = render_memo(entry, now=NOW)
        self.assertIn("Token type unavailable", memo)


if __name__ == "__main__":
    unittest.main()
