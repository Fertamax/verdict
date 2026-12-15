"""GeckoTerminal pool-trades client + sampled wash-churn metrics.

Per-wallet wash churn (same wallet buying and selling to fake
volume) needs a trade stream with wallet addresses; pool-level
aggregates (wash_proxy turnover) cannot see it. Spike-verified
live 2026-12-05:

- GeckoTerminal public API: GET /networks/solana/pools/{pool}/trades
  is KEYLESS (200) and returns the last 300 trades in ONE call
  (~0.6-1.5s observed). Each trade carries tx_hash,
  tx_from_address (the wallet; cross-checked against Solana RPC:
  equals the transaction fee payer / sole signer), kind
  (buy/sell, consistent with from/to token direction on 300/300
  sampled trades), from/to token amounts, volume_in_usd,
  block_timestamp, is_anomalous. page/limit params are ignored
  (fixed last-300 sample); trade_volume_in_usd_greater_than works
  as a filter but is not used (dust is handled by volume weighting).
- CoinGecko Onchain equivalent (/onchain/.../pools/{pool}/trades)
  returns 401 without an API key on both demo and pro bases, so
  this client always uses the GeckoTerminal public endpoint, which
  is also the production path (the hosted backend runs keyless).
- DexScreener has NO trades endpoint: /latest/dex/pairs/solana/
  {pool}/trades and /latest/dex/trades/... both 404 (verified
  live); pair payloads carry only aggregate txns/volume counts.
- Solana RPC alternative (getSignaturesForAddress + getTransaction
  per trade) measured and REJECTED: 1 + 50 calls for 50 trades,
  429 "Too many requests for a specific RPC call" on 2 of 5 calls
  even at a 1s throttle, transaction-version handling
  (maxSupportedTransactionVersion), ~16% failed transactions in
  the signature sample, and per-DEX instruction/balance parsing.
  The GT sample gives 300 trades with wallets in 1 call.

Metrics (all SAMPLED, last-300 trades of the evaluated pool):
- both_sides_share_pct: share of sampled USD volume from wallets
  appearing as both buyer and seller in the sample.
- matched_share_pct: 2 * min(buy_vol, sell_vol) summed per wallet,
  as % of sampled volume (round-trip volume, any timing).
- rapid_share_pct: volume-matched round trips where the buy and
  sell of the same wallet fall within RAPID_WINDOW_MIN minutes
  (greedy nearest pairing, either order), as % of sampled volume.
  This is the rule's gating metric: plain matched share is high
  even on healthy majors (BONK 45%, WIF 68%, BB84 43% in the
  2026-12-05 spike, driven by arbitrage/scalping bots, e.g. one
  bot wallet was 72% of WIF sampled volume), while rapid churn at
  a 5-minute window separates better (BONK 23.9%, WIF 2.6%,
  BB84 1.9%; a 10-minute window put both majors in the 20s).
  Bands are therefore extreme-only PROPOSAL lines in rules.py.

Wallet caveat: tx_from_address is the transaction fee payer. For
normal wallet swaps that is the trader; a shared fee-payer or bot
account serving many users would merge them into one "wallet"
and overstate churn. The rule reason labels this. Nothing is
fabricated: fetch failures return None, empty samples stay empty
and the rule reports UNKNOWN.
"""

from __future__ import annotations

import json
import http.client
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from .coingecko_client import GT_BASE
from .pumpfun_client import USER_AGENT
from .rate_limit import shared_limiter

RAPID_WINDOW_MIN = 5.0
# Minimum sample for the rule to judge at all (PROPOSAL gates):
# below these the sample cannot support a churn claim.
MIN_TRADES = 30
MIN_WALLETS = 5
MIN_VOLUME_USD = 50.0


