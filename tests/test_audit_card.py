"""Tests for the compact audit card (2026-12-14).

The card is a readout only: figures come from the same entry,
missing figures read unknown with a plain reason, sniped share
comes from the launch-window reconstruction or says it cannot
be read, PASS is never called safe, and the copy text uses
simple punctuation for Telegram.
"""

import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server_audit", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.audit_card import audit_card  # noqa: E402

MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
POOL = "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm"
NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)
COUNTS = {"pass": 14, "warn": 4, "fail": 3, "unknown": 10,
          "total": 31}


def _entry(**over):
    entry = {
        "token": MINT,
        "pool_address": POOL,
        "symbol": "BONK",
        "verdict": "warn",
        "price_usd": "0.0000123",
        "reserve_in_usd": "4200000",
        "volume_usd": {"h24": "18300000"},
        "pool_created_at": "2026-12-13T00:00:00Z",
        "rugcheck": {"lp_locked_pct": 96.0,
                     "top10_ex_pool_pct": 21.4,
                     "total_holders": 812400},
        "launch": {"bundle_supply_share_pct": 4.1,
                   "bundle_buyers_first_10s": 12,
                   "dev_current_pct": 0.0},
        "critical_fails": [],
        "rules": [
            {"rule": "top10_concentration", "status": "warn",
             "reason": "Top 10 holders hold 21.4% outside "
                       "pools. Extra detail follows."},
            {"rule": "lp_locked", "status": "pass",
             "reason": "LP locked 96%."},
        ],
    }
    entry.update(over)
    return entry


def _fig(card, label):
    return next(f for f in card["figures"]
                if f["label"] == label)


class TestAuditCardFigures(unittest.TestCase):
    def test_figures_from_entry(self):
        card = audit_card(_entry(), COUNTS, now=NOW)
        self.assertEqual(card["symbol"], "BONK")
        self.assertEqual(card["mint_short"], "DezX...B263")
        self.assertEqual(card["verdict"], "warn")
        self.assertEqual(_fig(card, "Liquidity")["value"],
                         "$4.20M")
        self.assertEqual(_fig(card, "Volume 24h")["value"],
                         "$18.30M")
        self.assertEqual(_fig(card, "Holders")["value"],
                         "812,400")
        self.assertEqual(_fig(card, "Pool age")["value"],
                         "1 day")
        self.assertEqual(
            _fig(card, "Top-10 holders (ex-pool)")["value"],
            "21.4%")
        self.assertEqual(_fig(card, "Dev balance")["value"],
                         "0.00%")
        self.assertEqual(_fig(card, "LP locked")["value"],
                         "96.0%")
        sniped = _fig(card, "Sniped at launch")
        self.assertEqual(sniped["value"], "4.1%")
        self.assertIn("12 buyers", sniped["note"])

    def test_missing_figures_unknown_not_invented(self):
        card = audit_card({"token": MINT, "verdict": "unknown"},
                          None, now=NOW)
        for fig in card["figures"]:
            self.assertEqual(fig["value"], "unknown", fig)
        self.assertEqual(card["price"], "unknown")
        self.assertIn("no launch window record",
                      _fig(card, "Sniped at launch")["note"])
        self.assertIn("could not be read",
                      _fig(card, "Dev balance")["note"])

    def test_sniped_settling_not_final(self):
        entry = _entry(launch={"settling": True,
                               "bundle_supply_share_pct": 55.0,
                               "dev_current_pct": 1.0})
        card = audit_card(entry, COUNTS, now=NOW)
        sniped = _fig(card, "Sniped at launch")
        self.assertEqual(sniped["value"], "unknown")
        self.assertIn("settling", sniped["note"])
        self.assertNotIn("55", card["copy_text"])

    def test_holders_fallback_sources(self):
        entry = _entry(rugcheck={}, holders={},
                       jupiter={"holder_count": 1234})
        card = audit_card(entry, COUNTS, now=NOW)
        self.assertEqual(_fig(card, "Holders")["value"], "1,234")


