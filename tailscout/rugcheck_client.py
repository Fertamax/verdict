"""RugCheck public API client (stdlib only, read-only GET, no key).

Verified live 2026-12-04: GET https://api.rugcheck.xyz/v1/tokens/{mint}/report
returns HTTP 200 keyless for USDC/BONK/WIF; unknown mint returns HTTP 400.
Per-market `lp` objects carry `lpLockedPct`, `lpLockedUSD`, `baseUSD`,
`quoteUSD`; `topHolders[]` lists owners with `pct`; `knownAccounts` maps
addresses to {name, type} with types such as AMM and LOCKER.

LP-locked aggregation choice (documented): the token-level figure is the
liquidity-weighted average of per-market `lpLockedPct`, weighted by each
market's USD size (`baseUSD + quoteUSD`). Markets with no USD weight are
skipped. If no market has both a pct and a positive weight, the figure is
None (unknown) — never fabricated.

Ex-pool top-10: sum `pct` of the first 10 RugCheck top holders after
removing any holder whose token account (`address`) or `owner` appears in
`knownAccounts` with type AMM/LOCKER/BURN (case-insensitive) or matches a
market account (pubkey / liquidity / mint accounts) from `markets[]`.

RugCheck is a third-party indexer: cite it as the source wherever its
figures are shown; never present them as CoinGecko data.

Creator rug history (verified live 2026-12-05): the report's `risks`
array can carry a "Creator history of rugged tokens" danger risk
(RugCheck's classification of the creator-field wallet's earlier
tokens; cut-offs unpublished). Parsed as `creator_rug_history`
(True when present, None otherwise — absence is not a clean bill).
The per-token `rugged` boolean and per-entry `rugged` flags in
`creatorTokens` were never observed True live (24 reports incl.
LIBRA, 2026-12-05); `creatorTokens` entries carry only
mint/marketCap/createdAt.
"""

from __future__ import annotations

import json
import http.client
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .exchange_wallets import is_exchange_wallet
from .rate_limit import shared_limiter

RUGCHECK_BASE = "https://api.rugcheck.xyz/v1"
USER_AGENT = "tailscout/0.1 (+https://github.com/Fertamax)"

_EXCLUDED_TYPES = {"AMM", "LOCKER", "BURN"}
_MARKET_ACCOUNT_KEYS = (
    "pubkey", "liquidityA", "liquidityB", "mintAAccount", "mintBAccount",
    "liquidityAAccount", "liquidityBAccount",
)


