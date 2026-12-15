"""Tests for the 2026-12-11 win-gap fixes.

No network: the pool guard, symbol resolution, and MCP protocol
are tested with stubbed clients and fake handlers. The waiting
message is checked in the shipped index.html.
"""

import importlib.util
import io
import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location(
    "verdict_server", ROOT / "web" / "server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

from tailscout.coingecko_client import ApiError  # noqa: E402
from tailscout.mcp_server import McpServer, TOOL_DEFS  # noqa: E402

BONK_MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"


class TestTokenPoolsGuard(unittest.TestCase):
    def test_404_falls_back_to_empty_pools_after_one_retry(self):
        fake = MagicMock()
        fake.use_coingecko = False
        fake._gt.side_effect = ApiError(404, "not found")
        with patch.object(server, "_client", fake):
            with patch("time.sleep", return_value=None):
                self.assertEqual(server._token_pools(BONK_MINT), [])
        self.assertEqual(fake._gt.call_count, 2)
        self.assertIn("404", server._last_pools_error or "")

    def test_transient_failure_recovers_on_retry(self):
        fake = MagicMock()
        fake.use_coingecko = False
        fake._gt.side_effect = [ApiError(404, "not found"),
                                 {"data": [{"id": "p1"}]}]
        with patch.object(server, "_client", fake):
            with patch("time.sleep", return_value=None):
                self.assertEqual(server._token_pools(BONK_MINT),
                                 [{"id": "p1"}])
        self.assertIsNone(server._last_pools_error)


class TestTrendingGuard(unittest.TestCase):
    def test_upstream_failure_returns_empty_payload_not_raise(self):
        with patch.object(server._client, "trending_pools",
                          side_effect=ApiError(0, "IncompleteRead")):
            server._trending_cache["payload"] = None
            server._trending_cache["at"] = 0.0
            payload = server._compute_trending()
        self.assertEqual(payload["results"], [])
        self.assertIn("unavailable", payload["error"])
        self.assertIsNone(server._trending_cache["payload"])


class TestResolveSymbol(unittest.TestCase):
    def test_jupiter_exact_verified_preferred(self):
        jup = MagicMock()
        jup.search_symbol.return_value = [
            {"id": "aaa", "symbol": "BONK", "is_verified": False},
            {"id": BONK_MINT, "symbol": "BONK", "is_verified": True},
        ]
        with patch.object(server, "_jupiter", jup):
            mint, source = server.resolve_symbol("bonk")
        self.assertEqual(mint, BONK_MINT)
        self.assertEqual(source, "jupiter-search")

    def test_dexscreener_fallback_when_jupiter_misses(self):
        jup = MagicMock()
        jup.search_symbol.return_value = []
        ds = MagicMock()
        ds.search.return_value = [
            {"baseToken": {"symbol": "WIF", "address": "mint-wif"}}]
        with patch.object(server, "_jupiter", jup):
            with patch.object(server, "_dexscreener", ds):
                mint, source = server.resolve_symbol("WIF")
        self.assertEqual(mint, "mint-wif")
        self.assertEqual(source, "dexscreener-search")

    def test_unknown_symbol_returns_none(self):
        jup = MagicMock()
        jup.search_symbol.return_value = None
        ds = MagicMock()
        ds.search.return_value = []
        with patch.object(server, "_jupiter", jup):
            with patch.object(server, "_dexscreener", ds):
                self.assertEqual(server.resolve_symbol("NOSUCHTICKER"),
                                 (None, None))


class TestWaitingMessage(unittest.TestCase):
    def test_no_waking_up_text_and_honest_wait(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Server is waking up", html)
        self.assertIn("Still checking.", html)
        self.assertIn("90 seconds", html)
        self.assertNotIn("\u2014", html.split("Still checking.")[1].split("\n")[0])


class TestMcpProtocol(unittest.TestCase):
    def setUp(self):
        self.srv = McpServer(handlers={
            "check_token": lambda a: {"verdict": "warn",
                                      "mint": a["mint_or_symbol"]},
            "trending": lambda a: {"entries": []},
            "watchlist": lambda a: {"watching": [], "alerts": []},
            "history": lambda a: {"checks": []},
        })

    def test_initialize(self):
        resp = self.srv.handle({"jsonrpc": "2.0", "id": 1,
                                "method": "initialize", "params": {}})
        self.assertEqual(resp["result"]["serverInfo"]["name"], "verdict")
        self.assertIn("tools", resp["result"]["capabilities"])

    def test_tools_list_has_four_tools(self):
        resp = self.srv.handle({"jsonrpc": "2.0", "id": 2,
                                "method": "tools/list"})
        names = {t["name"] for t in resp["result"]["tools"]}
        self.assertEqual(names, {"check_token", "trending",
                                 "watchlist", "history"})
        self.assertEqual(len(TOOL_DEFS), 4)

    def test_tools_call_returns_json_text(self):
        resp = self.srv.handle({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "check_token",
                       "arguments": {"mint_or_symbol": "BONK"}}})
        text = resp["result"]["content"][0]["text"]
        self.assertEqual(json.loads(text)["verdict"], "warn")

    def test_unknown_tool_and_method_are_errors(self):
        resp = self.srv.handle({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "nope", "arguments": {}}})
        self.assertEqual(resp["error"]["code"], -32602)
        resp = self.srv.handle({"jsonrpc": "2.0", "id": 5,
                                "method": "resources/list"})
        self.assertEqual(resp["error"]["code"], -32601)

    def test_serve_handles_parse_error_and_notification(self):
        out = io.StringIO()
        self.srv.serve(infile=io.StringIO(
            "not json\n"
            "{\"jsonrpc\": \"2.0\", \"method\": \"notifications/initialized\"}\n"
            "{\"jsonrpc\": \"2.0\", \"id\": 9, \"method\": \"ping\"}\n"),
            outfile=out)
        lines = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["error"]["code"], -32700)
        self.assertEqual(lines[1]["id"], 9)


