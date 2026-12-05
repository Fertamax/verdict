"""Launch-bundle client (stdlib only, read-only public data).

Feeds rules 19-20 (dev_already_sold, bundle_still_held):

- Launch-window bundle record from pumpdata.fun /free/launch (the
  same payload rule 18 already fetches; the creator client stashes
  it so this client adds zero pumpdata calls when given the payload):
  `bundle_at_creation` (buyers in the first 10s, supply share,
  top buyer) and `curve_bought_at_launch.launching_wallets_hold_now`
  (share those launch wallets still hold). Verified live
  2026-12-04 (risk-references-round3-2026-12-04.md S1).
- Payer's current balance of the mint via Solana RPC
  getTokenAccountsByOwner + getTokenSupply (S2). The payer is the
  deployer address from the launch record (paying wallet, not the
  RugCheck creator field, which can rotate).

Honesty rules: non-pump.fun mints have no launch record (pumpdata
coverage "token_only") and stay unknown; a coin whose payload says
`settling: true` has bundle figures still moving and is reported
as settling, not as a final zero; the dev's initial buy is only
claimed when the payer is identifiable in the bundle record (the
`wallets` list when present, else payer == top_buyer). Nothing is
fabricated.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .creator_client import PUMPDATA_BASE
from .pumpfun_client import RPC_URL, USER_AGENT


def _f(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pct(fraction) -> float | None:
    """pumpdata shares are fractions (0-1); rules speak percent."""
    v = _f(fraction)
    return None if v is None else v * 100.0


@dataclass
class LaunchData:
    mint: str
    payer_wallet: str | None = None
    is_pumpfun_launch: bool = False
    settling: bool = False
    bundle_buyers_first_10s: int | None = None
    bundle_supply_share_pct: float | None = None
    bundle_top_buyer: str | None = None
    bundle_top_buyer_share_pct: float | None = None
    bundle_wallets: list = field(default_factory=list)  # [{address, share_pct}]
    launching_hold_now_pct: float | None = None
    launching_hold_as_of: str | None = None
    early_buyers_share_at_graduation_pct: float | None = None
    sold_together: dict | None = None  # {wallets, supply_share_pct, at}
    dev_initial_share_pct: float | None = None
    dev_current_pct: float | None = None
    dev_current_ui: float | None = None
    supply_ui: float | None = None
    note: str | None = None
    source: str = "unavailable"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "payer_wallet": self.payer_wallet,
            "is_pumpfun_launch": self.is_pumpfun_launch,
            "settling": self.settling,
            "bundle_buyers_first_10s": self.bundle_buyers_first_10s,
            "bundle_supply_share_pct": self.bundle_supply_share_pct,
            "bundle_top_buyer": self.bundle_top_buyer,
            "bundle_top_buyer_share_pct": self.bundle_top_buyer_share_pct,
            "bundle_wallets": self.bundle_wallets,
            "launching_hold_now_pct": self.launching_hold_now_pct,
            "launching_hold_as_of": self.launching_hold_as_of,
            "early_buyers_share_at_graduation_pct":
                self.early_buyers_share_at_graduation_pct,
            "sold_together": self.sold_together,
            "dev_initial_share_pct": self.dev_initial_share_pct,
            "dev_current_pct": self.dev_current_pct,
            "dev_current_ui": self.dev_current_ui,
            "supply_ui": self.supply_ui,
            "note": self.note,
        }


def parse_launch_payload(mint: str, payload: dict) -> LaunchData:
    """Normalize a pumpdata /free/launch payload (pure, no network).

    Non-pump.fun mints (coverage "token_only", no deployer/bundle)
    return is_pumpfun_launch=False with everything else None.
    """
    out = LaunchData(mint=mint, source="pumpdata-launch")
    deployer = payload.get("deployer")
    bundle = payload.get("bundle_at_creation")
    if not isinstance(deployer, dict) or not deployer.get("address") \
            or not isinstance(bundle, dict):
        out.note = ("not a pump.fun launch (pumpdata coverage "
                    f"{payload.get('coverage')!r}), no launch record")
        return out
    out.is_pumpfun_launch = True
    out.payer_wallet = str(deployer["address"])
    out.settling = payload.get("settling") is True
    buyers = bundle.get("buyers_first_10s")
    out.bundle_buyers_first_10s = (int(buyers) if isinstance(buyers, (int, float))
                                   and not isinstance(buyers, bool) else None)
    out.bundle_supply_share_pct = _pct(bundle.get("supply_share"))
    top = bundle.get("top_buyer")
    out.bundle_top_buyer = str(top) if isinstance(top, str) and top else None
    out.bundle_top_buyer_share_pct = _pct(bundle.get("top_buyer_share"))
    wallets = bundle.get("wallets")
    if isinstance(wallets, list):
        for w in wallets:
            if isinstance(w, dict) and isinstance(w.get("address"), str):
                out.bundle_wallets.append({
                    "address": w["address"],
                    "share_pct": _pct(w.get("share")),
                })
    curve = payload.get("curve_bought_at_launch")
    if isinstance(curve, dict):
        out.launching_hold_now_pct = _pct(curve.get("launching_wallets_hold_now"))
        as_of = curve.get("launching_wallets_hold_as_of")
        out.launching_hold_as_of = str(as_of) if isinstance(as_of, str) else None
    early = payload.get("early_buyers_hold")
    if isinstance(early, dict):
        out.early_buyers_share_at_graduation_pct = _pct(
            early.get("share_at_graduation"))
    sold = payload.get("sold_together")
    if isinstance(sold, dict):
        out.sold_together = {
            "wallets": sold.get("wallets"),
            "supply_share_pct": _pct(sold.get("supply_share")),
            "at": sold.get("at"),
        }
    # Dev (payer) initial buy: only when identifiable in the record.
    for w in out.bundle_wallets:
        if w["address"] == out.payer_wallet and w["share_pct"] is not None:
            out.dev_initial_share_pct = w["share_pct"]
            break
    if out.dev_initial_share_pct is None \
            and out.bundle_top_buyer == out.payer_wallet:
        out.dev_initial_share_pct = out.bundle_top_buyer_share_pct
    if out.settling:
        out.note = ("launch data still settling (pumpdata: first "
                    "buyers still moving)")
    return out


def parse_token_accounts(result: dict | None) -> float | None:
    """Sum uiAmount over a getTokenAccountsByOwner result (pure)."""
    if not isinstance(result, dict):
        return None
    values = result.get("value")
    if not isinstance(values, list):
        return None
    total = 0.0
    for acct in values:
        info = (((acct or {}).get("account") or {}).get("data") or {}) \
            .get("parsed") or {}
        amount = ((info.get("info") or {}).get("tokenAmount") or {})
        ui = _f(amount.get("uiAmount"))
        if ui is None:
            ui_str = amount.get("uiAmountString")
            ui = _f(ui_str)
        if ui is not None:
            total += ui
    return total


class LaunchClient:
    """Launch bundle + payer current balance, cached per mint."""

    def __init__(self, timeout: int = 25, retries: int = 2,
                 min_interval: float = 1.0,
                 rpc_min_interval: float = 1.0,
                 rpc_url: str = RPC_URL):
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self.rpc_min_interval = rpc_min_interval
        self.rpc_url = rpc_url
        self._cache: dict[str, LaunchData | None] = {}
        self._last_call = 0.0
        self._last_rpc_call = 0.0
        self.last_error: str | None = None
        self.pumpdata_exhausted = False

    def _throttle(self) -> None:
        delta = time.monotonic() - self._last_call
        if delta < self.min_interval:
            time.sleep(self.min_interval - delta)
        self._last_call = time.monotonic()

    def _rpc_throttle(self) -> None:
        delta = time.monotonic() - self._last_rpc_call
        if delta < self.rpc_min_interval:
            time.sleep(self.rpc_min_interval - delta)
        self._last_rpc_call = time.monotonic()

    def _fetch_launch_payload(self, mint: str) -> dict | None:
        if self.pumpdata_exhausted:
            return None
        url = f"{PUMPDATA_BASE}/free/launch/{mint}"
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = f"pumpdata HTTP {e.code} for /free/launch"
                if e.code in (402, 429):
                    self.pumpdata_exhausted = True
                return None
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
                self.last_error = f"pumpdata {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return None
        return None

    def _rpc(self, method: str, params: list) -> dict | None:
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                              "params": params}).encode("utf-8")
        for attempt in range(self.retries):
            self._rpc_throttle()
            try:
                req = urllib.request.Request(
                    self.rpc_url, data=payload, method="POST",
                    headers={"Content-Type": "application/json",
                             "User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = f"RPC HTTP {e.code} ({method})"
                if e.code == 429 and attempt < self.retries - 1:
                    time.sleep(10 * (attempt + 1))
                    continue
                return None
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
                self.last_error = f"RPC {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return None
            if "error" in body:
                err = body["error"] or {}
                self.last_error = (f"RPC error {err.get('code')}: "
                                   f"{err.get('message')}")
                if err.get("code") == 429 and attempt < self.retries - 1:
                    time.sleep(10 * (attempt + 1))
                    continue
                return None
            return body.get("result")
        return None

    def get(self, mint: str, payload: dict | None = None) -> LaunchData | None:
        """LaunchData for a mint (cached), or None on total failure.

        `payload` lets callers pass the /free/launch response the
        creator client already fetched, avoiding a second pumpdata
        call. A LaunchData with is_pumpfun_launch=False is a real
        "no launch record" answer; rules report UNKNOWN for it.
        """
        if mint in self._cache:
            return self._cache[mint]
        result = self._resolve(mint, payload)
        self._cache[mint] = result
        return result

    def _resolve(self, mint: str, payload: dict | None) -> LaunchData | None:
        if payload is None:
            payload = self._fetch_launch_payload(mint)
            if payload is None:
                return None
        data = parse_launch_payload(mint, payload)
        if not data.is_pumpfun_launch or not data.payer_wallet:
            return data
        # Payer current balance (RPC). Failure leaves dev_current None;
        # rule 19 then reports UNKNOWN, never a guessed zero.
        accts = self._rpc("getTokenAccountsByOwner",
                          [data.payer_wallet, {"mint": mint},
                           {"encoding": "jsonParsed",
                            "commitment": "confirmed"}])
        current_ui = parse_token_accounts(accts) if accts is not None else None
        if current_ui is None:
            data.note = (f"{data.note}; " if data.note else "") + \
                f"payer balance RPC failed ({self.last_error})"
            return data
        supply = self._rpc("getTokenSupply", [mint])
        supply_ui = _f((supply or {}).get("value", {}).get("uiAmount")) \
            if isinstance(supply, dict) else None
        data.dev_current_ui = current_ui
        data.supply_ui = supply_ui
        if supply_ui is not None and supply_ui > 0:
            data.dev_current_pct = current_ui / supply_ui * 100.0
            data.source = "pumpdata-launch+solana-rpc-balance"
        return data