def _f(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass
class RugCheckData:
    mint: str
    lp_locked_pct: float | None = None
    lp_markets_used: int = 0
    lp_total_weight_usd: float = 0.0
    top_holders: list[dict] = field(default_factory=list)
    known_accounts: dict = field(default_factory=dict)
    top10_raw_pct: float | None = None
    top10_ex_pool_pct: float | None = None
    # Top-10 cohort split (same cohort rules as holders_client):
    # share per labeled cohort over the first 10 topHolders, the
    # share outside labeled infrastructure (pool/locker/burn/
    # exchange), and the total labeled share. None when the
    # report carries no topHolders. Labels come only from
    # RugCheck knownAccounts tags or a market-account match.
    top10_cohorts: dict | None = None
    top10_ex_infra_pct: float | None = None
    top10_labeled_pct: float | None = None
    holders_excluded: int = 0
    score_normalised: float | None = None
    total_market_liquidity: float | None = None
    # Lock quality (risk-references R2): burned vs time-locked vs expiry.
    supply: float | None = None
    token_program: str | None = None
    burned_pct: float | None = None  # liquidity-weighted burned LP %
    locked_usd: float = 0.0          # sum of markets lp.lpLockedUSD
    lockers_present: bool = False
    lockers_count: int = 0
    time_locked_usd: float = 0.0     # lockers with unlockDate in future
    expired_lock_usd: float = 0.0    # lockers with unlockDate in past
    no_expiry_lock_usd: float = 0.0  # lockers with unlockDate == 0/absent
    earliest_unlock_ts: int | None = None  # min future unlockDate
    soon_unlock_usd: float = 0.0     # expired + unlocking within 7 days
    # Insider/cluster networks (R3) and metadata mutability (R7).
    insider_total_pct: float | None = None
    insider_networks_count: int = 0
    metadata_mutable: bool | None = None
    # Per-market side reserves (round-2 gap: single-sided pools).
    # GT pool attrs carry no per-side reserves; RugCheck markets[].lp
    # carries baseUSD/quoteUSD. market_pubkeys is kept on the object
    # for membership tests but serialized as a count only (BONK has
    # 1,286 markets — the full list would bloat output JSON).
    market_pubkeys: list[str] = field(default_factory=list)
    single_sided_pools: list[str] = field(default_factory=list)
    near_single_sided_pools: list[str] = field(default_factory=list)
    # Locker cliff concentration (round-2 gap: lock permissions are
    # NOT exposed by RugCheck — only type + unlockDate + usdcLocked).
    locker_types: list[str] = field(default_factory=list)
    total_locker_usd: float = 0.0
    cliff_share_pct: float | None = None  # max single-date share of locker USD
    cliff_unlock_ts: int | None = None
    cliff_usd: float = 0.0
    # Raw locker entries (key = lock account for Jupiter/Streamflow,
    # LP mint for Raydium AMM v4 aggregates; verified live 2026-12-05).
    # Consumed by tailscout.locker_client to read cancel/recipient
    # permissions from the lock accounts themselves via Solana RPC.
    lockers: list[dict] = field(default_factory=list)
    # Creator fields (creator-history rule): `creator` is the creator
    # FIELD (rotation-blind); `creatorTokens` was null on every token
    # probed live 2026-12-04. Count excludes this mint; rugged flags
    # only when entries carry them. See tailscout.creator_client.
    creator: str | None = None
    creator_tokens_count: int | None = None
    creator_tokens_rugged: bool | None = None
    # "Creator history of rugged tokens" danger risk in the report's
    # risks array (verified live 2026-12-05 on QEPE + 4 sibling
    # tokens by creator FcSCwPNo...: name "Creator history of rugged
    # tokens", level "danger", score 105600). True only when the
    # risk is present; absence stays None, never False: RugCheck
    # does not publish its rugged-classification cut-offs, the check
    # appears to run only once creatorTokens is populated, and a
    # clean-looking report proves nothing (fresh creator wallets
    # reset the visible history). Creator-FIELD keyed (rotation-
    # blind), same caveat as creator_tokens_count.
    creator_rug_history: bool | None = None
    # Creator wallet balance as % of supply (creatorBalance /
    # token.supply, both raw units). Cross-verified 2026-12-05
    # against Jupiter audit devBalancePercentage on BONK (exact
    # match). Feeds dev_holding when GT lacks the field.
    creator_balance_pct: float | None = None
    # Number of markets RugCheck lists for the token. 0 means the
    # source publishes no market data for this token (e.g. PYUSD,
    # verified live 2026-12-05), distinct from a fetch failure.
    markets_count: int = 0
    # Round-4 fields (risk-references-round4): holder/LP-provider
    # counts and the largest single non-pool holder. RugCheck
    # reports totalHolders=0 for tokens it has not indexed (PYUSD,
    # verified live 2026-12-05), so 0 is kept raw here and the
    # holder_count rule treats it as unpublished.
    total_holders: int | None = None
    total_lp_providers: int | None = None
    top1_ex_pool_pct: float | None = None
    jup_verified: bool | None = None
    rugged: bool | None = None  # this token, per RugCheck
    source: str = "rugcheck"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "lp_locked_pct": self.lp_locked_pct,
            "lp_markets_used": self.lp_markets_used,
            "top10_raw_pct": self.top10_raw_pct,
            "top10_ex_pool_pct": self.top10_ex_pool_pct,
            "top10_cohorts": self.top10_cohorts,
            "top10_ex_infra_pct": self.top10_ex_infra_pct,
            "top10_labeled_pct": self.top10_labeled_pct,
            "holders_excluded": self.holders_excluded,
            "score_normalised": self.score_normalised,
            "total_market_liquidity": self.total_market_liquidity,
            "token_program": self.token_program,
            "burned_pct": self.burned_pct,
            "locked_usd": self.locked_usd,
            "lockers_present": self.lockers_present,
            "lockers_count": self.lockers_count,
            "time_locked_usd": self.time_locked_usd,
            "expired_lock_usd": self.expired_lock_usd,
            "no_expiry_lock_usd": self.no_expiry_lock_usd,
            "earliest_unlock_ts": self.earliest_unlock_ts,
            "soon_unlock_usd": self.soon_unlock_usd,
            "insider_total_pct": self.insider_total_pct,
            "insider_networks_count": self.insider_networks_count,
            "metadata_mutable": self.metadata_mutable,
            "markets_count": len(self.market_pubkeys),
            "single_sided_pools": self.single_sided_pools,
            "near_single_sided_pools": self.near_single_sided_pools,
            "locker_types": self.locker_types,
            "total_locker_usd": self.total_locker_usd,
            "cliff_share_pct": self.cliff_share_pct,
            "cliff_unlock_ts": self.cliff_unlock_ts,
            "cliff_usd": self.cliff_usd,
            "lockers": self.lockers,
            "creator": self.creator,
            "creator_tokens_count": self.creator_tokens_count,
            "creator_tokens_rugged": self.creator_tokens_rugged,
            "creator_rug_history": self.creator_rug_history,
            "creator_balance_pct": self.creator_balance_pct,
            "total_holders": self.total_holders,
            "total_lp_providers": self.total_lp_providers,
            "top1_ex_pool_pct": self.top1_ex_pool_pct,
            "jup_verified": self.jup_verified,
            "rugged": self.rugged,
        }


