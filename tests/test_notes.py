"""Tests for plain-English rule notes (RULE_NOTES) across memo/brief/web."""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tailscout.brief import build_brief
from tailscout.memo import render_memo
from tailscout.rules import RULE_NOTES, evaluate

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)

EXPECTED_RULES = {
    "mint_authority", "freeze_authority", "top10_holders", "dev_holding",
    "liquidity", "pool_age", "buy_sell_ratio", "lp_locked",
    "token2022_extensions", "lp_lock_quality", "insider_network",
    "mutable_metadata", "wash_proxy", "single_sided_pool",
    "lp_lock_permissions", "pool_provenance",
    "token2022_latent_authority", "creator_history",
    "dev_already_sold", "bundle_still_held", "wash_churn",
    "token2022_extended_controls", "single_holder", "holder_count",
    "liquidity_ratio", "lp_providers", "social_presence",
    "sell_route", "ticker_collision",
    "fresh_wallet_share", "same_funder_cluster",
}


def pool(**over):
    base = {
        "address": "PoolAddr1111111111111111111111111111111111",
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


class TestRuleNotes(unittest.TestCase):
    def test_all_thirtyone_rules_have_notes(self):
        self.assertEqual(set(RULE_NOTES), EXPECTED_RULES)
        self.assertEqual(len(RULE_NOTES), 31)

    def test_notes_are_plain_and_clean(self):
        for rule, note in RULE_NOTES.items():
            self.assertTrue(note.strip(), rule)
            self.assertNotIn("\u2014", note, rule)  # no em-dash
            self.assertNotIn("\u2013", note, rule)  # no en-dash
            self.assertGreater(len(note), 40, rule)

    def test_evaluate_fills_notes_on_every_result(self):
        v = evaluate(pool(), info(), now=NOW)
        self.assertEqual(len(v.results), 31)
        for r in v.results:
            # Unknowns carry the rule note plus one open-gap
            # sentence; every other status carries it verbatim.
            self.assertTrue(
                r.note.startswith(RULE_NOTES[r.rule]), r.rule)
            if r.status == "unknown":
                self.assertIn("open gap", r.note, r.rule)
            else:
                self.assertEqual(r.note, RULE_NOTES[r.rule], r.rule)

    def test_to_dict_includes_note(self):
        v = evaluate(pool(), info(), now=NOW)
        for row in v.to_dict()["rules"]:
            self.assertTrue(
                row["note"].startswith(RULE_NOTES[row["rule"]]),
                row["rule"])

    def test_memo_includes_notes(self):
        v = evaluate(pool(), info(mint_authority="yes"), now=NOW)
        entry = v.to_dict()
        entry["symbol"] = "TEST"
        md = render_memo(entry, now=NOW)
        self.assertIn("What this means", md)
        self.assertIn(RULE_NOTES["mint_authority"], md)
        self.assertIn(RULE_NOTES["token2022_extensions"], md)

    def test_memo_note_fallback_without_note_field(self):
        # Entries stored before notes existed have no "note" key;
        # the memo must still explain via the RULE_NOTES fallback.
        entry = {
            "token": "X", "verdict": "fail", "symbol": "OLD",
            "rules": [{"rule": "token2022_extensions", "status": "fail",
                       "reason": "permanent delegate set"}],
        }
        md = render_memo(entry, now=NOW)
        self.assertIn("master key", md)

    def test_brief_note_only_for_warn_and_fail(self):
        fail_entry = {
            "token": "X", "verdict": "fail", "symbol": "BAD",
            "rules": [{"rule": "mint_authority", "status": "fail",
                       "reason": "mint authority ACTIVE"}],
        }
        pass_entry = {
            "token": "Y", "verdict": "pass", "symbol": "GOOD",
            "rules": [{"rule": "mint_authority", "status": "pass",
                       "reason": "mint authority revoked"}],
        }
        md, txt = build_brief([fail_entry, pass_entry], now=NOW)
        self.assertIn(RULE_NOTES["mint_authority"], md)   # fail gets note
        self.assertIn(RULE_NOTES["mint_authority"], txt)
        # The pass survivor line keeps the short form (no note).
        good_line = [ln for ln in txt.splitlines() if "GOOD" in ln][0]
        self.assertNotIn("thin air", good_line)

    def test_web_check_panel_renders_notes(self):
        html = (Path(__file__).resolve().parents[1]
                / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("r.note", html)
        self.assertIn("rule-note", html)


if __name__ == "__main__":
    unittest.main()
