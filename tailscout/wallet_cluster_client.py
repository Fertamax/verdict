"""Hidden-wallet signals from bounded RPC reads (WS2, 2026-12-06).

Two sampled signals over the token's top non-infrastructure
holders (owners from tailscout.holders_client):

- Wallet age (fresh-wallet share): a holder wallet's first
  on-chain transaction time, found by paging
  getSignaturesForAddress backward (100 per page, bounded: 2
  pages on the public RPC, 10 on the Helius path). Resolution
  is honest about bounds: genesis reached (a short page) gives
  the true first-transaction time; an oldest-seen signature
  already older than 7 days proves "not fresh" without genesis;
  anything else stays unresolved and is counted, never guessed.
- First funder (same-funder cluster): when genesis is reached,
  the earliest transactions are read for the account whose
  lamports funded the wallet (balance-diff: the wallet gained
  lamports while another account lost them). Holders sharing
  one funder are a coordinated cluster candidate. Funders on
  the curated exchange list (tailscout.exchange_wallets) are
  counted separately: exchange withdrawals fund many unrelated
  wallets, so they are not a cluster signal.

Why top holders, not launch buyers: pumpdata's launch record
publishes no bundle wallet list (verified live 2026-12-06:
bundle_at_creation carries only buyers_first_10s, supply_share,
top_buyer, top_buyer_share), so launch-buyer funding cannot be
read for pump.fun launches without a full signature scan per
token. Top-holder clustering covers the same weakness (hidden
concentration) on data already fetched.

Everything is bounded and cached per mint; any failure degrades
to unresolved counts, never fabricated figures. Sources name
the RPC endpoint that served them (rpc_config.py hybrid).
"""

from __future__ import annotations

import concurrent.futures
import threading
import time
from dataclasses import dataclass, field

from .exchange_wallets import is_exchange_wallet
from .pumpfun_client import USER_AGENT
from .rpc_config import HybridRpc

SAMPLE_HOLDERS = 6
SIG_PAGE_SIZE = 100
MAX_AGE_PAGES_PUBLIC = 2     # 200 signatures per wallet
MAX_AGE_PAGES_HELIUS = 10    # 1,000 signatures per wallet
MAX_FUNDER_TXS = 2
MAX_PARALLEL_WALLETS = 3
FRESH_7D = 7 * 86400
FRESH_24H = 86400
_INFRA_COHORTS = {"pool_lp", "locker", "burn", "exchange"}