def has_creator_rug_history(report: dict) -> bool:
    """True when the report's risks flag a creator rug history.

    Live risk name (2026-12-05): "Creator history of rugged
    tokens" (level danger). Matched on normalized name containing
    both "creator" and "rugged" so minor wording drift still
    counts; RugCheck tunes names/weights over time. This is
    RugCheck's own classification of the creator FIELD wallet's
    earlier tokens; its cut-offs are not published, and the
    per-token `rugged` flag did not fire even on LIBRA (verified
    live 2026-12-05), so presence is a strong third-party signal,
    absence is no signal at all.
    """
    risks = report.get("risks")
    if not isinstance(risks, list):
        return False
    for risk in risks:
        if not isinstance(risk, dict):
            continue
        name = str(risk.get("name") or "").lower()
        if "creator" in name and "rugged" in name:
            return True
    return False


def excluded_accounts(report: dict) -> set[str]:
    """Pool/locker/burn accounts that must not count as holders."""
    out: set[str] = set()
    known = report.get("knownAccounts") or {}
    if isinstance(known, dict):
        for addr, meta in known.items():
            if isinstance(meta, dict) and str(meta.get("type", "")).upper() in _EXCLUDED_TYPES:
                out.add(str(addr))
    for market in report.get("markets") or []:
        if not isinstance(market, dict):
            continue
        for key in _MARKET_ACCOUNT_KEYS:
            val = market.get(key)
            if isinstance(val, str) and val:
                out.add(val)
    return out


def weighted_lp_locked_pct(report: dict) -> tuple[float | None, int, float]:
    """Liquidity-weighted average of markets[].lp.lpLockedPct.

    Weight = baseUSD + quoteUSD (market USD size). Returns
    (pct, markets_used, total_weight_usd); pct is None when no market
    has both a pct and a positive weight.
    """
    num = den = 0.0
    used = 0
    for market in report.get("markets") or []:
        if not isinstance(market, dict):
            continue
        lp = market.get("lp") or {}
        pct = _f(lp.get("lpLockedPct"))
        weight = (_f(lp.get("baseUSD")) or 0.0) + (_f(lp.get("quoteUSD")) or 0.0)
        if pct is None or weight <= 0:
            continue
        num += pct * weight
        den += weight
        used += 1
    if den <= 0:
        return None, 0, 0.0
    return num / den, used, den


