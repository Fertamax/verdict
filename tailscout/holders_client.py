"""Top-holders list for one token (stdlib only, read-only).

Primary source: the RugCheck report already fetched for the check
(`topHolders[]` with pct/insider, `knownAccounts` with {name, type}
tags, `markets[]` account keys). Labels come only from those tags
or from a market-account match; anything else stays unlabeled.
RugCheck is a third-party indexer: cite it as the source.

Fallback when RugCheck is unavailable: Solana RPC
`getTokenLargestAccounts` (up to 20 token accounts) +
`getTokenSupply` for the share math + `getMultipleAccounts`
(jsonParsed) to resolve each token account's owner wallet. The RPC
path has no known-account tags, so labels stay None and the insider
flag stays None (unknown, not False) — never invented.

Addresses are public on-chain data. Full addresses are carried in
the API payload; the web UI and the memo truncate them for display.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .exchange_wallets import exchange_label, is_exchange_wallet
from .pumpfun_client import USER_AGENT
from .rpc_config import HybridRpc
from .rugcheck_client import RugCheckData

HOLDERS_LIMIT = 20

_TYPE_LABELS = {
    "AMM": "Pool / LP account",
    "LOCKER": "Locker",
    "BURN": "Burn account",
    "CREATOR": "Creator",
}

# Nansen-style holder cohorts (calibration-references-2026-12-05.md
# section 1.2/6): concentration is read per cohort so pool, locker,
# burn and exchange-custody balances never pollute the "who can
# dump" number. Cohort comes only from RugCheck knownAccounts
# types (or a market-account match); anything else is "unlabeled"
# or, on the RPC path where no tags exist, None (unknown).
_TYPE_COHORTS = {
    "AMM": "pool_lp",
    "LOCKER": "locker",
    "BURN": "burn",
    "EXCHANGE": "exchange",
    "CEX": "exchange",
    "CREATOR": "creator",
}
_INFRA_COHORTS = {"pool_lp", "locker", "burn", "exchange"}


def _cohort_for(address: str | None, owner: str | None,
                known: dict, market_accounts: set[str]) -> str:
    """Cohort from RugCheck tags or a market match; never guessed.

    Precedence: RugCheck type tag (structural: pool/locker/burn/
    creator/exchange), then the curated public exchange list
    (tailscout.exchange_wallets, Solscan-verified), then a
    RugCheck name-only tag ("other_labeled"), then a market
    match, else "unlabeled".
    """
    for key in (address, owner):
        if not key:
            continue
        meta = known.get(key)
        if isinstance(meta, dict):
            cohort = _TYPE_COHORTS.get(str(meta.get("type", "")).upper())
            if cohort:
                return cohort
    if is_exchange_wallet(address) or is_exchange_wallet(owner):
        return "exchange"
    for key in (address, owner):
        if not key:
            continue
        meta = known.get(key)
        if isinstance(meta, dict) \
                and isinstance(meta.get("name"), str) \
                and meta["name"].strip():
            return "other_labeled"
    if (address in market_accounts) or (owner in market_accounts):
        return "pool_lp"
    return "unlabeled"


def _f(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def truncate_address(addr: str | None) -> str:
    """First 4 + last 4 chars for display; short strings pass through."""
    if not isinstance(addr, str) or not addr:
        return "unknown"
    if len(addr) <= 9:
        return addr
    return f"{addr[:4]}…{addr[-4:]}"


@dataclass
class HoldersData:
    mint: str
    holders: list[dict] = field(default_factory=list)
    total_holders: int | None = None  # RugCheck only
    source: str = "rugcheck"          # "rugcheck" | "solana-rpc"
    note: str | None = None

    def _share(self, n: int) -> float | None:
        pcts = [h["pct"] for h in self.holders[:n] if h.get("pct") is not None]
        return sum(pcts) if pcts else None

    def _cohorts(self, n: int = 10) -> dict | None:
        """Top-n share split by cohort, or None when tagging is
        incomplete. The RPC path tags only curated exchange
        wallets (cohort None elsewhere); a partial split would
        understate the ex-infrastructure figure, so any untagged
        top-n holder makes the split unknown instead."""
        out: dict[str, float] = {}
        seen = False
        for h in self.holders[:n]:
            cohort = h.get("cohort")
            pct = h.get("pct")
            if cohort is None:
                return None
            if pct is None:
                continue
            seen = True
            out[cohort] = out.get(cohort, 0.0) + pct
        return out if seen else None

    def _ex_infra(self, n: int = 10) -> float | None:
        """Top-n share held outside labeled infrastructure cohorts
        (pool/LP, locker, burn, exchange): the concentration that
        can actually move. None when cohort data is unavailable."""
        cohorts = self._cohorts(n)
        if cohorts is None:
            return None
        return sum(v for k, v in cohorts.items()
                   if k not in _INFRA_COHORTS)

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "holders": self.holders,
            "total_holders": self.total_holders,
            "top5_pct": self._share(5),
            "top10_pct": self._share(10),
            "top10_cohorts": self._cohorts(10),
            "top10_ex_infra_pct": self._ex_infra(10),
            "note": self.note,
        }


def _label_for(address: str | None, owner: str | None,
               known: dict, market_accounts: set[str]) -> str | None:
    """Honest label from RugCheck tags or a market-account match.

    RugCheck tags win; the curated public exchange list
    (tailscout.exchange_wallets) fills addresses RugCheck leaves
    untagged; a market match is last.
    """
    for key in (address, owner):
        if not key:
            continue
        meta = known.get(key)
        if isinstance(meta, dict):
            name = meta.get("name")
            if isinstance(name, str) and name.strip():
                return name.strip()
            label = _TYPE_LABELS.get(str(meta.get("type", "")).upper())
            if label:
                return label
    curated = exchange_label(address) or exchange_label(owner)
    if curated:
        return curated
    if (address in market_accounts) or (owner in market_accounts):
        return "Pool / LP account"
    return None


def from_rugcheck(rc: RugCheckData, limit: int = HOLDERS_LIMIT) -> HoldersData:
    """Normalize RugCheck topHolders into the holders payload. Pure."""
    known = rc.known_accounts if isinstance(rc.known_accounts, dict) else {}
    market_accounts: set[str] = set(rc.market_pubkeys or [])
    # market_pubkeys only carries pool pubkeys; vault accounts are not
    # kept on RugCheckData, so the market match covers pool accounts
    # RugCheck lists as holders under the pool pubkey itself.
    holders: list[dict] = []
    for rank, h in enumerate((rc.top_holders or [])[:limit], start=1):
        if not isinstance(h, dict):
            continue
        address = h.get("address") if isinstance(h.get("address"), str) else None
        owner = h.get("owner") if isinstance(h.get("owner"), str) else None
        holders.append({
            "rank": rank,
            "address": address,
            "owner": owner,
            "pct": _f(h.get("pct")),
            "label": _label_for(address, owner, known, market_accounts),
            "cohort": _cohort_for(address, owner, known, market_accounts),
            "insider": bool(h.get("insider")),
        })
    return HoldersData(
        mint=rc.mint,
        holders=holders,
        # getattr: total_holders lands with the round-4 rugcheck fields;
        # stay compatible with RugCheckData versions without it.
        total_holders=getattr(rc, "total_holders", None),
        source="rugcheck",
        note=None if holders else "RugCheck returned no holder list",
    )


def from_rpc(mint: str, largest: list[dict], owners: dict[str, str | None],
             supply_ui: float | None,
             limit: int = HOLDERS_LIMIT) -> HoldersData:
    """Build holders from RPC largest-accounts + resolved owners. Pure.

    `largest` entries: {"address", "uiAmount", ...} as returned by
    getTokenLargestAccounts. `owners` maps token account -> owner
    wallet (or None when unresolved). Shares are computed against
    `supply_ui`; without supply the pct stays None (unknown).
    """
    holders: list[dict] = []
    for rank, item in enumerate((largest or [])[:limit], start=1):
        if not isinstance(item, dict):
            continue
        address = item.get("address") if isinstance(item.get("address"), str) else None
        ui = _f(item.get("uiAmount"))
        pct = (ui / supply_ui * 100.0
               if ui is not None and supply_ui and supply_ui > 0 else None)
        owner = owners.get(address) if address else None
        # The RPC path has no tag source, except the curated
        # public exchange list: a curated owner is labeled
        # exchange custody; anything else stays unknown (None),
        # never "unlabeled" (no tags were read).
        curated = exchange_label(owner) or exchange_label(address)
        holders.append({
            "rank": rank,
            "address": address,
            "owner": owner,
            "pct": pct,
            "label": curated,
            "cohort": "exchange" if curated else None,
            "insider": None,  # unknown, not False
        })
    return HoldersData(
        mint=mint,
        holders=holders,
        total_holders=None,
        source="solana-rpc",
        note=None if holders else "RPC returned no largest accounts",
    )


class HoldersClient:
    """Holders fetcher: RugCheck first, Solana RPC fallback. Cached."""

    def __init__(self, rpc_url: str | None = None, timeout: int = 20,
                 retries: int = 3, min_interval: float = 1.0):
        # Hybrid RPC: Helius primary + public fallback when
        # HELIUS_API_KEY is set, public only otherwise
        # (rpc_config.py).
        self._rpc_client = HybridRpc(
            rpc_url, timeout=timeout, retries=retries,
            min_interval=min_interval, user_agent=USER_AGENT)
        self.rpc_url = self._rpc_client.url
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, HoldersData | None] = {}
        self._cache_lock = threading.Lock()
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        delta = time.monotonic() - self._last_call
        if delta < self.min_interval:
            time.sleep(self.min_interval - delta)
        self._last_call = time.monotonic()

    def _rpc(self, method: str, params: list) -> dict | None:
        """One hybrid JSON-RPC call, or None on failure.

        Helius primary with public fallback (rpc_config.py); the
        holders fallback treats an empty result as {} as before.
        """
        result = self._rpc_client.call(method, params)
        self.last_error = self._rpc_client.last_error
        if result is None:
            return None
        return result or {}

    def _from_rpc(self, mint: str) -> HoldersData | None:
        largest = self._rpc("getTokenLargestAccounts", [mint])
        if largest is None:
            return None
        values = largest.get("value") or []
        supply = self._rpc("getTokenSupply", [mint])
        supply_ui = _f(((supply or {}).get("value") or {}).get("uiAmount"))
        owners: dict[str, str | None] = {}
        addresses = [v.get("address") for v in values
                     if isinstance(v, dict) and isinstance(v.get("address"), str)]
        if addresses:
            accounts = self._rpc("getMultipleAccounts", [
                addresses, {"encoding": "jsonParsed", "commitment": "confirmed"}])
            infos = ((accounts or {}).get("value")) or []
            for addr, info in zip(addresses, infos):
                owner = None
                try:
                    owner = info["data"]["parsed"]["info"]["owner"]
                except (TypeError, KeyError):
                    owner = None
                owners[addr] = owner if isinstance(owner, str) else None
        data = from_rpc(mint, values, owners, supply_ui)
        # Name the endpoint that actually served the figures
        # ("solana-rpc-helius" / "solana-rpc-public") when a real
        # call succeeded; mocked/offline paths keep "solana-rpc".
        if self._rpc_client.last_source:
            data.source = self._rpc_client.last_source
        return data

    def get(self, mint: str, rugcheck: RugCheckData | None = None) -> HoldersData | None:
        """Holders for a mint (cached), or None when every source failed."""
        with self._cache_lock:
            if mint in self._cache:
                return self._cache[mint]
        data: HoldersData | None = None
        if rugcheck is not None and rugcheck.top_holders:
            data = from_rugcheck(rugcheck)
        if data is None:
            data = self._from_rpc(mint)
        with self._cache_lock:
            self._cache[mint] = data

        return data