def _f(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_ts(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class Trade:
    wallet: str | None
    kind: str | None  # "buy" | "sell"
    volume_usd: float | None
    timestamp: datetime | None
    tx_hash: str | None = None
    anomalous: bool = False


@dataclass
class ChurnData:
    pool_address: str
    sample_n: int = 0
    unique_wallets: int = 0
    total_volume_usd: float = 0.0
    window_span_min: float | None = None
    both_sides_share_pct: float | None = None
    matched_share_pct: float | None = None
    rapid_share_pct: float | None = None
    rapid_window_min: float = RAPID_WINDOW_MIN
    anomalous_count: int = 0
    top_wallet_share_pct: float | None = None
    source: str = "geckoterminal-trades"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "pool_address": self.pool_address,
            "sample_n": self.sample_n,
            "unique_wallets": self.unique_wallets,
            "total_volume_usd": self.total_volume_usd,
            "window_span_min": self.window_span_min,
            "both_sides_share_pct": self.both_sides_share_pct,
            "matched_share_pct": self.matched_share_pct,
            "rapid_share_pct": self.rapid_share_pct,
            "rapid_window_min": self.rapid_window_min,
            "anomalous_count": self.anomalous_count,
            "top_wallet_share_pct": self.top_wallet_share_pct,
        }


def parse_trades(payload) -> list[Trade]:
    """Normalize a GT trades payload into Trade rows (pure)."""
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[Trade] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        attrs = row.get("attributes") or {}
        if not isinstance(attrs, dict):
            continue
        kind = attrs.get("kind")
        wallet = attrs.get("tx_from_address")
        out.append(Trade(
            wallet=wallet if isinstance(wallet, str) and wallet else None,
            kind=kind if kind in ("buy", "sell") else None,
            volume_usd=_f(attrs.get("volume_in_usd")),
            timestamp=_parse_ts(attrs.get("block_timestamp")),
            tx_hash=(attrs.get("tx_hash")
                     if isinstance(attrs.get("tx_hash"), str) else None),
            anomalous=attrs.get("is_anomalous") is True,
        ))
    return out


def compute_churn(pool_address: str, trades: list[Trade],
                  rapid_window_min: float = RAPID_WINDOW_MIN) -> ChurnData:
    """Sampled churn metrics from parsed trades (pure, no network).

    Only trades with a wallet, a buy/sell kind and a USD volume
    enter the volume metrics; sample_n counts those usable trades.
    Rapid pairing is greedy: each sell is matched to the nearest
    unused buy of the same wallet within +/- rapid_window_min
    (either order counts as a round trip), matched volume is
    2 * min(buy, sell) per pair.
    """
    usable = [t for t in trades
              if t.wallet and t.kind in ("buy", "sell")
              and t.volume_usd is not None]
    out = ChurnData(pool_address=pool_address, sample_n=len(usable),
                    rapid_window_min=rapid_window_min,
                    anomalous_count=sum(1 for t in trades if t.anomalous))
    if not usable:
        return out
    total = sum(t.volume_usd for t in usable)
    out.total_volume_usd = total
    stamps = [t.timestamp for t in usable if t.timestamp is not None]
    if stamps:
        out.window_span_min = (
            (max(stamps) - min(stamps)).total_seconds() / 60.0)
    per: dict[str, dict] = defaultdict(
        lambda: {"buy": 0.0, "sell": 0.0, "events": []})
    for t in usable:
        per[t.wallet][t.kind] += t.volume_usd
        if t.timestamp is not None:
            per[t.wallet]["events"].append(
                (t.timestamp, t.kind, t.volume_usd))
    out.unique_wallets = len(per)
    if total <= 0:
        return out
    both = {w for w, d in per.items() if d["buy"] > 0 and d["sell"] > 0}
    out.both_sides_share_pct = (
        sum(per[w]["buy"] + per[w]["sell"] for w in both) / total * 100.0)
    out.matched_share_pct = (
        sum(2.0 * min(d["buy"], d["sell"]) for d in per.values())
        / total * 100.0)
    out.top_wallet_share_pct = (
        max(d["buy"] + d["sell"] for d in per.values()) / total * 100.0)
    rapid = 0.0
    window_s = rapid_window_min * 60.0
    for d in per.values():
        events = sorted(d["events"])
        buys = [(ts, vol) for ts, kind, vol in events if kind == "buy"]
        sells = [(ts, vol) for ts, kind, vol in events if kind == "sell"]
        used = [False] * len(buys)
        for sell_ts, sell_vol in sells:
            best = None
            best_gap = None
            for i, (buy_ts, _buy_vol) in enumerate(buys):
                if used[i]:
                    continue
                gap = abs((sell_ts - buy_ts).total_seconds())
                if gap <= window_s and (best_gap is None or gap < best_gap):
                    best, best_gap = i, gap
            if best is not None:
                used[best] = True
                rapid += 2.0 * min(buys[best][1], sell_vol)
    out.rapid_share_pct = rapid / total * 100.0
    return out


class TradesClient:
    """Throttled, cached GT trades fetcher. One GET per pool.

    Always the GeckoTerminal public endpoint (keyless, verified
    2026-12-05); the CoinGecko Onchain trades endpoint needs a key
    (401 keyless) and is not used. min_interval matches the other
    GT calls so combined public-API usage stays conservative.
    """

    def __init__(self, timeout: int = 20, retries: int = 2,
                 min_interval: float = 2.1):
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, ChurnData | None] = {}
        self._cache_lock = threading.Lock()
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("geckoterminal-coingecko", self.min_interval).wait()

    def get(self, pool_address: str | None) -> ChurnData | None:
        """Sampled churn for one pool, or None (never guessed)."""
        if not pool_address:
            return None
        with self._cache_lock:
            if pool_address in self._cache:
                return self._cache[pool_address]
        url = f"{GT_BASE}/networks/solana/pools/{pool_address}/trades"
        result: ChurnData | None = None
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                result = compute_churn(pool_address, parse_trades(payload))
                break
            except urllib.error.HTTPError as e:
                self.last_error = f"GeckoTerminal trades HTTP {e.code}"
                if e.code == 429 and attempt < self.retries - 1:
                    wait = int(e.headers.get("Retry-After", "10") or 10)
                    time.sleep(min(wait, 60))
                    continue
                break
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError, http.client.HTTPException) as e:
                self.last_error = (
                    f"GeckoTerminal trades {type(e).__name__}: {e}")
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                break
        with self._cache_lock:
            self._cache[pool_address] = result

        return result