def weighted_burned_pct(report: dict) -> float | None:
    """Liquidity-weighted burned LP % across markets.

    Per market, burned fraction = (lpTotalSupply - lpCurrentSupply) /
    lpTotalSupply (LP tokens minted then burned reduce current supply;
    verified live 2026-12-04 on BONK's largest market: total 100,
    current 0, lpLockedPct 100). Same USD weights as
    weighted_lp_locked_pct. None when no market carries both supplies.
    """
    num = den = 0.0
    for market in report.get("markets") or []:
        if not isinstance(market, dict):
            continue
        lp = market.get("lp") or {}
        total = _f(lp.get("lpTotalSupply"))
        current = _f(lp.get("lpCurrentSupply"))
        weight = (_f(lp.get("baseUSD")) or 0.0) + (_f(lp.get("quoteUSD")) or 0.0)
        if total is None or current is None or total <= 0 or weight <= 0:
            continue
        burned = max(0.0, (total - current) / total * 100.0)
        num += burned * weight
        den += weight
    if den <= 0:
        return None
    return num / den


def _locker_entries(report: dict) -> list[dict]:
    """Raw RugCheck `lockers` entries as a list, for locker_client.

    The dict key is the lock account address for Jupiter Lock and
    Streamflow (verified live 2026-12-05 on BONK: key account owner
    is the locker program and parses against the program layout),
    and the LP mint for Raydium AMM v4 per-market aggregates
    (key account is an 82-byte SPL mint; tokenAccount is the zero
    pubkey). Entries carry only {programID, tokenAccount, owner,
    uri, unlockDate, usdcLocked, type} — permissions live in the
    lock accounts, not in this report.
    """
    lockers = report.get("lockers") or {}
    out: list[dict] = []
    if not isinstance(lockers, dict):
        return out
    for key, entry in lockers.items():
        if not isinstance(entry, dict):
            continue
        unlock = entry.get("unlockDate")
        out.append({
            "key": str(key),
            "program_id": entry.get("programID"),
            "token_account": entry.get("tokenAccount"),
            "unlock_ts": int(unlock) if isinstance(unlock, (int, float)) else 0,
            "usdc_locked": _f(entry.get("usdcLocked")) or 0.0,
            "type": entry.get("type"),
        })
    return out


def _locker_summary(report: dict, now_ts: float) -> dict:
    """Classify RugCheck `lockers` entries by unlockDate vs now.

    unlockDate is a unix timestamp; 0/absent means no expiry recorded.
    soon = expired + unlocking within 7 days.

    Also computes cliff concentration: the largest share of total
    locker USD unlocking on a single future date. RugCheck locker
    entries expose only {programID, tokenAccount, owner, uri,
    unlockDate, usdcLocked, type} (verified live 2026-12-04) — lock
    cancel/recipient-change permissions are NOT in the report.
    """
    lockers = report.get("lockers") or {}
    out = {
        "lockers_present": isinstance(lockers, dict) and len(lockers) > 0,
        "lockers_count": 0,
        "time_locked_usd": 0.0,
        "expired_lock_usd": 0.0,
        "no_expiry_lock_usd": 0.0,
        "earliest_unlock_ts": None,
        "soon_unlock_usd": 0.0,
        "locker_types": [],
        "total_locker_usd": 0.0,
        "cliff_share_pct": None,
        "cliff_unlock_ts": None,
        "cliff_usd": 0.0,
    }
    if not isinstance(lockers, dict):
        return out
    week = 7 * 86400
    types: set[str] = set()
    by_date: dict[int, float] = {}
    for entry in lockers.values():
        if not isinstance(entry, dict):
            continue
        out["lockers_count"] += 1
        if entry.get("type"):
            types.add(str(entry["type"]))
        usd = _f(entry.get("usdcLocked")) or 0.0
        out["total_locker_usd"] += usd
        unlock = entry.get("unlockDate")
        unlock = int(unlock) if isinstance(unlock, (int, float)) else 0
        if unlock <= 0:
            out["no_expiry_lock_usd"] += usd
        elif unlock <= now_ts:
            out["expired_lock_usd"] += usd
            out["soon_unlock_usd"] += usd
        else:
            out["time_locked_usd"] += usd
            by_date[unlock] = by_date.get(unlock, 0.0) + usd
            if unlock - now_ts <= week:
                out["soon_unlock_usd"] += usd
            if out["earliest_unlock_ts"] is None or unlock < out["earliest_unlock_ts"]:
                out["earliest_unlock_ts"] = unlock
    out["locker_types"] = sorted(types)
    if by_date and out["total_locker_usd"] > 0:
        cliff_ts, cliff_usd = max(by_date.items(), key=lambda kv: kv[1])
        out["cliff_unlock_ts"] = cliff_ts
        out["cliff_usd"] = cliff_usd
        out["cliff_share_pct"] = cliff_usd / out["total_locker_usd"] * 100.0
    return out


