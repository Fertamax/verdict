"""Verdict MCP server (stdio JSON-RPC 2.0, stdlib only).

Thin wrapper over the existing engine and web-server functions: no
new rules, no new data sources, no trading. Exposes:

    check_token  {mint_or_symbol}  full 31-rule check for one token
    trending     {}                 trending pools, limit 5
    watchlist    {}                 watched tokens with last verdicts
    history      {limit}            recent checks from SQLite

Run:  python3 -m tailscout.mcp_server
Speak MCP over stdin/stdout, one JSON object per line:
initialize, tools/list, tools/call, ping. Notifications (no id)
are ignored. Handlers are injectable so tests can run without
network access.
"""

from __future__ import annotations

import json
import sys

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "verdict", "version": "0.1.0"}

TOOL_DEFS = [
    {
        "name": "check_token",
        "description": "Run Verdict's 31 fixed rules on one Solana "
                       "token. Takes a mint address or a ticker "
                       "symbol such as BONK. Returns the verdict, "
                       "rule counts, and the entry with every figure "
                       "source-labeled. Read-only; no trading.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mint_or_symbol": {
                    "type": "string",
                    "description": "Solana mint address or symbol",
                },
            },
            "required": ["mint_or_symbol"],
        },
    },
    {
        "name": "trending",
        "description": "Trending Solana pools screened by Verdict, "
                       "limit 5, each with its verdict.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "watchlist",
        "description": "Tokens on the Verdict watchlist with their "
                       "last verdicts, plus recent verdict-change "
                       "alerts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "history",
        "description": "Recent Verdict checks, newest first.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 25,
                          "description": "Max rows, 1-25"},
            },
        },
    },
]


def _real_handlers() -> dict:
    """Handlers wired to the live engine (imported lazily)."""
    import web.server as srv

    def check_token(args: dict) -> dict:
        query = str(args.get("mint_or_symbol") or "").strip()
        if srv.MINT_RE.match(query):
            return srv.check_mint(query)
        mint, source = srv.resolve_symbol(query)
        if mint is None:
            raise ValueError(
                f"no token found for '{query}': expected a base58 "
                "Solana address or a ticker symbol such as BONK")
        result = srv.check_mint(mint)
        result["resolved_from"] = {"symbol": query.upper(),
                                   "source": source}
        return result

    def trending(_args: dict) -> dict:
        return srv.trending()

    def watchlist(_args: dict) -> dict:
        return {"watching": srv.db_watch_list(),
                "alerts": srv.db_alerts(10)}

    def history(args: dict) -> dict:
        try:
            limit = int(args.get("limit") or 25)
        except (TypeError, ValueError):
            limit = 25
        return {"checks": srv.db_history(max(1, min(limit, 25)))}

    return {"check_token": check_token, "trending": trending,
            "watchlist": watchlist, "history": history}


class McpServer:
    def __init__(self, handlers: dict | None = None):
        self.handlers = handlers if handlers is not None else _real_handlers()

    def handle(self, message: dict) -> dict | None:
        """One JSON-RPC request object -> response object or None."""
        if not isinstance(message, dict):
            return {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32600,
                              "message": "request must be an object"}}
        req_id = message.get("id")
        method = message.get("method")
        if req_id is None:
            return None  # notification; no response
        if method is None:
            return None
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": req_id, "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO}}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id,
                    "result": {"tools": TOOL_DEFS}}
        if method == "tools/call":
            params = message.get("params") or {}
            name = params.get("name")
            args = params.get("arguments") or {}
            handler = self.handlers.get(name)
            if handler is None:
                return {"jsonrpc": "2.0", "id": req_id,
                        "error": {"code": -32602,
                                  "message": f"unknown tool: {name}"}}
            try:
                payload = handler(args if isinstance(args, dict) else {})
            except Exception as e:  # noqa: BLE001 - surface as tool error
                return {"jsonrpc": "2.0", "id": req_id, "result": {
                    "content": [{"type": "text",
                                 "text": f"error: {type(e).__name__}: {e}"}],
                    "isError": True}}
            return {"jsonrpc": "2.0", "id": req_id, "result": {
                "content": [{"type": "text",
                             "text": json.dumps(payload, default=str)}]}}
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32601,
                          "message": f"method not found: {method}"}}

    def serve(self, infile=None, outfile=None) -> None:
        infile = infile if infile is not None else sys.stdin
        outfile = outfile if outfile is not None else sys.stdout
        for line in infile:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                resp = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700,
                                  "message": "parse error"}}
                outfile.write(json.dumps(resp) + "\n")
                outfile.flush()
                continue
            resp = self.handle(message)
            if resp is not None:
                outfile.write(json.dumps(resp) + "\n")
                outfile.flush()


def main() -> int:
    McpServer().serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
