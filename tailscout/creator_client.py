"""Creator-history client (stdlib only, read-only public data).

Resolves a token's PAYING wallet (the wallet that signed/paid for the
create) and that wallet's prior pump.fun launch count, the strongest
known rug predictor (risk-references-round2-2026-12-04.md §2: MemeSonar
2x-rate 16.8% first token -> 1.4% at 20+ prior launches; MantuaMetrics
83% rug behavior for serial deployers). History must key on the paying
wallet, not the creator field: the two differed on 14.5% of launches
in pumpdata.fun's measured day, and 99% of launches paid by wallets
with 100+ prior launches named a never-traded creator.

Data paths, in order (all verified live 2026-12-04):

(a) RugCheck report fields. `creator` is populated sometimes (BONK
    yes, WIF null); `creatorTokens` was null on most tokens probed
    (BONK/WIF/fresh pump.fun) but populated on others (QEPE: 44
    entries, verified live 2026-12-05). When `creatorTokens` IS a
    list, its length (excluding this mint) is a creator-field-keyed
    count — rotation-blind, so it is labeled as such and only used
    when the payer-keyed paths below are unavailable... in practice
    the RugCheck path yields the creator wallet only, and resolution
    continues to (b). Prior-rug flags: RugCheck's per-token `rugged`
    describes THIS token and was never observed True live (24
    reports incl. LIBRA, 2026-12-05); creatorTokens entries carry
    only mint/marketCap/createdAt, no outcomes. The one live
    per-creator signal is the report `risks` entry "Creator
    history of rugged tokens" (danger; RugCheck's classification
    of the creator-field wallet's earlier tokens, cut-offs
    unpublished; observed firing on 5 tokens by one serial
    creator, 2026-12-05). It sets `prior_rug=True` with
    `prior_rug_source="rugcheck-risks"`; absence stays None, never
    False (the check appears to run only once creatorTokens is
    populated, and a fresh creator wallet resets visible history).
    Never fabricated.

(b) pumpdata.fun free API (no key; 30 calls / 5 min and 300 / day per
    IP, verified via X-RateLimit-* headers 2026-12-04):
    - GET /free/launch/{mint}: for pump.fun launches, `deployer`
      carries the paying wallet's record as of the launch
      (`launches` = prior launches, point-in-time per pumpdata's
      methodology; `now.launches` includes this coin). For
      non-pump.fun mints it answers 200 with coverage "token_only"
      and no deployer record, creator history is then honestly
      unknown, not zero.
    - GET /free/deployer/{address}: total record for a wallet
      (`record.launches` + `record.launches_after_build`). Used
      after the RPC fallback resolves a payer. A wallet with no
      pump.fun record answers launches=0, for a just-created coin
      that can also mean "not recorded yet", so a 0 total is
      reported as unknown rather than a fabricated first launch.
    Past the free allowance the API answers 429 (5-min window) or
    402 (day), the client stops calling and returns None.

(c) Solana RPC fallback (when /free/launch 404s, i.e. a coin
    seconds old that the live recorder has not seen, fails, or the
    token launched on a non-pump.fun launchpad per Jupiter and
    pumpdata answered token_only; 2026-12-05):
    getSignaturesForAddress on the mint (paginated, capped) to the
    oldest signature, then getTransaction (jsonParsed,
    maxSupportedTransactionVersion=1, v1 transactions error with 0,
    verified live) and take accountKeys[0] as fee payer. Sanity: the
    oldest tx must have meta.err == None; the mint signing its own
    creation tx is recorded in the note. If the signature history
    exceeds the page cap (BONK/WIF-class tokens), the payer is
    unresolved and the result is None, never guessed. The payer is
    then looked up via (b) /free/deployer for the count; RPC alone
    cannot count prior launches.

Caching: per-mint and per-payer in-memory, plus an optional JSON
cache file (--creator-cache) so repeat runs do not burn the free
300/day allowance. Failures return None, counts are never invented.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .pumpfun_client import (RPC_URL, USER_AGENT, is_other_launchpad)

PUMPDATA_BASE = "https://pumpdata.fun"

# getSignaturesForAddress page cap for the RPC payer fallback:
# 3 pages x 1000 signatures. Older/busier mints stay unresolved.
MAX_SIG_PAGES = 3
SIG_PAGE_SIZE = 1000


def _i(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def short_wallet(addr: str | None) -> str:
    if not addr:
        return "unknown payer"
    return f"{addr[:4]}…{addr[-4:]}" if len(addr) > 9 else addr


@dataclass
class CreatorData:
    mint: str
    payer_wallet: str | None = None
    creator_wallet: str | None = None  # RugCheck creator field, if seen
    prior_launches: int | None = None
    prior_graduations: int | None = None
    total_launches: int | None = None
    prior_rug: bool | None = None
    # Which signal set prior_rug: "rugcheck-risks" (RugCheck report
    # risks, creator-field keyed) or "rugcheck-creatorTokens"
    # (per-entry rugged flags; never seen live). None when unset.
    prior_rug_source: str | None = None
    note: str | None = None
    source: str = "unavailable"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "payer_wallet": self.payer_wallet,
            "creator_wallet": self.creator_wallet,
            "prior_launches": self.prior_launches,
            "prior_graduations": self.prior_graduations,
            "total_launches": self.total_launches,
            "prior_rug": self.prior_rug,
            "prior_rug_source": self.prior_rug_source,
            "note": self.note,
        }


# ----------------------------------------------------------------------
# Pure parsers (no network)
# ----------------------------------------------------------------------

def parse_pumpdata_launch(mint: str, payload: dict) -> CreatorData:
    """Normalize a pumpdata /free/launch payload.

    Pump.fun launches carry `deployer` with the paying wallet's
    point-in-time record (`launches` counts only launches BEFORE
    this one; `now.launches` includes it). Non-pump.fun mints carry
    coverage "token_only" and no deployer, prior stays None.
    """
    out = CreatorData(mint=mint, source="pumpdata-launch")
    deployer = payload.get("deployer")
    if not isinstance(deployer, dict) or not deployer.get("address"):
        out.note = ("not a pump.fun launch (pumpdata coverage "
                    f"{payload.get('coverage')!r}), no deployer record")
        return out
    out.payer_wallet = str(deployer["address"])
    out.prior_launches = _i(deployer.get("launches"))
    out.prior_graduations = _i(deployer.get("graduations"))
    now = deployer.get("now") or {}
    out.total_launches = _i(now.get("launches"))
    if out.prior_launches is None and out.total_launches is not None:
        out.prior_launches = max(out.total_launches - 1, 0)
        out.note = "prior derived as now.launches - 1 (this coin included)"
    return out


def parse_pumpdata_deployer(mint: str, payload: dict,
                            payer: str,
                            count_this_token: bool = True) -> CreatorData:
    """Normalize a pumpdata /free/deployer payload for a known payer.

    Total launches = record.launches + record.launches_after_build
    (the tables build plus the live recorder since). Prior = total-1
    (this coin is one of them). A 0 total means the wallet has no
    recorded launch yet, reported unknown, not a fabricated 0 prior.

    With count_this_token=False (this token launched on a different
    launchpad, payer resolved via RPC), prior = total: the count is
    the payer's pump.fun launch history, and this token is not one
    of them. A 0 total stays unknown then too, so the weaker Jupiter
    devMints signal still gets its say in the rule.
    """
    out = CreatorData(mint=mint, payer_wallet=payer,
                      source="pumpdata-deployer")
    record = payload.get("record") or {}
    base = _i(record.get("launches"))
    after = _i(record.get("launches_after_build")) or 0
    if base is None:
        out.note = "deployer record missing launches count"
        return out
    out.total_launches = base + after
    out.prior_graduations = _i(record.get("graduations"))
    if out.total_launches >= 1:
        out.prior_launches = (out.total_launches - 1
                              if count_this_token else out.total_launches)
    else:
        out.note = ("payer has no recorded pump.fun launch yet "
                    "(recorder may lag a seconds-old coin)")
    return out


def parse_rugcheck_creator(mint: str, report: dict) -> CreatorData:
    """Creator fields from a raw RugCheck /report payload.

    `creator` is the creator FIELD (rotation-blind). `creatorTokens`,
    when a list, gives a creator-field-keyed prior count (entries
    naming this mint excluded) and any per-entry `rugged` flags
    (never seen live; entries carry mint/marketCap/createdAt).
    Live 2026-12-04: creatorTokens was null on BONK/WIF/fresh
    pump.fun, count stays None then. The `risks` array's "Creator
    history of rugged tokens" danger entry (live 2026-12-05) sets
    prior_rug=True with prior_rug_source="rugcheck-risks";
    absence leaves prior_rug None, never False.
    """
    from .rugcheck_client import has_creator_rug_history
    out = CreatorData(mint=mint, source="rugcheck-creator")
    creator = report.get("creator")
    if isinstance(creator, str) and creator:
        out.creator_wallet = creator
    if has_creator_rug_history(report):
        out.prior_rug = True
        out.prior_rug_source = "rugcheck-risks"
    tokens = report.get("creatorTokens")
    if isinstance(tokens, list):
        prior = 0
        rugged_any = False
        rugged_seen = False
        for entry in tokens:
            entry_mint = None
            if isinstance(entry, dict):
                entry_mint = entry.get("mint") or entry.get("address")
                if isinstance(entry.get("rugged"), bool):
                    rugged_seen = True
                    rugged_any = rugged_any or entry["rugged"]
            elif isinstance(entry, str):
                entry_mint = entry
            if entry_mint != mint:
                prior += 1
        out.prior_launches = prior
        out.payer_wallet = out.creator_wallet
        if rugged_seen and out.prior_rug is not True:
            out.prior_rug = rugged_any
            out.prior_rug_source = "rugcheck-creatorTokens"
        out.note = ("count keyed on RugCheck creator field "
                    "(rotation-blind; payer may differ)")
    return out


def parse_creation_tx(tx_result: dict, mint: str) -> tuple[str | None, str | None]:
    """Fee payer from a getTransaction result, or (None, reason).

    Fee payer = accountKeys[0] (jsonParsed entries are dicts with
    pubkey/signer). Requires meta.err == None. Note records whether
    the mint itself signed (expected for pump.fun creates).
    """
    if not isinstance(tx_result, dict) or not tx_result:
        return None, "empty getTransaction result"
    meta = tx_result.get("meta") or {}
    if meta.get("err") is not None:
        return None, "oldest tx failed on-chain (meta.err set)"
    message = (tx_result.get("transaction") or {}).get("message") or {}
    keys = message.get("accountKeys") or []
    if not keys:
        return None, "no accountKeys in creation tx"
    first = keys[0]
    payer = first.get("pubkey") if isinstance(first, dict) else first
    if not isinstance(payer, str) or not payer:
        return None, "fee payer unparseable"
    signers = {k.get("pubkey") for k in keys
               if isinstance(k, dict) and k.get("signer")}
    note = ("mint signed its creation tx" if mint in signers
            else "mint not among creation-tx signers")
    return payer, note


# ----------------------------------------------------------------------
# Client
# ----------------------------------------------------------------------

class CreatorClient:
    """Sequential, throttled, cached creator-history resolver."""

    def __init__(self, timeout: int = 25, retries: int = 2,
                 min_interval: float = 1.0,
                 rpc_min_interval: float = 1.0,
                 rpc_url: str = RPC_URL,
                 cache_file: str | None = None,
                 max_sig_pages: int = MAX_SIG_PAGES):
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self.rpc_min_interval = rpc_min_interval
        self.rpc_url = rpc_url
        self.cache_file = Path(cache_file) if cache_file else None
        self.max_sig_pages = max_sig_pages
        self._mint_cache: dict[str, CreatorData | None] = {}
        self._payer_cache: dict[str, CreatorData | None] = {}
        self._launch_payloads: dict[str, dict] = {}
        self._last_call = 0.0
        self._last_rpc_call = 0.0
        self.last_error: str | None = None
        self.pumpdata_calls = 0
        self.pumpdata_remaining: str | None = None
        self.pumpdata_exhausted = False
        self._rugcheck_client = None
        self._load_cache_file()

    # -- cache file ----------------------------------------------------

    def _load_cache_file(self) -> None:
        if not self.cache_file or not self.cache_file.exists():
            return
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        for mint, entry in raw.items():
            if isinstance(entry, dict):
                self._mint_cache[str(mint)] = CreatorData(
                    mint=str(mint),
                    payer_wallet=entry.get("payer_wallet"),
                    creator_wallet=entry.get("creator_wallet"),
                    prior_launches=_i(entry.get("prior_launches")),
                    prior_graduations=_i(entry.get("prior_graduations")),
                    total_launches=_i(entry.get("total_launches")),
                    prior_rug=(entry.get("prior_rug")
                               if isinstance(entry.get("prior_rug"), bool)
                               else None),
                    prior_rug_source=(entry.get("prior_rug_source")
                                      if isinstance(
                                          entry.get("prior_rug_source"), str)
                                      else None),
                    note=entry.get("note"),
                    source=str(entry.get("source") or "cache"))

    def _save_cache_file(self) -> None:
        if not self.cache_file:
            return
        data = {m: d.to_dict() for m, d in self._mint_cache.items()
                if d is not None}
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(json.dumps(data, indent=2),
                                       encoding="utf-8")
        except OSError:
            pass  # cache is an optimization, never a failure mode

    # -- throttling -----------------------------------------------------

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

    # -- pumpdata --------------------------------------------------------

    def _pumpdata_get(self, path: str) -> dict | None:
        """GET a pumpdata free path. None on failure/limit (stops)."""
        if self.pumpdata_exhausted:
            return None
        url = f"{PUMPDATA_BASE}{path}"
        for attempt in range(self.retries):
            self._throttle()
            self.pumpdata_calls += 1
            try:
                req = urllib.request.Request(
                    url, headers={"Accept": "application/json",
                                  "User-Agent": USER_AGENT}, method="GET")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    self.pumpdata_remaining = resp.headers.get(
                        "X-RateLimit-Remaining")
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = f"pumpdata HTTP {e.code} for {path}"
                if e.code in (402, 429):
                    # Free allowance exhausted: stop calling entirely.
                    self.pumpdata_exhausted = True
                    return None
                if e.code == 404:
                    return {"_http_status": 404}
                return None
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
                self.last_error = f"pumpdata {type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return None
        return None

    # -- Solana RPC fallback ----------------------------------------------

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

    def _resolve_payer_rpc(self, mint: str) -> tuple[str | None, str | None]:
        """Oldest-signature fee payer via RPC, capped pagination.

        Returns (payer, note); payer None when the history exceeds
        the page cap or any RPC step fails, never guessed.
        """
        before: str | None = None
        oldest: str | None = None
        for _page in range(self.max_sig_pages):
            params: dict = {"limit": SIG_PAGE_SIZE,
                            "commitment": "confirmed"}
            if before:
                params["before"] = before
            sigs = self._rpc("getSignaturesForAddress", [mint, params])
            if sigs is None:
                return None, self.last_error
            if not sigs:
                break
            oldest = sigs[-1].get("signature")
            if len(sigs) < SIG_PAGE_SIZE:
                break  # reached genesis
            before = oldest
        else:
            return None, (f"signature history exceeds "
                          f"{self.max_sig_pages * SIG_PAGE_SIZE} cap, "
                          "creation tx not reached")
        if not oldest:
            return None, "no signatures for mint"
        tx = self._rpc("getTransaction",
                       [oldest, {"encoding": "jsonParsed",
                                 "maxSupportedTransactionVersion": 1,
                                 "commitment": "confirmed"}])
        if tx is None:
            return None, self.last_error
        return parse_creation_tx(tx, mint)

    # -- RugCheck path ------------------------------------------------------

    def _rugcheck_creator(self, mint: str, rugcheck) -> CreatorData | None:
        """Creator fields from a passed RugCheckData/dict, else fetch."""
        if rugcheck is not None:
            creator = (rugcheck.get("creator") if isinstance(rugcheck, dict)
                       else getattr(rugcheck, "creator", None))
            count = (rugcheck.get("creator_tokens_count")
                     if isinstance(rugcheck, dict)
                     else getattr(rugcheck, "creator_tokens_count", None))
            rugged = (rugcheck.get("creator_tokens_rugged")
                      if isinstance(rugcheck, dict)
                      else getattr(rugcheck, "creator_tokens_rugged", None))
            rug_history = (rugcheck.get("creator_rug_history")
                           if isinstance(rugcheck, dict)
                           else getattr(rugcheck, "creator_rug_history",
                                        None))
            out = CreatorData(mint=mint, source="rugcheck-creator")
            if isinstance(creator, str) and creator:
                out.creator_wallet = creator
            if rug_history is True:
                out.prior_rug = True
                out.prior_rug_source = "rugcheck-risks"
            if isinstance(count, int):
                out.prior_launches = count
                out.payer_wallet = out.creator_wallet
                if isinstance(rugged, bool) and out.prior_rug is not True:
                    out.prior_rug = rugged
                    out.prior_rug_source = "rugcheck-creatorTokens"
                out.note = ("count keyed on RugCheck creator field "
                            "(rotation-blind; payer may differ)")
            return out
        if self._rugcheck_client is None:
            from .rugcheck_client import RugCheckClient
            self._rugcheck_client = RugCheckClient(
                min_interval=self.min_interval)
        report = self._rugcheck_client.fetch_report(mint)
        if report is None:
            self.last_error = self._rugcheck_client.last_error
            return None
        return parse_rugcheck_creator(mint, report)

    # -- main entry -----------------------------------------------------------

    def launch_payload(self, mint: str) -> dict | None:
        """Raw /free/launch payload for a mint (fetched via get()).

        Returns the stashed payload when get() already fetched it;
        otherwise fetches now through the same throttled path (and
        caches the CreatorData side effect via get() first). None
        when pumpdata is unavailable/exhausted or the mint is unseen.
        """
        if mint in self._launch_payloads:
            return self._launch_payloads[mint]
        self.get(mint)
        return self._launch_payloads.get(mint)

    def get(self, mint: str, rugcheck=None,
            launchpad: str | None = None) -> CreatorData | None:
        """CreatorData for a mint (cached), or None on total failure.

        A returned CreatorData with prior_launches=None is a real
        "unknown" answer (e.g. not a pump.fun launch), the rule
        reports UNKNOWN for it, never a silent pass. `launchpad` is
        the Jupiter launchpad slug: for a non-pump.fun launchpad the
        RPC payer fallback also runs (pumpdata token_only answers
        used to short-circuit it), and the count is the payer's
        pump.fun launch history, labeled as such.
        """
        if mint in self._mint_cache:
            return self._mint_cache[mint]
        result = self._resolve(mint, rugcheck, launchpad)
        self._mint_cache[mint] = result
        if result is not None:
            self._save_cache_file()
        return result

    @staticmethod
    def _merge_rug_flag(data: CreatorData,
                        rc: CreatorData | None) -> CreatorData:
        """Carry a RugCheck prior-rug flag onto a payer-keyed result.

        The flag is creator-FIELD keyed (RugCheck risks); the count
        stays payer-keyed. prior_rug_source records the flag's
        origin so the rule can word it honestly. Absence on either
        side never clears a True.
        """
        if rc is not None and rc.prior_rug is True \
                and data.prior_rug is not True:
            data.prior_rug = True
            data.prior_rug_source = rc.prior_rug_source
        return data

    def _resolve(self, mint: str, rugcheck,
                 launchpad: str | None = None) -> CreatorData | None:
        # (a) RugCheck creator fields.
        rc = self._rugcheck_creator(mint, rugcheck)
        creator_wallet = rc.creator_wallet if rc is not None else None
        if rc is not None and rc.prior_launches is not None:
            return rc  # creatorTokens populated (seen live 2026-12-05)

        # (b) pumpdata /free/launch, payer-keyed point-in-time record.
        payload = self._pumpdata_get(f"/free/launch/{mint}")
        token_only_data = None
        if payload is not None and payload.get("_http_status") != 404:
            # Stash for launch_client (rules 19-20) so the bundle
            # fields reuse this single pumpdata call.
            self._launch_payloads[mint] = payload
            data = parse_pumpdata_launch(mint, payload)
            data.creator_wallet = creator_wallet
            if data.payer_wallet is not None \
                    or not is_other_launchpad(launchpad):
                return self._merge_rug_flag(data, rc)
            # Non-pump.fun launchpad: pumpdata has no deployer record
            # (coverage token_only). Fall through to the RPC payer
            # fallback instead of returning unknown sight unseen
            # (2026-12-05 launchpad coverage round).
            token_only_data = data

        # (c) RPC payer fallback (launch 404 = not seen yet, failed,
        # or a non-pump.fun launchpad with no pumpdata record).
        payer, note = self._resolve_payer_rpc(mint)
        if payer is None:
            if token_only_data is not None:
                token_only_data.note = (
                    f"{token_only_data.note}; RPC payer unresolved: "
                    f"{note}")
                return self._merge_rug_flag(token_only_data, rc)
            if payload is not None and payload.get("_http_status") == 404:
                return self._merge_rug_flag(CreatorData(
                    mint=mint, creator_wallet=creator_wallet,
                    source="unavailable",
                    note=("pumpdata has not seen this mint yet and RPC "
                          f"payer unresolved: {note}")), rc)
            return None
        if payer in self._payer_cache:
            cached = self._payer_cache[payer]
            if cached is not None:
                cached.mint = mint
                cached.creator_wallet = creator_wallet
                self._merge_rug_flag(cached, rc)
            return cached
        dep = self._pumpdata_get(f"/free/deployer/{payer}")
        if dep is None or dep.get("_http_status") == 404:
            data = CreatorData(
                mint=mint, payer_wallet=payer,
                creator_wallet=creator_wallet, source="solana-rpc-payer",
                note=(f"payer from creation tx ({note}); pumpdata "
                      "deployer record unavailable, count unknown"))
            self._merge_rug_flag(data, rc)
            self._payer_cache[payer] = data
            return data
        # This token is a pump.fun launch only when pumpdata had a
        # deployer record for it; on the token_only fallthrough the
        # count is the payer's pump.fun history without this token.
        data = parse_pumpdata_deployer(
            mint, dep, payer,
            count_this_token=token_only_data is None)
        data.source = "solana-rpc-payer+pumpdata-deployer"
        data.creator_wallet = creator_wallet
        extra = f"payer from creation tx ({note})"
        if token_only_data is not None:
            extra += (f"; this token launched on {launchpad}, count "
                      "is the payer's pump.fun launch history")
        data.note = (f"{data.note}; " if data.note else "") + extra
        self._merge_rug_flag(data, rc)
        self._payer_cache[payer] = data
        return data