# Near-zero side share for single-sided detection (PROPOSAL line —
# sources describe the LIBRA pattern qualitatively: no quote asset).
NEAR_SINGLE_SIDED_SHARE = 0.001  # 0.1% of combined side USD


def _market_sides(report: dict) -> tuple[list[str], list[str], list[str]]:
    """Per-market side reserves from markets[].lp baseUSD/quoteUSD.

    Returns (market_pubkeys, single_sided, near_single_sided).
    Single-sided = one side exactly 0 while the other holds value
    (LIBRA pattern: pool holds only the token, no SOL/USDC).
    Near-single-sided = smaller side < 0.1% of combined USD
    (PROPOSAL line). Markets missing either side field are skipped.
    """
    pubkeys: list[str] = []
    single: list[str] = []
    near: list[str] = []
    for market in report.get("markets") or []:
        if not isinstance(market, dict):
            continue
        pubkey = market.get("pubkey")
        if not isinstance(pubkey, str) or not pubkey:
            continue
        pubkeys.append(pubkey)
        lp = market.get("lp") or {}
        base = _f(lp.get("baseUSD"))
        quote = _f(lp.get("quoteUSD"))
        if base is None or quote is None:
            continue
        total = base + quote
        if total <= 0:
            continue
        smaller = min(base, quote)
        if smaller <= 0:
            single.append(pubkey)
        elif smaller / total < NEAR_SINGLE_SIDED_SHARE:
            near.append(pubkey)
    return pubkeys, single, near


def _insider_total_pct(report: dict, supply: float | None) -> tuple[float | None, int]:
    """Sum of insiderNetworks currentHolding as % of token supply.

    Returns (pct, networks_count); pct None when the field is absent
    or supply is unknown. An empty list is a real 0.0 (none detected).
    """
    nets = report.get("insiderNetworks")
    if not isinstance(nets, list):
        return None, 0
    if supply is None or supply <= 0:
        return None, len(nets)
    total = 0.0
    for net in nets:
        if isinstance(net, dict):
            total += _f(net.get("currentHolding")) or 0.0
    return total / supply * 100.0, len(nets)


