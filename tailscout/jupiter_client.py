"""Jupiter tokens client (stdlib only, read-only public data).

Fallback source verified live 2026-12-05 (keyless):
GET https://lite-api.jup.ag/tokens/v2/search?query={mint} returns a
list with one token object carrying, among others:
- `dev`: creator wallet (rotation-blind creator field)
- `mintAuthority` / `freezeAuthority`: present only when active
  (absent key = disabled; cross-checked with audit booleans)
- `audit`: {mintAuthorityDisabled, freezeAuthorityDisabled,
  topHoldersPercentage, devBalancePercentage, devMints,
  devMigrations} (fields present per token; PYUSD audit lacks
  devBalancePercentage and the Disabled booleans)
- `launchpad` (e.g. "pump.fun") and `graduatedPool` /
  `graduatedAt` for launchpad tokens
- `tags`: Jupiter category tags ("meme", "defi", "stable",
  "community", "unknown", ...); token-type panel only
- `firstPool`, `holderCount`, `liquidity`, `totalSupply`

Mappings used by rules (only as fallbacks, always labeled):
- mint/freeze authority when GT token info lacks the field
  (audit booleans preferred, authority key presence second)
- dev_holding via audit.devBalancePercentage
- top10 via audit.topHoldersPercentage (includes pools, upper
  bound, same caveat as the GT figure)
- pool_provenance via launchpad + graduatedPool
- creator_history for non-pump.fun tokens via audit.devMints
  (tokens minted by the dev wallet; NOT a pump.fun launch count,
  labeled as such with PROPOSAL bands)

Nothing fabricated: missing fields stay None.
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

from .exit_depth import USDC_MINT  # noqa: E402
from .pumpfun_client import USER_AGENT  # noqa: E402
from .rate_limit import shared_limiter

JUPITER_BASE = "https://lite-api.jup.ag"


def _f(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _i(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


@dataclass
class JupiterToken:
    mint: str
    dev_wallet: str | None = None
    # True = authority disabled (revoked), False = active, None = unknown
    mint_authority_disabled: bool | None = None
    freeze_authority_disabled: bool | None = None
    top_holders_pct: float | None = None
    dev_balance_pct: float | None = None
    dev_mints: int | None = None
    dev_migrations: int | None = None
    launchpad: str | None = None
    graduated_pool: str | None = None
    holder_count: int | None = None
    # Round-4 fields: Jupiter's own verified tag and organic score
    # (calculation undisclosed; parsed for context, NOT used as a
    # rule input - see risk-references-round4).
    is_verified: bool | None = None
    organic_score: float | None = None
    # Total on-chain liquidity across pools (Jupiter aggregate;
    # feeds liquidity_ratio so multi-pool majors are not judged
    # on one pool alone).
    total_liquidity_usd: float | None = None
    # Jupiter's own category tags (e.g. "meme", "defi", "stable",
    # "community", "unknown"). Parsed for the token-type panel
    # only (tailscout.token_type); tags are Jupiter's judgment,
    # never a risk-rule input.
    tags: list | None = None
    source: str = "jupiter-tokens"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "dev_wallet": self.dev_wallet,
            "mint_authority_disabled": self.mint_authority_disabled,
            "freeze_authority_disabled": self.freeze_authority_disabled,
            "top_holders_pct": self.top_holders_pct,
            "dev_balance_pct": self.dev_balance_pct,
            "dev_mints": self.dev_mints,
            "dev_migrations": self.dev_migrations,
            "launchpad": self.launchpad,
            "graduated_pool": self.graduated_pool,
            "holder_count": self.holder_count,
            "is_verified": self.is_verified,
            "organic_score": self.organic_score,
            "total_liquidity_usd": self.total_liquidity_usd,
            "tags": self.tags,
        }


def _authority_disabled(token: dict, audit: dict,
                        audit_key: str, auth_key: str) -> bool | None:
    """Audit boolean first, authority-key presence second.

    Live 2026-12-05: BONK/WIF audit carries the Disabled booleans
    and the token object omits the authority keys; PYUSD omits the
    booleans but carries active authority addresses. Absent key
    with no boolean is NOT assumed disabled (could be unindexed),
    unless the audit object exists and the key is absent while a
    sibling authority key pattern is consistent... kept strict:
    boolean wins; a present non-empty authority address means
    active; anything else is None.
    """
    val = audit.get(audit_key)
    if isinstance(val, bool):
        return val
    auth = token.get(auth_key)
    if isinstance(auth, str) and auth:
        return False
    return None


def parse_token(mint: str, payload) -> JupiterToken | None:
    """Normalize a Jupiter tokens search payload (pure)."""
    if isinstance(payload, list):
        token = next((t for t in payload
                      if isinstance(t, dict) and t.get("id") == mint), None)
        if token is None and payload and isinstance(payload[0], dict):
            token = payload[0] if payload[0].get("id") == mint else None
    elif isinstance(payload, dict):
        token = payload if payload.get("id") == mint else None
    else:
        token = None
    if token is None:
        return None
    audit = token.get("audit") or {}
    if not isinstance(audit, dict):
        audit = {}
    dev = token.get("dev")
    graduated = token.get("graduatedPool")
    return JupiterToken(
        mint=mint,
        dev_wallet=dev if isinstance(dev, str) and dev else None,
        mint_authority_disabled=_authority_disabled(
            token, audit, "mintAuthorityDisabled", "mintAuthority"),
        freeze_authority_disabled=_authority_disabled(
            token, audit, "freezeAuthorityDisabled", "freezeAuthority"),
        top_holders_pct=_f(audit.get("topHoldersPercentage")),
        dev_balance_pct=_f(audit.get("devBalancePercentage")),
        dev_mints=_i(audit.get("devMints")),
        dev_migrations=_i(audit.get("devMigrations")),
        launchpad=(token.get("launchpad")
                   if isinstance(token.get("launchpad"), str) else None),
        graduated_pool=(graduated.get("id") if isinstance(graduated, dict)
                        else graduated if isinstance(graduated, str)
                        else None),
        holder_count=_i(token.get("holderCount")),
        is_verified=(bool(token.get("isVerified"))
                     if isinstance(token.get("isVerified"), bool) else None),
        organic_score=_f(token.get("organicScore")),
        total_liquidity_usd=_f(token.get("liquidity")),
        tags=([str(t) for t in token["tags"] if isinstance(t, str) and t]
              if isinstance(token.get("tags"), list) else None),
    )


class JupiterClient:
    """Throttled, cached Jupiter token fetcher. Read-only GET."""

    def __init__(self, timeout: int = 20, retries: int = 2,
                 min_interval: float = 0.5):
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, JupiterToken | None] = {}
        self._cache_lock = threading.Lock()
        self._quote_cache: dict[str, dict | None] = {}
        self._symbol_cache: dict[str, list | None] = {}
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("jupiter", self.min_interval).wait()

    def get(self, mint: str) -> JupiterToken | None:
        with self._cache_lock:
            if mint in self._cache:
                return self._cache[mint]
        query = urllib.parse.quote(mint, safe="")
        url = f"{JUPITER_BASE}/tokens/v2/search?query={query}"
        result: JupiterToken | None = None
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                result = parse_token(mint, payload)
                break
            except urllib.error.HTTPError as e:
                self.last_error = f"Jupiter HTTP {e.code}"
                if e.code == 429 and attempt < self.retries - 1:
                    time.sleep(5 * (attempt + 1))
                    continue
                break
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError, http.client.HTTPException) as e:
                self.last_error = f"Jupiter {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                break
        with self._cache_lock:
            self._cache[mint] = result

        return result

    def _get_json(self, url: str):
        """Throttled GET returning (status, payload-or-None)."""
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = f"Jupiter HTTP {e.code}"
                if e.code == 429 and attempt < self.retries - 1:
                    time.sleep(5 * (attempt + 1))
                    continue
                try:
                    body = json.loads(e.read().decode("utf-8"))
                except Exception:
                    body = None
                return e.code, body
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError, http.client.HTTPException) as e:
                self.last_error = f"Jupiter {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return None, None
        return None, None

    def quote_sell(self, mint: str, amount: int) -> dict | None:
        """Sell-route quote (token -> SOL) via Jupiter swap quote API.

        Verified live 2026-12-05 (keyless): routable tokens return
        200 with outAmount; unroutable ones return HTTP 400 with
        errorCode NO_ROUTES_FOUND. Returns {"routable": bool,
        "out_amount": str|None, "error_code": str|None} or None on
        transport failure. A quote proves a route exists; it is NOT
        a simulated transfer (a transfer hook could still block the
        real transaction).
        """
        key = f"{mint}:{amount}"
        with self._cache_lock:
            if key in self._quote_cache:
                return self._quote_cache[key]
        sol = "So11111111111111111111111111111111111111112"
        url = (f"{JUPITER_BASE}/swap/v1/quote?inputMint={mint}"
               f"&outputMint={sol}&amount={amount}&slippageBps=1000")
        status, payload = self._get_json(url)
        result: dict | None = None
        if status == 200 and isinstance(payload, dict):
            out = payload.get("outAmount")
            result = {"routable": bool(out and str(out) != "0"),
                      "out_amount": str(out) if out is not None else None,
                      "error_code": None}
        elif status == 400 and isinstance(payload, dict) \
                and payload.get("errorCode") == "NO_ROUTES_FOUND":
            result = {"routable": False, "out_amount": None,
                      "error_code": "NO_ROUTES_FOUND"}
        with self._cache_lock:
            self._quote_cache[key] = result

        return result

    def quote_sell_usdc(self, mint: str, amount: int) -> dict | None:
        """Sell quote (token -> USDC) for the exit-depth readout.

        Same quote API as quote_sell, output leg USDC instead of
        SOL, plus the priceImpactPct the API returns. Returns
        {"routable": bool, "out_amount": str|None,
         "price_impact_pct": float|None, "error_code": str|None}
        or None on transport failure. A quote proves a route
        exists; it is NOT a simulated transfer.
        """
        key = f"usdc:{mint}:{amount}"
        with self._cache_lock:
            if key in self._quote_cache:
                return self._quote_cache[key]
        url = (f"{JUPITER_BASE}/swap/v1/quote?inputMint={mint}"
               f"&outputMint={USDC_MINT}&amount={amount}&slippageBps=1000")
        status, payload = self._get_json(url)
        result: dict | None = None
        if status == 200 and isinstance(payload, dict):
            out = payload.get("outAmount")
            impact = payload.get("priceImpactPct")
            try:
                impact_f = float(impact) if impact is not None else None
            except (TypeError, ValueError):
                impact_f = None
            result = {"routable": bool(out and str(out) != "0"),
                      "out_amount": str(out) if out is not None else None,
                      "price_impact_pct": impact_f,
                      "error_code": None}
        elif status == 400 and isinstance(payload, dict) \
                and payload.get("errorCode") == "NO_ROUTES_FOUND":
            result = {"routable": False, "out_amount": None,
                      "price_impact_pct": None,
                      "error_code": "NO_ROUTES_FOUND"}
        with self._cache_lock:
            self._quote_cache[key] = result

        return result

    def search_symbol(self, symbol: str) -> list | None:
        """Tokens sharing a symbol (ticker-collision check).

        Returns [{"id", "symbol", "is_verified"}] or None on failure.
        """
        with self._cache_lock:
            if symbol in self._symbol_cache:
                return self._symbol_cache[symbol]
        query = urllib.parse.quote(symbol, safe="")
        status, payload = self._get_json(
            f"{JUPITER_BASE}/tokens/v2/search?query={query}")
        result: list | None = None
        if status == 200 and isinstance(payload, list):
            result = []
            for t in payload:
                if not isinstance(t, dict):
                    continue
                result.append({
                    "id": t.get("id"),
                    "symbol": t.get("symbol"),
                    "is_verified": (bool(t.get("isVerified"))
                                    if isinstance(t.get("isVerified"), bool)
                                    else None),
                })
        with self._cache_lock:
            self._symbol_cache[symbol] = result

        return result
