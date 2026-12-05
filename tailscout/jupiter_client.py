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
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .pumpfun_client import USER_AGENT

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
    )


class JupiterClient:
    """Throttled, cached Jupiter token fetcher. Read-only GET."""

    def __init__(self, timeout: int = 20, retries: int = 2,
                 min_interval: float = 0.5):
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, JupiterToken | None] = {}
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        delta = time.monotonic() - self._last_call
        if delta < self.min_interval:
            time.sleep(self.min_interval - delta)
        self._last_call = time.monotonic()

    def get(self, mint: str) -> JupiterToken | None:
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
                    OSError) as e:
                self.last_error = f"Jupiter {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                break
        self._cache[mint] = result
        return result