def parse_report(report: dict, now_ts: float | None = None) -> RugCheckData:
    """Normalize a RugCheck /report payload. Pure function, no network."""
    now_ts = time.time() if now_ts is None else now_ts
    mint = str(report.get("mint") or "")
    lp_pct, used, weight = weighted_lp_locked_pct(report)
    supply = _f((report.get("token") or {}).get("supply"))
    lockers = _locker_summary(report, now_ts)
    insider_pct, insider_count = _insider_total_pct(report, supply)
    meta = report.get("tokenMeta") or {}
    metadata_mutable = meta.get("mutable")
    metadata_mutable = (bool(metadata_mutable)
                        if isinstance(metadata_mutable, bool) else None)
    locked_usd = sum(
        (_f((m.get("lp") or {}).get("lpLockedUSD")) or 0.0)
        for m in report.get("markets") or [] if isinstance(m, dict))
    market_pubkeys, single_sided, near_single = _market_sides(report)

    holders: list[dict] = []
    for h in report.get("topHolders") or []:
        if not isinstance(h, dict):
            continue
        holders.append({
            "address": h.get("address"),
            "owner": h.get("owner"),
            "pct": _f(h.get("pct")),
            "insider": bool(h.get("insider")),
        })

    creator_raw = report.get("creator")
    creator = creator_raw if isinstance(creator_raw, str) and creator_raw else None
    ctokens = report.get("creatorTokens")
    ct_count: int | None = None
    ct_rugged: bool | None = None
    if isinstance(ctokens, list):
        ct_count = 0
        rugged_any = False
        rugged_seen = False
        for entry in ctokens:
            entry_mint = None
            if isinstance(entry, dict):
                entry_mint = entry.get("mint") or entry.get("address")
                if isinstance(entry.get("rugged"), bool):
                    rugged_seen = True
                    rugged_any = rugged_any or entry["rugged"]
            elif isinstance(entry, str):
                entry_mint = entry
            if entry_mint != mint:
                ct_count += 1
        if rugged_seen:
            ct_rugged = rugged_any
    rugged_raw = report.get("rugged")
    rugged = bool(rugged_raw) if isinstance(rugged_raw, bool) else None
    creator_balance = _f(report.get("creatorBalance"))
    creator_balance_pct = (
        creator_balance / supply * 100.0
        if creator_balance is not None and supply is not None and supply > 0
        else None)

    excl = excluded_accounts(report)
    kept = [h for h in holders
            if h.get("address") not in excl and h.get("owner") not in excl]
    raw10 = [h["pct"] for h in holders[:10] if h.get("pct") is not None]
    ex10 = [h["pct"] for h in kept[:10] if h.get("pct") is not None]
    kept_pcts = [h["pct"] for h in kept if h.get("pct") is not None]
    top1_ex = max(kept_pcts) if kept_pcts else None

    # Top-10 cohort split (mirrors holders_client cohort rules so
    # the rule reason and the holders panel never disagree).
    _type_cohorts = {"AMM": "pool_lp", "LOCKER": "locker",
                     "BURN": "burn", "EXCHANGE": "exchange",
                     "CEX": "exchange", "CREATOR": "creator"}
    _infra = {"pool_lp", "locker", "burn", "exchange"}
    known = report.get("knownAccounts") or {}
    if not isinstance(known, dict):
        known = {}
    market_set = set(market_pubkeys or [])
    cohorts: dict[str, float] = {}
    for h in holders[:10]:
        pct = h.get("pct")
        if pct is None:
            continue
        # Precedence mirrors holders_client._cohort_for: RugCheck
        # type tag, then the curated public exchange list
        # (tailscout.exchange_wallets), then a name-only tag,
        # then a market match, else unlabeled.
        cohort = None
        for key in (h.get("address"), h.get("owner")):
            if not key:
                continue
            meta = known.get(key)
            if isinstance(meta, dict):
                mapped = _type_cohorts.get(
                    str(meta.get("type", "")).upper())
                if mapped:
                    cohort = mapped
                    break
        if cohort is None and (is_exchange_wallet(h.get("address"))
                               or is_exchange_wallet(h.get("owner"))):
            cohort = "exchange"
        if cohort is None:
            for key in (h.get("address"), h.get("owner")):
                if not key:
                    continue
                meta = known.get(key)
                if isinstance(meta, dict) \
                        and isinstance(meta.get("name"), str) \
                        and meta["name"].strip():
                    cohort = "other_labeled"
                    break
        if cohort is None and (
                h.get("address") in market_set
                or h.get("owner") in market_set):
            cohort = "pool_lp"
        if cohort is None:
            cohort = "unlabeled"
        cohorts[cohort] = cohorts.get(cohort, 0.0) + pct
    top10_cohorts = cohorts if cohorts else None
    top10_ex_infra = (sum(v for k, v in cohorts.items()
                          if k not in _infra)
                      if cohorts else None)
    top10_labeled = (sum(v for k, v in cohorts.items()
                         if k != "unlabeled")
                     if cohorts else None)

    def _count(value) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return None

    verification = report.get("verification") or {}
    jup_verified = (verification.get("jup_verified")
                    if isinstance(verification, dict) else None)
    jup_verified = (bool(jup_verified)
                    if isinstance(jup_verified, bool) else None)

    return RugCheckData(
        mint=mint,
        lp_locked_pct=lp_pct,
        lp_markets_used=used,
        lp_total_weight_usd=weight,
        top_holders=holders,
        known_accounts=report.get("knownAccounts") or {},
        top10_raw_pct=sum(raw10) if raw10 else None,
        top10_ex_pool_pct=sum(ex10) if ex10 else None,
        top10_cohorts=top10_cohorts,
        top10_ex_infra_pct=top10_ex_infra,
        top10_labeled_pct=top10_labeled,
        holders_excluded=len(holders) - len(kept),
        score_normalised=_f(report.get("score_normalised")),
        total_market_liquidity=_f(report.get("totalMarketLiquidity")),
        supply=supply,
        token_program=report.get("tokenProgram"),
        burned_pct=weighted_burned_pct(report),
        locked_usd=locked_usd,
        lockers_present=lockers["lockers_present"],
        lockers_count=lockers["lockers_count"],
        time_locked_usd=lockers["time_locked_usd"],
        expired_lock_usd=lockers["expired_lock_usd"],
        no_expiry_lock_usd=lockers["no_expiry_lock_usd"],
        earliest_unlock_ts=lockers["earliest_unlock_ts"],
        soon_unlock_usd=lockers["soon_unlock_usd"],
        insider_total_pct=insider_pct,
        insider_networks_count=insider_count,
        metadata_mutable=metadata_mutable,
        market_pubkeys=market_pubkeys,
        single_sided_pools=single_sided,
        near_single_sided_pools=near_single,
        locker_types=lockers["locker_types"],
        total_locker_usd=lockers["total_locker_usd"],
        cliff_share_pct=lockers["cliff_share_pct"],
        cliff_unlock_ts=lockers["cliff_unlock_ts"],
        cliff_usd=lockers["cliff_usd"],
        lockers=_locker_entries(report),
        creator=creator,
        creator_tokens_count=ct_count,
        creator_tokens_rugged=ct_rugged,
        creator_rug_history=(True if has_creator_rug_history(report)
                             else None),
        creator_balance_pct=creator_balance_pct,
        markets_count=len(report.get("markets") or []),
        total_holders=_count(report.get("totalHolders")),
        total_lp_providers=_count(report.get("totalLPProviders")),
        top1_ex_pool_pct=top1_ex,
        jup_verified=jup_verified,
        rugged=rugged,
    )


