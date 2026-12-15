"""DexScreener client (stdlib only, read-only public data).

Fallback source for per-side pool reserves (single_sided_pool rule)
when RugCheck markets do not cover the evaluated pool. Verified
live 2026-12-05: GET /latest/dex/tokens/{mint} is keyless and each
pair carries liquidity {base, quote, usd} (base/quote are token
amounts) plus priceUsd for the base token. Pair addresses match GT
pool addresses exactly (verified on PYUSD/Orca and QI/PumpSwap).

Per-side USD: base_usd = base_amount * priceUsd (when the token is
the pair's base token; when it is the quote token, priceUsd refers
to the other side and base_usd = usd_total - quote_amount *
priceUsd_quote... DexScreener priceUsd is always the BASE token
price, so base_usd = base * priceUsd and quote_usd = usd - base_usd
regardless of which side our token is on. Only the zero / near-zero
test is used by the rule, which is side-symmetric.

CLMM caveat: concentrated-liquidity pools (Orca Whirlpool, Meteora
DLMM, Raydium CLMM) can legitimately hold one side near zero when
price is outside the active range. The rule therefore only treats
an exactly-zero side as FAIL from this source and labels the
source; near-zero stays a RugCheck-only signal. Nothing fabricated:
no matching pair = None.
"""

from __future__ import annotations

import json
import http.client
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .pumpfun_client import USER_AGENT
from .rate_limit import shared_limiter

DEXSCREENER_BASE = "https://api.dexscreener.com"


def _f(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass
class DexScreenerPool:
    mint: str
    pair_address: str | None = None
    dex_id: str | None = None
    base_usd: float | None = None
    quote_usd: float | None = None
    total_usd: float | None = None
    # Round-4: pair `info` websites/socials (Enhanced Token Info is
    # team-submitted; presence only, never treated as endorsement).
    websites_count: int | None = None
    socials_count: int | None = None
    source: str = "dexscreener"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "pair_address": self.pair_address,
            "dex_id": self.dex_id,
            "base_usd": self.base_usd,
            "quote_usd": self.quote_usd,
            "total_usd": self.total_usd,
            "websites_count": self.websites_count,
            "socials_count": self.socials_count,
        }


def parse_pair(mint: str, payload: dict,
               pool_address: str | None) -> DexScreenerPool | None:
    """Pick the pair matching pool_address (pure, no network).

    Returns None when no pair matches exactly; a different pool's
    reserves must never stand in for the evaluated pool.
    """
    pairs = payload.get("pairs") if isinstance(payload, dict) else None
    if not isinstance(pairs, list) or not pool_address:
        return None
    for pair in pairs:
        if not isinstance(pair, dict):
            continue
        if pair.get("pairAddress") != pool_address:
            continue
        liq = pair.get("liquidity") or {}
        base_amt = _f(liq.get("base"))
        total_usd = _f(liq.get("usd"))
        price_usd = _f(pair.get("priceUsd"))
        base_usd = (base_amt * price_usd
                    if base_amt is not None and price_usd is not None
                    else None)
        quote_usd = (total_usd - base_usd
                     if total_usd is not None and base_usd is not None
                     else None)
        info = pair.get("info") or {}
        websites = info.get("websites") if isinstance(info, dict) else None
        socials = info.get("socials") if isinstance(info, dict) else None
        return DexScreenerPool(
            mint=mint,
            pair_address=pool_address,
            dex_id=pair.get("dexId"),
            base_usd=base_usd,
            quote_usd=quote_usd,
            total_usd=total_usd,
            websites_count=(len(websites) if isinstance(websites, list)
                            else None),
            socials_count=(len(socials) if isinstance(socials, list)
                           else None))
    return None


class DexScreenerClient:
    """Throttled, cached DexScreener pair fetcher. Read-only GET."""

    def __init__(self, timeout: int = 20, retries: int = 2,
                 min_interval: float = 0.5):
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, dict | None] = {}
        self._cache_lock = threading.Lock()
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("dexscreener", self.min_interval).wait()

    def _fetch(self, mint: str) -> dict | None:
        with self._cache_lock:
            if mint in self._cache:
                return self._cache[mint]
        url = f"{DEXSCREENER_BASE}/latest/dex/tokens/{mint}"
        result: dict | None = None
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                self.last_error = f"DexScreener HTTP {e.code}"
                if e.code == 429 and attempt < self.retries - 1:
                    time.sleep(5 * (attempt + 1))
                    continue
                break
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError, http.client.HTTPException) as e:
                self.last_error = f"DexScreener {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                break
        with self._cache_lock:
            self._cache[mint] = result

        return result

    def search(self, query: str) -> list[dict] | None:
        """Pairs matching a free-text query (symbol resolution fallback).

        Returns raw pair dicts or None on failure; never guessed.
        """
        url = (f"{DEXSCREENER_BASE}/latest/dex/search?q="
               f"{urllib.parse.quote(query, safe='')}")
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                pairs = payload.get("pairs") if isinstance(payload, dict) else None
                return pairs if isinstance(pairs, list) else []
            except urllib.error.HTTPError as e:
                self.last_error = f"DexScreener HTTP {e.code}"
                if e.code == 429 and attempt < self.retries - 1:
                    time.sleep(5 * (attempt + 1))
                    continue
                return None
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError, http.client.HTTPException) as e:
                self.last_error = f"DexScreener {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return None
        return None

    def get(self, mint: str,
            pool_address: str | None) -> DexScreenerPool | None:
        """Per-side reserves for one pool, or None (never guessed)."""
        payload = self._fetch(mint)
        if payload is None:
            return None
        return parse_pair(mint, payload, pool_address)