class TestAuditCardWarnings(unittest.TestCase):
    def test_at_most_three_worst_first(self):
        rules = [
            {"rule": "soft_warn", "status": "warn",
             "reason": "A warning."},
            {"rule": "mint_authority", "status": "fail",
             "reason": "Mint authority is live."},
            {"rule": "soft_fail", "status": "fail",
             "reason": "A soft fail."},
            {"rule": "other_warn", "status": "warn",
             "reason": "Another warning."},
            {"rule": "fine", "status": "pass",
             "reason": "All good."},
        ]
        entry = _entry(rules=rules,
                       critical_fails=["mint_authority"],
                       verdict="fail")
        card = audit_card(entry, COUNTS, now=NOW)
        self.assertEqual(len(card["warnings"]), 3)
        self.assertTrue(
            card["warnings"][0].startswith("mint authority"))
        self.assertTrue(
            card["warnings"][1].startswith("soft fail"))

    def test_pass_never_safe(self):
        card = audit_card(_entry(verdict="pass", rules=[]),
                          COUNTS, now=NOW)
        self.assertIn("No trap class flags found",
                      card["verdict_line"])
        self.assertIn("not a safety guarantee",
                      card["copy_text"])
        self.assertNotIn("safe to buy",
                         card["copy_text"].lower())

    def test_fail_says_do_not_buy(self):
        card = audit_card(_entry(verdict="fail"), COUNTS, now=NOW)
        self.assertIn("Do not buy", card["verdict_line"])


class TestAuditCardLinksAndCopy(unittest.TestCase):
    def test_quick_links_reuse_citations(self):
        card = audit_card(_entry(), COUNTS, now=NOW)
        labels = [link["label"] for link in card["links"]]
        self.assertEqual(labels, ["DexScreener",
                                  "GeckoTerminal", "RugCheck",
                                  "Solscan", "Jupiter"])
        self.assertIn(POOL, card["links"][0]["url"])
        self.assertIn(MINT, card["links"][2]["url"])

    def test_no_addresses_no_links(self):
        card = audit_card({"verdict": "warn"}, None, now=NOW)
        self.assertEqual(card["links"], [])

    def test_copy_text_telegram_ready(self):
        card = audit_card(_entry(), COUNTS, now=NOW)
        text = card["copy_text"]
        self.assertIn("BONK verdict: WARN", text)
        self.assertIn(f"Mint: {MINT}", text)
        self.assertIn("Sniped at launch: 4.1%", text)
        self.assertIn("Top warnings:", text)
        self.assertIn("14 pass, 4 warn, 3 fail, 10 unknown "
                      "of 31 rules.", text)
        self.assertTrue(text.endswith(
            "Checked with Verdict: "
            "https://verdict-watch.pages.dev\n"
            "Data provided by CoinGecko"))
        for bad in ("—", "–", "…", "•", "★"):
            self.assertNotIn(bad, text)


class TestAuditCardWiring(unittest.TestCase):
    def test_check_mint_attaches_audit_card(self):
        result = {"mint": MINT, "verdict": "warn",
                  "counts": COUNTS, "entry": _entry()}
        with patch.object(server, "_check_mint_inner",
                          return_value=dict(result)):
            out = server.check_mint(MINT)
        self.assertIn("audit_card", out)
        self.assertEqual(out["audit_card"]["symbol"], "BONK")
        self.assertIn("copy_text", out["audit_card"])

    def test_html_has_card_and_copy_button(self):
        html = (ROOT / "web" / "index.html").read_text(
            encoding="utf-8")
        for marker in ("audit-card", "audit-grid",
                       "copy-summary", "Copy summary",
                       "audit card copy"):
            self.assertIn(marker, html)
        self.assertNotIn("—", html.split("audit-card")[1][:200])


if __name__ == "__main__":
    unittest.main()