class RugCheckClient:
    """Sequential, throttled, cached RugCheck fetcher. Read-only GET."""

    def __init__(self, timeout: int = 20, retries: int = 2,
                 min_interval: float = 1.0):
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, RugCheckData | None] = {}
        self._cache_lock = threading.Lock()
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("rugcheck", self.min_interval).wait()

    def fetch_report(self, mint: str) -> dict | None:
        """Raw /report JSON, or None on any failure (never fabricated)."""
        url = f"{RUGCHECK_BASE}/tokens/{mint}/report"
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = f"HTTP {e.code} for {mint}"
                if e.code == 429 and attempt < self.retries - 1:
                    wait = int(e.headers.get("Retry-After", "10") or 10)
                    time.sleep(min(wait, 60))
                    continue
                return None  # 400/404/429-exhausted: token unknown or limited
            except (urllib.error.URLError, TimeoutError, ValueError, OSError, http.client.HTTPException) as e:
                self.last_error = f"{type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return None
        return None

    def get(self, mint: str) -> RugCheckData | None:
        """Parsed RugCheckData for a mint (cached), or None on failure."""
        with self._cache_lock:
            if mint in self._cache:
                return self._cache[mint]
        report = self.fetch_report(mint)
        data = parse_report(report) if report is not None else None
        with self._cache_lock:
            self._cache[mint] = data

        return data