def _f(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def age_from_signatures(sigs: list[dict], genesis: bool,
                        now_ts: float) -> dict:
    """Wallet-age read from collected signatures (pure).

    `sigs` are signature entries (any order) with blockTime;
    `genesis` says paging reached the wallet's first transaction.
    Returns {first_ts, resolved, fresh_7d, fresh_24h} where the
    fresh flags are True/False only when resolved, else None.
    A wallet is resolved-not-fresh when the oldest seen signature
    is already older than 7 days (a lower bound on age).
    """
    times = [s.get("blockTime") for s in sigs or []
             if isinstance(s, dict)
             and isinstance(s.get("blockTime"), (int, float))]
    if not times:
        return {"first_ts": None, "resolved": False,
                "fresh_7d": None, "fresh_24h": None}
    oldest = min(times)
    if genesis:
        return {"first_ts": oldest, "resolved": True,
                "fresh_7d": (now_ts - oldest) < FRESH_7D,
                "fresh_24h": (now_ts - oldest) < FRESH_24H}
    if now_ts - oldest > FRESH_7D:
        return {"first_ts": None, "resolved": True,
                "fresh_7d": False, "fresh_24h": False}
    return {"first_ts": None, "resolved": False,
            "fresh_7d": None, "fresh_24h": None}


def funder_from_tx(tx_result: dict | None, addr: str) -> str | None:
    """Funding account in one tx by lamport balance-diff (pure).

    Returns the account that lost the most lamports in a tx where
    `addr` gained lamports, or None. The fee payer loses the fee
    in every tx, so the candidate must lose more than the fee
    alone would explain is not knowable here; the largest loser
    is used and the rule wording says "first funder (largest
    lamport source in the wallet's earliest transactions)".
    """
    if not isinstance(tx_result, dict) or not tx_result:
        return None
    meta = tx_result.get("meta") or {}
    if meta.get("err") is not None:
        return None
    message = (tx_result.get("transaction") or {}).get("message") or {}
    keys = message.get("accountKeys") or []
    pubkeys = [k.get("pubkey") if isinstance(k, dict) else k
               for k in keys]
    pre = meta.get("preBalances") or []
    post = meta.get("postBalances") or []
    if addr not in pubkeys:
        return None
    i = pubkeys.index(addr)
    if i >= len(pre) or i >= len(post):
        return None
    gained = (post[i] or 0) - (pre[i] or 0)
    if gained <= 0:
        return None
    best, best_loss = None, 0
    for j, key in enumerate(pubkeys):
        if j == i or j >= len(pre) or j >= len(post) \
                or not isinstance(key, str):
            continue
        loss = (pre[j] or 0) - (post[j] or 0)
        if loss > best_loss:
            best, best_loss = key, loss
    return best


def aggregate_cluster(sample: list[dict]) -> dict:
    """Cluster figures from per-holder reads (pure).

    Each sample entry: {owner, pct, age: {...}, funder}. Shares
    are supply percentages summed over the sampled holders.
    Exchange funders are reported separately and never count as
    a cluster.
    """
    sampled_share = sum(e["pct"] for e in sample
                        if e.get("pct") is not None)
    age_resolved = [e for e in sample if (e.get("age") or {}).get("resolved")]
    fresh_7d = sum(e["pct"] for e in age_resolved
                   if e["age"].get("fresh_7d") and e.get("pct") is not None)
    fresh_24h = sum(e["pct"] for e in age_resolved
                    if e["age"].get("fresh_24h") and e.get("pct") is not None)
    funder_resolved = [e for e in sample if e.get("funder")]
    exchange_funded = sum(
        e["pct"] for e in funder_resolved
        if is_exchange_wallet(e["funder"]) and e.get("pct") is not None)
    clusters: dict[str, dict] = {}
    for e in funder_resolved:
        funder = e["funder"]
        if funder == e.get("owner") or is_exchange_wallet(funder):
            continue
        c = clusters.setdefault(funder, {"share": 0.0, "wallets": 0})
        c["share"] += e["pct"] or 0.0
        c["wallets"] += 1
    largest = max(clusters.values(), key=lambda c: c["share"],
                  default=None)
    return {
        "sampled_holders": len(sample),
        "sampled_share_pct": sampled_share if sample else None,
        "age_resolved": len(age_resolved),
        "fresh_7d_share_pct": fresh_7d if age_resolved else None,
        "fresh_24h_share_pct": fresh_24h if age_resolved else None,
        "funder_resolved": len(funder_resolved),
        "largest_funder_share_pct": (largest["share"] if largest else 0.0)
        if funder_resolved else None,
        "largest_funder_wallets": largest["wallets"] if largest else 0,
        "exchange_funded_share_pct": exchange_funded
        if funder_resolved else None,
    }


@dataclass
class ClusterData:
    mint: str
    sampled_holders: int = 0
    sampled_share_pct: float | None = None
    age_resolved: int = 0
    fresh_7d_share_pct: float | None = None
    fresh_24h_share_pct: float | None = None
    funder_resolved: int = 0
    largest_funder_share_pct: float | None = None
    largest_funder_wallets: int = 0
    exchange_funded_share_pct: float | None = None
    source: str = "solana-rpc-wallet-cluster"
    note: str | None = None

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "sampled_holders": self.sampled_holders,
            "sampled_share_pct": self.sampled_share_pct,
            "age_resolved": self.age_resolved,
            "fresh_7d_share_pct": self.fresh_7d_share_pct,
            "fresh_24h_share_pct": self.fresh_24h_share_pct,
            "funder_resolved": self.funder_resolved,
            "largest_funder_share_pct": self.largest_funder_share_pct,
            "largest_funder_wallets": self.largest_funder_wallets,
            "exchange_funded_share_pct": self.exchange_funded_share_pct,
            "note": self.note,
        }


def sample_holders(holders, limit: int = SAMPLE_HOLDERS) -> list[dict]:
    """Top non-infrastructure holders to sample (pure).

    `holders` is a HoldersData or dict with a holders list.
    Infrastructure cohorts (pool/locker/burn/exchange) are
    excluded; on the RPC path cohort is None (untagged), which
    counts as a candidate because no tag source exists there.
    """
    rows = []
    if isinstance(holders, dict):
        rows = holders.get("holders") or []
    elif holders is not None:
        rows = getattr(holders, "holders", []) or []
    out = []
    seen = set()
    for h in rows:
        if not isinstance(h, dict):
            continue
        owner = h.get("owner")
        pct = _f(h.get("pct"))
        if not isinstance(owner, str) or not owner or pct is None:
            continue
        if h.get("cohort") in _INFRA_COHORTS:
            continue
        if owner in seen:
            continue
        seen.add(owner)
        out.append({"owner": owner, "pct": pct})
        if len(out) >= limit:
            break
    return out


