"""Tests for web/server.py boot seeding and env-based key config.

No network: seeding reads the saved sample history, and the client
config test only constructs TailScoutClient with dummy env values.
"""

import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.coingecko_client import TailScoutClient  # noqa: E402


class TestSeedIfEmpty(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_db = server.DB_PATH
        server.DB_PATH = Path(self.tmp.name) / "verdict.db"
        server.db_init()  # creates table, then seeds from sample file

    def tearDown(self):
        server.DB_PATH = self.orig_db
        self.tmp.cleanup()

    def _rows(self):
        with sqlite3.connect(server.DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute(
                "SELECT mint, symbol, verdict, source, checked_at "
                "FROM checks ORDER BY checked_at DESC")]

    def test_boot_seeds_saved_history(self):
        seed = json.loads(server.SEED_PATH.read_text(encoding="utf-8"))
        expected = [c for c in seed["checks"]
                    if c.get("mint") and c.get("checked_at")]
        rows = self._rows()
        self.assertEqual(len(rows), len(expected))
        self.assertTrue(all(r["source"] == "seed" for r in rows))
        self.assertEqual({r["mint"] for r in rows},
                         {c["mint"] for c in expected})

    def test_seed_is_idempotent(self):
        before = len(self._rows())
        self.assertEqual(server.db_seed_if_empty(), 0)
        self.assertEqual(len(self._rows()), before)

    def test_seed_skips_missing_file(self):
        with tempfile.TemporaryDirectory() as other:
            server.DB_PATH = Path(other) / "fresh.db"
            with sqlite3.connect(server.DB_PATH) as conn:
                conn.execute(
                    "CREATE TABLE checks (id INTEGER PRIMARY KEY, "
                    "mint TEXT, symbol TEXT, verdict TEXT, "
                    "score_summary TEXT, memo_md TEXT, entry_json TEXT, "
                    "source TEXT, checked_at TEXT)")
            self.assertEqual(
                server.db_seed_if_empty(Path(other) / "nope.json"), 0)


class TestEnvKeyConfig(unittest.TestCase):
    def test_key_and_plan_read_from_environment(self):
        old_key = os.environ.get("COINGECKO_API_KEY")
        old_plan = os.environ.get("COINGECKO_PLAN")
        os.environ["COINGECKO_API_KEY"] = "dummy-test-value"
        os.environ["COINGECKO_PLAN"] = "pro"
        try:
            client = TailScoutClient()
            self.assertEqual(client.api_key, "dummy-test-value")
            self.assertEqual(client.plan, "pro")
            self.assertTrue(client.use_coingecko)
        finally:
            if old_key is None:
                os.environ.pop("COINGECKO_API_KEY", None)
            else:
                os.environ["COINGECKO_API_KEY"] = old_key
            if old_plan is None:
                os.environ.pop("COINGECKO_PLAN", None)
            else:
                os.environ["COINGECKO_PLAN"] = old_plan

    def test_keyless_when_env_absent(self):
        old_key = os.environ.pop("COINGECKO_API_KEY", None)
        try:
            client = TailScoutClient()
            self.assertFalse(client.use_coingecko)
        finally:
            if old_key is not None:
                os.environ["COINGECKO_API_KEY"] = old_key


if __name__ == "__main__":
    unittest.main()
