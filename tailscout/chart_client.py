"""GeckoTerminal OHLCV client for the web price chart (stdlib only).

Verified live 2026-12-04 (keyless, HTTP 200):
    GET https://api.geckoterminal.com/api/v2/networks/solana/pools/
        {pool}/ohlcv/hour?limit=100
returns data.attributes.ohlcv_list as [ts, open, high, low, close,
volume] rows, newest first.

parse_ohlcv() converts that payload into lightweight-charts candle
dicts ({time, open, high, low, close, volume}), oldest first, with
duplicate timestamps collapsed. Malformed rows are skipped, never
invented. fetch_ohlcv() returns None on any upstream failure so the
web layer can show an honest empty state.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

GT_BASE = "https://api.geckoterminal.com/api/v2"
USER_AGENT = "tailscout/0.1 (+https://github.com/Fertamax)"
TIMEFRAMES = ("minute", "hour", "day")


def parse_ohlcv(payload: dict) -> list[dict]:
    """GT ohlcv payload -> candle dicts, oldest first, deduped by time."""
    rows = ((payload or {}).get("data") or {}).get("attributes", {}) \
        .get("ohlcv_list") or []
    by_time: dict[int, dict] = {}
    for row in rows:
        try:
            ts, o, h, l, c, v = row
            candle = {
                "time": int(ts),
                "open": float(o),
                "high": float(h),
                "low": float(l),
                "close": float(c),
                "volume": float(v),
            }
        except (TypeError, ValueError):
            continue
        if candle["time"] <= 0:
            continue
        by_time[candle["time"]] = candle
    return [by_time[t] for t in sorted(by_time)]


def fetch_ohlcv(pool_address: str, timeframe: str = "hour",
                limit: int = 100, timeout: int = 20) -> list[dict] | None:
    """Fetch and parse OHLCV for one pool. None on upstream failure."""
    if timeframe not in TIMEFRAMES or not pool_address:
        return None
    limit = max(1, min(1000, int(limit)))
    url = (f"{GT_BASE}/networks/solana/pools/{pool_address}"
           f"/ohlcv/{timeframe}?limit={limit}")
    req = urllib.request.Request(
        url, headers={"Accept": "application/json",
                      "User-Agent": USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return parse_ohlcv(payload)