if __name__ == "__main__":
    unittest.main()


class TestTopPoolBasePreference(unittest.TestCase):
    def _pool(self, base, quote, reserve):
        return {"attributes": {"reserve_in_usd": str(reserve),
                               "base_token_price_usd": "281.70",
                               "quote_token_price_usd": "1.00",
                               "fdv_usd": "999"},
                "relationships": {
                    "base_token": {"data": {"id": f"solana_{base}"}},
                    "quote_token": {"data": {"id": f"solana_{quote}"}}}}

    def test_base_pool_preferred_over_larger_quote_pool(self):
        usdc = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
        pools = [self._pool("So11111111111111111111111111111111111111112",
                            usdc, 900_000_000),
                 self._pool(usdc, "So11111111111111111111111111111111111111112",
                            50_000_000)]
        top = server._top_pool(pools, usdc)
        self.assertEqual(server._base_token_address(top), usdc)

    def test_quote_only_pool_still_returned(self):
        pools = [self._pool("aaa", "bbb", 10)]
        self.assertIs(server._top_pool(pools, "bbb"), pools[0])

    def test_dexscreener_fallback_picks_highest_liquidity(self):
        jup = MagicMock(); jup.search_symbol.return_value = []
        ds = MagicMock()
        ds.search.return_value = [
            {"baseToken": {"symbol": "WIF", "address": "clonepump"},
             "liquidity": {"usd": 1200}},
            {"baseToken": {"symbol": "WIF", "address": "real-wif"},
             "liquidity": {"usd": 8_000_000}},
        ]
        with patch.object(server, "_jupiter", jup):
            with patch.object(server, "_dexscreener", ds):
                mint, source = server.resolve_symbol("WIF")
        self.assertEqual(mint, "real-wif")
        self.assertEqual(source, "dexscreener-search")
