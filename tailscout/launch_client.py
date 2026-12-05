"""Launch-bundle client (stdlib only, read-only public data).

Feeds rules 19-20 (dev_already_sold, bundle_still_held):

- Launch-window bundle record from pumpdata.fun /free/launch (the
  same payload rule 18 already fetches; the creator client stashes
  it so this client adds zero pumpdata calls when given the payload):
  `bundle_at_creation` (buyers in the first 10s, supply share,
  top buyer) and `curve_bought_at_launch.launching_wallets_hold_now`
  (share those launch wallets still hold). Verified live
  2026-12-04 (risk-references-round3-2026-12-04.md S1).
- RPC launch-window reconstruction for non-pump.fun launchpads
  (2026-12-05, launchpad-coverage-2026-12-05.md): pumpdata only
  covers pump.fun, but Solana has many launchpads (Raydium
  LaunchLab incl. LetsBonk/StonkFun, Meteora DBC, Jupiter Studio).
  When Jupiter identifies a non-pump.fun launchpad, the launch
  window is rebuilt from public RPC: bounded signature scan to the
  creation transaction, per-owner token-balance deltas in the
  creation tx plus txs within 10s of it, current balances via
  getMultipleAccounts. Bounded (3000-signature cap, 25 window
  txs) and cached; any failure stays unknown, never guessed.
- Payer's current balance of the mint via Solana RPC
  getTokenAccountsByOwner + getTokenSupply (S2). The payer is the
  deployer address from the launch record (paying wallet, not the
  RugCheck creator field, which can rotate).

Honesty rules: a coin whose payload says `settling: true` has
bundle figures still moving and is reported as settling, not as a
final zero; the dev's initial buy is only claimed when the payer
is identifiable in the bundle record (the `wallets` list when
present, else payer == top_buyer). On the RPC path the dev figure
is the payer's NET received in the launch window (a retained dev
allocation at creation counts the same as a buy; the rule wording
says "received in the launch window" for that path). Nothing is
fabricated.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .creator_client import PUMPDATA_BASE
from .pumpfun_client import (RPC_URL, USER_AGENT, is_other_launchpad,
                             is_pumpfun_slug)

# RPC launch-window bounds: signature scan cap and window tx cap.
# Page size is deliberately small: large RPC responses truncate
# (IncompleteRead) on some egress paths, observed live 2026-12-05.
RPC_SIG_PAGE_SIZE = 100
RPC_MAX_SIG_PAGES = 30  # 3000 signatures
RPC_WINDOW_SECONDS = 10
RPC_MAX_WINDOW_TXS = 25
RPC_MAX_BALANCE_ACCOUNTS = 25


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
    # Jupiter launchpad slug for this token (e.g. "letsbonk.fun"),
    # when known. launch_record_kind: "pumpdata" (pump.fun record)
    # or "rpc-window" (reconstructed from Solana RPC) or None.
    launchpad: str | None = None
    launch_record_kind: str | None = None
    window_txs_scanned: int | None = None
    curve_account_excluded: str | None = None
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

    @property
    def has_launch_record(self) -> bool:
        return (self.is_pumpfun_launch
                or self.launch_record_kind == "rpc-window")

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "payer_wallet": self.payer_wallet,
            "is_pumpfun_launch": self.is_pumpfun_launch,
            "launchpad": self.launchpad,
            "launch_record_kind": self.launch_record_kind,
            "window_txs_scanned": self.window_txs_scanned,
            "curve_account_excluded": self.curve_account_excluded,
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
    out.launch_record_kind = "pumpdata"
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


def parse_tx_token_deltas(tx_result: dict | None, mint: str) -> dict | None:
    """Per-owner net token movement in one tx (pure, no network).

    Returns {"payer", "slot", "block_time", "deltas" (owner -> net
    ui amount), "token_accounts" (owner -> [token account pubkeys])}
    or None when the tx is missing/failed/unparseable. Balances are
    keyed by accountIndex (an owner can hold several token
    accounts); deltas are then summed per owner.
    """
    if not isinstance(tx_result, dict) or not tx_result:
        return None
    meta = tx_result.get("meta") or {}
    if meta.get("err") is not None:
        return None
    message = (tx_result.get("transaction") or {}).get("message") or {}
    keys = message.get("accountKeys") or []
    if not keys:
        return None
    pubkeys: list[str | None] = []
    for k in keys:
        pubkeys.append(k.get("pubkey") if isinstance(k, dict) else k)
    payer = pubkeys[0] if pubkeys else None
    if not isinstance(payer, str) or not payer:
        return None

    def _balances(entries) -> dict:
        out: dict = {}
        for b in entries or []:
            if not isinstance(b, dict) or b.get("mint") != mint:
                continue
            idx = b.get("accountIndex")
            owner = b.get("owner")
            amount = _f((b.get("uiTokenAmount") or {}).get("uiAmount"))
            if amount is None:
                amount = _f((b.get("uiTokenAmount") or {})
                            .get("uiAmountString"))
            if isinstance(idx, int) and isinstance(owner, str) \
                    and amount is not None:
                out[idx] = (owner, amount)
        return out

    pre = _balances(meta.get("preTokenBalances"))
    post = _balances(meta.get("postTokenBalances"))
    deltas: dict[str, float] = {}
    token_accounts: dict[str, list[str]] = {}
    for idx in set(pre) | set(post):
        owner = (post.get(idx) or pre.get(idx) or (None, 0.0))[0]
        if not owner:
            continue
        delta = (post.get(idx, (None, 0.0))[1]
                 - pre.get(idx, (None, 0.0))[1])
        if delta:
            deltas[owner] = deltas.get(owner, 0.0) + delta
        if 0 <= idx < len(pubkeys) and isinstance(pubkeys[idx], str):
            token_accounts.setdefault(owner, [])
            if pubkeys[idx] not in token_accounts[owner]:
                token_accounts[owner].append(pubkeys[idx])
    return {
        "payer": payer,
        "slot": tx_result.get("slot"),
        "block_time": tx_result.get("blockTime"),
        "deltas": deltas,
        "token_accounts": token_accounts,
    }


def aggregate_launch_window(creation: dict, window: list[dict],
                            supply_ui: float | None) -> dict:
    """Launch-window aggregates from parsed tx deltas (pure).

    Buyers = owners with net received > 0 across the creation tx
    plus the window txs, excluding the bonding-curve/pool vault:
    the single largest creation-tx receiver that is not the payer
    and took >=50% of supply (the curve receives the unsold supply
    at creation on LaunchLab/DBC-style launches). The dev figure
    is the payer's net received (buy or retained allocation).
    Shares need supply; without it shares stay None.
    """
    payer = creation.get("payer")
    net: dict[str, float] = {}
    accounts: dict[str, list[str]] = {}
    for parsed in [creation, *window]:
        for owner, delta in (parsed.get("deltas") or {}).items():
            net[owner] = net.get(owner, 0.0) + delta
        for owner, accts in (parsed.get("token_accounts") or {}).items():
            merged = accounts.setdefault(owner, [])
            for a in accts:
                if a not in merged:
                    merged.append(a)
    curve_excluded = None
    creation_deltas = creation.get("deltas") or {}
    receivers = {o: d for o, d in creation_deltas.items() if d > 0}
    if receivers and supply_ui:
        biggest = max(receivers, key=receivers.get)
        if biggest != payer \
                and receivers[biggest] / supply_ui * 100.0 >= 50.0:
            curve_excluded = biggest
    buyers = {o: d for o, d in net.items()
              if d > 0 and o != curve_excluded}
    out: dict = {
        "payer_wallet": payer,
        "curve_account_excluded": curve_excluded,
        "bundle_buyers_first_10s": len(buyers),
        "bundle_wallets": [],
        "buyer_token_accounts": {o: accounts.get(o, []) for o in buyers},
    }
    if supply_ui and supply_ui > 0:
        total = sum(buyers.values())
        out["bundle_supply_share_pct"] = total / supply_ui * 100.0
        if buyers:
            top = max(buyers, key=buyers.get)
            out["bundle_top_buyer"] = top
            out["bundle_top_buyer_share_pct"] = \
                buyers[top] / supply_ui * 100.0
        out["bundle_wallets"] = [
            {"address": o, "share_pct": d / supply_ui * 100.0}
            for o, d in sorted(buyers.items(), key=lambda kv: -kv[1])]
        out["dev_initial_share_pct"] = \
            max(net.get(payer, 0.0), 0.0) / supply_ui * 100.0
    return out


def parse_multiple_accounts(result: dict | None,
                            pubkeys: list[str]) -> dict[str, float]:
    """Token-account pubkey -> ui amount from getMultipleAccounts.

    The RPC result `value` list aligns positionally with the
    requested pubkeys (entries carry no pubkey field), so the
    caller passes the requested list back in.
    """
    out: dict[str, float] = {}
    if not isinstance(result, dict):
        return out
    values = result.get("value")
    if not isinstance(values, list):
        return out
    for pubkey, acct in zip(pubkeys, values):
        if not isinstance(acct, dict):
            continue
        parsed = ((acct.get("data") or {}).get("parsed") or {})
        info = parsed.get("info") or {}
        amount = _f((info.get("tokenAmount") or {}).get("uiAmount"))
        if amount is None:
            amount = _f((info.get("tokenAmount") or {})
                        .get("uiAmountString"))
        if amount is not None:
            out[pubkey] = amount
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

    def __init__(self, timeout: int = 25, retries: int = 3,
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
                             "User-Agent": USER_AGENT,
                             # Some egress proxies truncate keep-alive
                             # responses (IncompleteRead, 2026-12-05).
                             "Connection": "close"})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = f"RPC HTTP {e.code} ({method})"
                if e.code == 429 and attempt < self.retries - 1:
                    time.sleep(10 * (attempt + 1))
                    continue
                return None
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError, http.client.HTTPException) as e:
                # http.client.HTTPException covers IncompleteRead on
                # large responses (observed live 2026-12-05).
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

    def get(self, mint: str, payload: dict | None = None,
            launchpad: str | None = None) -> LaunchData | None:
        """LaunchData for a mint (cached), or None on total failure.

        `payload` lets callers pass the /free/launch response the
        creator client already fetched, avoiding a second pumpdata
        call. `launchpad` is the Jupiter launchpad slug: for a
        non-pump.fun launchpad with no pumpdata record, the launch
        window is reconstructed from RPC instead. A LaunchData
        without a launch record is a real "no record" answer;
        rules report UNKNOWN for it.
        """
        if mint in self._cache:
            return self._cache[mint]
        result = self._resolve(mint, payload, launchpad)
        self._cache[mint] = result
        return result

    def _fill_payer_balance(self, data: LaunchData, mint: str,
                            ok_source: str) -> LaunchData:
        """Payer current balance + supply via RPC (shared paths).

        Failure leaves dev_current None; rule 19 then reports
        UNKNOWN, never a guessed zero.
        """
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
            data.source = ok_source
        return data

    def _resolve(self, mint: str, payload: dict | None,
                 launchpad: str | None = None) -> LaunchData | None:
        if payload is None:
            payload = self._fetch_launch_payload(mint)
            if payload is None:
                if is_other_launchpad(launchpad):
                    return self._rpc_launch_window(mint, launchpad)
                return None
        data = parse_launch_payload(mint, payload)
        data.launchpad = launchpad
        if data.is_pumpfun_launch and data.payer_wallet:
            return self._fill_payer_balance(
                data, mint, "pumpdata-launch+solana-rpc-balance")
        if is_other_launchpad(launchpad):
            return self._rpc_launch_window(mint, launchpad)
        return data

    # -- RPC launch-window reconstruction (non-pump.fun) -------------

    def _scan_signatures(self, mint: str) -> tuple[list[dict], bool]:
        """All signatures oldest-first within the cap.

        Returns (sigs, genesis_reached). Genesis is reached when a
        page comes back short; hitting the page cap or an RPC
        failure returns genesis_reached=False.
        """
        before: str | None = None
        collected: list[dict] = []
        for _page in range(RPC_MAX_SIG_PAGES):
            params: dict = {"limit": RPC_SIG_PAGE_SIZE,
                            "commitment": "confirmed"}
            if before:
                params["before"] = before
            sigs = self._rpc("getSignaturesForAddress", [mint, params])
            if sigs is None:
                return collected, False
            collected.extend(s for s in sigs if isinstance(s, dict))
            if len(sigs) < RPC_SIG_PAGE_SIZE:
                return list(reversed(collected)), True
            before = sigs[-1].get("signature")
        return list(reversed(collected)), False

    def _rpc_launch_window(self, mint: str,
                           launchpad: str) -> LaunchData:
        """Rebuild the launch window from public RPC (bounded)."""
        data = LaunchData(mint=mint, launchpad=launchpad,
                          source="solana-rpc-launch-window")
        sigs, genesis = self._scan_signatures(mint)
        if not genesis or not sigs:
            data.note = (
                "RPC launch-window reconstruction unavailable: "
                f"signature history exceeds the "
                f"{RPC_MAX_SIG_PAGES * RPC_SIG_PAGE_SIZE}-signature "
                f"cap or RPC failed ({self.last_error})")
            return data
        creation_sig = sigs[0].get("signature")
        t0 = sigs[0].get("blockTime")
        tx = self._rpc("getTransaction",
                       [creation_sig, {"encoding": "jsonParsed",
                                       "maxSupportedTransactionVersion": 1,
                                       "commitment": "confirmed"}])
        creation = parse_tx_token_deltas(tx, mint) if tx else None
        if creation is None:
            data.note = (
                "RPC launch-window reconstruction unavailable: "
                f"creation transaction unparseable ({self.last_error})")
            return data
        if creation.get("block_time") is not None:
            t0 = creation["block_time"]
        window_sigs = [
            s for s in sigs[1:]
            if isinstance(s.get("blockTime"), (int, float))
            and isinstance(t0, (int, float))
            and s["blockTime"] <= t0 + RPC_WINDOW_SECONDS
        ][:RPC_MAX_WINDOW_TXS]
        window: list[dict] = []
        for s in window_sigs:
            wtx = self._rpc(
                "getTransaction",
                [s.get("signature"), {"encoding": "jsonParsed",
                                      "maxSupportedTransactionVersion": 1,
                                      "commitment": "confirmed"}])
            parsed = parse_tx_token_deltas(wtx, mint) if wtx else None
            if parsed is not None:
                window.append(parsed)
        supply = self._rpc("getTokenSupply", [mint])
        supply_ui = _f((supply or {}).get("value", {}).get("uiAmount")) \
            if isinstance(supply, dict) else None
        agg = aggregate_launch_window(creation, window, supply_ui)
        data.launch_record_kind = "rpc-window"
        data.payer_wallet = agg.get("payer_wallet")
        data.curve_account_excluded = agg.get("curve_account_excluded")
        data.bundle_buyers_first_10s = agg.get("bundle_buyers_first_10s")
        data.bundle_supply_share_pct = agg.get("bundle_supply_share_pct")
        data.bundle_top_buyer = agg.get("bundle_top_buyer")
        data.bundle_top_buyer_share_pct = agg.get(
            "bundle_top_buyer_share_pct")
        data.bundle_wallets = agg.get("bundle_wallets") or []
        data.dev_initial_share_pct = agg.get("dev_initial_share_pct")
        data.window_txs_scanned = 1 + len(window)
        data.supply_ui = supply_ui
        if isinstance(t0, (int, float)) and time.time() - t0 < 30:
            data.settling = True
            data.note = ("launch window still settling (token under "
                         "30s old; first buyers still moving)")
        # Launch buyers' current holding via one getMultipleAccounts
        # on the token accounts seen in the window.
        buyer_accounts = agg.get("buyer_token_accounts") or {}
        all_accounts = [a for accts in buyer_accounts.values()
                        for a in accts]
        if all_accounts and len(all_accounts) <= RPC_MAX_BALANCE_ACCOUNTS \
                and supply_ui:
            balances = self._rpc(
                "getMultipleAccounts",
                [all_accounts, {"encoding": "jsonParsed",
                                "commitment": "confirmed"}])
            if balances is not None:
                # RPC answered: accounts missing from the parsed
                # result are closed/empty (balance 0), so the sum
                # is a real figure even when it is 0.
                by_pubkey = parse_multiple_accounts(balances,
                                                    all_accounts)
                held = sum(by_pubkey.get(a, 0.0) for a in all_accounts)
                data.launching_hold_now_pct = held / supply_ui * 100.0
            else:
                data.note = (f"{data.note}; " if data.note else "") + \
                    "launch buyers' current balances unavailable"
        elif all_accounts:
            data.note = (f"{data.note}; " if data.note else "") + \
                (f"{len(all_accounts)} launch-buyer token accounts "
                 f"exceed the {RPC_MAX_BALANCE_ACCOUNTS}-account "
                 "balance cap, current holding not summed")
        if data.payer_wallet:
            data = self._fill_payer_balance(
                data, mint, "solana-rpc-launch-window")
            # _fill_payer_balance re-reads supply; keep window supply
            # for share consistency when both exist (they are the
            # same call result in practice).
        return data