class WalletClusterClient:
    """Bounded wallet-age + first-funder sampler. Cached per mint."""

    def __init__(self, rpc_url: str | None = None, timeout: int = 25,
                 retries: int = 3, min_interval: float = 1.0,
                 max_age_pages: int | None = None):
        self._rpc_client = HybridRpc(
            rpc_url, timeout=timeout, retries=retries,
            min_interval=min_interval, user_agent=USER_AGENT)
        self.rpc_url = self._rpc_client.url
        self.max_age_pages = max_age_pages or (
            MAX_AGE_PAGES_HELIUS if self._rpc_client.using_helius
            else MAX_AGE_PAGES_PUBLIC)
        self._cache: dict[str, ClusterData | None] = {}
        self._cache_lock = threading.Lock()
        self.last_error: str | None = None

    def _rpc(self, method: str, params: list):
        result = self._rpc_client.call(method, params)
        self.last_error = self._rpc_client.last_error
        return result

    def _wallet_read(self, addr: str, now_ts: float) -> dict:
        """Age + funder for one wallet (bounded)."""
        before = None
        sigs: list[dict] = []
        genesis = False
        for _page in range(self.max_age_pages):
            params: dict = {"limit": SIG_PAGE_SIZE,
                            "commitment": "confirmed"}
            if before:
                params["before"] = before
            page = self._rpc("getSignaturesForAddress", [addr, params])
            if page is None:
                break
            sigs.extend(s for s in page if isinstance(s, dict))
            if len(page) < SIG_PAGE_SIZE:
                genesis = True
                break
            before = page[-1].get("signature")
        age = age_from_signatures(sigs, genesis, now_ts)
        funder = None
        if genesis and sigs:
            earliest = list(reversed(sigs))[:MAX_FUNDER_TXS]
            for s in earliest:
                tx = self._rpc(
                    "getTransaction",
                    [s.get("signature"),
                     {"encoding": "jsonParsed",
                      "maxSupportedTransactionVersion": 1,
                      "commitment": "confirmed"}])
                funder = funder_from_tx(tx, addr) if tx else None
                if funder:
                    break
        return {"age": age, "funder": funder}

    def get(self, mint: str, holders=None) -> ClusterData | None:
        """ClusterData for a mint (cached), or None on total failure."""
        with self._cache_lock:
            if mint in self._cache:
                return self._cache[mint]
        result = self._resolve(mint, holders)
        with self._cache_lock:
            self._cache[mint] = result
        return result

    def _resolve(self, mint: str, holders) -> ClusterData | None:
        sample = sample_holders(holders)
        if not sample:
            return ClusterData(
                mint=mint,
                note="no non-infrastructure top holders with "
                     "resolved owners to sample")
        now_ts = time.time()
        # The 6 sampled wallets are independent reads. Run at
        # most 3 at once; the shared RPC limiter still spaces
        # request starts per endpoint, and pool.map preserves
        # sample order so aggregation is unchanged.
        def read_one(entry):
            read = self._wallet_read(entry["owner"], now_ts)
            return {"owner": entry["owner"], "pct": entry["pct"],
                    "age": read["age"], "funder": read["funder"]}
        if len(sample) > 1:
            with concurrent.futures.ThreadPoolExecutor(
                    max_workers=min(MAX_PARALLEL_WALLETS,
                                    len(sample))) as pool:
                reads = list(pool.map(read_one, sample))
        else:
            reads = [read_one(sample[0])]
        agg = aggregate_cluster(reads)
        source = "solana-rpc-wallet-cluster"
        if self._rpc_client.last_source:
            source += f" via {self._rpc_client.last_source}"
        data = ClusterData(mint=mint, source=source, **agg)
        if data.age_resolved == 0 and data.funder_resolved == 0:
            data.note = (f"no sampled wallet resolved within the "
                         f"{self.max_age_pages * SIG_PAGE_SIZE}-"
                         f"signature bound ({self.last_error})")
        return data
