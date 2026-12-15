"""Solana locker-account client (stdlib only, read-only RPC).

Reads lock cancel / recipient-change permissions directly from lock
accounts, the one field RugCheck does not publish (its locker
entries carry only programID, tokenAccount, owner, uri, unlockDate,
usdcLocked, type — verified live 2026-12-05). RugCheck's lockers
dict key is the lock account for Jupiter Lock and Streamflow, so
the accounts can be fetched with getMultipleAccounts and parsed
against the public program layouts:

- Jupiter Lock (LocpQgucEQHbqNABEYvBvwoxCPsSbG91A1QaQhQQqjn),
  Anchor VestingEscrow account (296 bytes observed). Layout sources:
  official IDL (jup-ag/jup-lock-starter idl/idl.json, program
  "locker" 0.4.0) and the offset table in the DEV write-up "How to
  read any Solana token's unlock schedule from Jupiter Lock".
  Fields: discriminator sha256("account:VestingEscrow")[:8],
  recipient @8, token_mint @40, creator @72, base @104, bump @136,
  update_recipient_mode @137, cancel_mode @138 (0 nobody, 1 creator,
  2 recipient, 3 either), cliff_time @144, frequency @152,
  cliff_unlock_amount @160, amount_per_period @168,
  number_of_period @176, total_claimed_amount @184,
  vesting_start_time @192, cancelled_at @200. The 137/138 order was
  verified empirically 2026-12-05 over 262 BONK-mint escrows: every
  cancelled escrow has byte138 != 0 (including byte137=0/byte138=1),
  and no escrow with byte138=0 is cancelled, so 138 is cancel_mode.
  cliff_time matched RugCheck unlockDate exactly on both BONK
  escrows; documented cancel_mode=0/update_recipient_mode=0 escrows
  (repo.ing REPOING locks) parse to 0/0.
- Streamflow (strmRqUCoQUgGUan5YhzUZa6KqdzwX5L6FpUxfmKg5m),
  1104-byte metadata account. Layout source: streamflow-finance/
  js-sdk packages/stream/solana/layout.ts (streamLayout) +
  types.ts DecodedStream. Offsets: magic @0, version @8,
  created_at @9, withdrawn @17, canceled_at @25, end @33,
  last_withdrawn @41, sender @49, recipient @113, mint @177,
  escrow_tokens @209, start @409, net_amount_deposited @417,
  period @425, amount_per_period @433, cliff @441,
  cliff_amount @449, cancelable_by_sender @457,
  cancelable_by_recipient @458, automatic_withdrawal @459,
  transferable_by_sender @460, transferable_by_recipient @461,
  can_topup @462, stream_name @463 (64 bytes). Verified live
  2026-12-05 on both BONK streams: end matched RugCheck unlockDate
  exactly and escrow_tokens matched RugCheck tokenAccount exactly.
  Fields after the name (pausable, can_update_rate, padding,
  closed, ...) differ across SDK versions, so they are not read.
- Raydium AMM v4 (675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8):
  RugCheck "raydium_locker" entries are per-market aggregates keyed
  by the LP mint (key account is an 82-byte SPL mint, tokenAccount
  is the zero pubkey, usdcLocked equals the market's lpLockedUSD —
  verified live 2026-12-05). There is no lock account to read;
  entries are classified as aggregates, never as parsed locks.
- Raydium Burn & Earn / LP Lock
  (LockrWmn6K5twhz3y9w1dQERbmgSaRkfnTeTKbpofwE): the program IDL
  (Raydium docs + Carbon decoder generated from the IDL) lists only
  lock and fee-collect instructions (LockCpLiquidity,
  LockClmmPosition, CollectCpFees, CollectClmmFeesAndRewards) —
  no unlock or cancel exists, so locks are permanent by design.
  No RugCheck entry with this programID was observed live
  (BONK/WIF checked 2026-12-05); if one appears, it is classified
  permanent only when the key account is owned by the program.

Guards (a failed guard means "unverifiable", never a guessed
value): account owner must be the locker program, Jupiter
discriminator must match, mode bytes must be 0-3, Streamflow
account must be exactly 1104 bytes with escrow_tokens matching the
RugCheck tokenAccount (when one is given) and flag bytes 0/1.
Cancelled locks (cancelled_at/canceled_at != 0) are reported as
cancelled and excluded from the active-permission assessment.
"""

from __future__ import annotations

import base64
import http.client
import hashlib
import json
import struct
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .pumpfun_client import RPC_URL, USER_AGENT, b58encode
from .rate_limit import shared_limiter

JUPITER_LOCK_PROGRAM = "LocpQgucEQHbqNABEYvBvwoxCPsSbG91A1QaQhQQqjn"
STREAMFLOW_PROGRAM = "strmRqUCoQUgGUan5YhzUZa6KqdzwX5L6FpUxfmKg5m"
RAYDIUM_AMM_V4_PROGRAM = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
RAYDIUM_LOCK_PROGRAM = "LockrWmn6K5twhz3y9w1dQERbmgSaRkfnTeTKbpofwE"
SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
ZERO_PUBKEY = "11111111111111111111111111111111"

JUPITER_DISCRIMINATOR = hashlib.sha256(b"account:VestingEscrow").digest()[:8]
STREAMFLOW_ACCOUNT_LEN = 1104
MAX_LOCKS_FETCHED = 200  # largest by usdc_locked; rest stay unverifiable


def _u64(data: bytes, off: int) -> int:
    return struct.unpack_from("<Q", data, off)[0]


def _pubkey(data: bytes, off: int) -> str:
    return b58encode(data[off:off + 32])


@dataclass
class LockEntry:
    """One RugCheck locker entry after the on-chain read attempt."""

    key: str
    program_id: str | None = None
    locker_type: str | None = None
    token_account: str | None = None
    usdc_locked: float = 0.0
    rugcheck_unlock_ts: int = 0
    # kind: jupiter | streamflow | raydium_burn_earn |
    #       raydium_aggregate | unknown_program
    kind: str = "unknown_program"
    parsed: bool = False
    cancelled: bool = False
    cancelable_by_creator: bool | None = None
    cancelable_by_recipient: bool | None = None
    recipient_changeable_by_creator: bool | None = None
    recipient_changeable_by_recipient: bool | None = None
    onchain_unlock_ts: int | None = None  # Jupiter cliff / Streamflow end
    onchain_end_ts: int | None = None     # fully-unlocked time
    creator: str | None = None
    recipient: str | None = None
    note: str | None = None

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "program_id": self.program_id,
            "type": self.locker_type,
            "token_account": self.token_account,
            "usdc_locked": self.usdc_locked,
            "rugcheck_unlock_ts": self.rugcheck_unlock_ts,
            "kind": self.kind,
            "parsed": self.parsed,
            "cancelled": self.cancelled,
            "cancelable_by_creator": self.cancelable_by_creator,
            "cancelable_by_recipient": self.cancelable_by_recipient,
            "recipient_changeable_by_creator":
                self.recipient_changeable_by_creator,
            "recipient_changeable_by_recipient":
                self.recipient_changeable_by_recipient,
            "onchain_unlock_ts": self.onchain_unlock_ts,
            "onchain_end_ts": self.onchain_end_ts,
            "creator": self.creator,
            "recipient": self.recipient,
            "note": self.note,
        }


@dataclass
class LockerData:
    """Aggregate lock-permission read for one token's lockers."""

    entries: list[LockEntry] = field(default_factory=list)
    locks_total: int = 0        # non-aggregate entries
    locks_parsed: int = 0
    locks_active: int = 0       # parsed, not cancelled, not expired
    locks_cancelled: int = 0    # parsed and cancelled
    locks_expired: int = 0      # parsed, fully unlocked (end < now)
    locks_unverified: int = 0   # non-aggregate, not parsed
    aggregates: int = 0         # Raydium AMM v4 LP-mint aggregates
    any_creator_cancelable: bool = False
    any_recipient_cancelable: bool = False
    any_recipient_changeable: bool = False
    all_verified_non_cancelable: bool = False
    programs_parsed: list[str] = field(default_factory=list)
    source: str = "solana-rpc-lockers"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "locks_total": self.locks_total,
            "locks_parsed": self.locks_parsed,
            "locks_active": self.locks_active,
            "locks_cancelled": self.locks_cancelled,
            "locks_expired": self.locks_expired,
            "locks_unverified": self.locks_unverified,
            "aggregates": self.aggregates,
            "any_creator_cancelable": self.any_creator_cancelable,
            "any_recipient_cancelable": self.any_recipient_cancelable,
            "any_recipient_changeable": self.any_recipient_changeable,
            "all_verified_non_cancelable": self.all_verified_non_cancelable,
            "programs_parsed": self.programs_parsed,
            "entries": [e.to_dict() for e in self.entries],
        }


# ----------------------------------------------------------------------
# Pure parsers (no network)
# ----------------------------------------------------------------------

def parse_jupiter_escrow(entry: LockEntry, owner: str | None,
                         data: bytes) -> LockEntry:
    """Parse a Jupiter Lock VestingEscrow account into `entry`."""
    entry.kind = "jupiter"
    if owner != JUPITER_LOCK_PROGRAM:
        entry.note = f"account owner is {owner}, not Jupiter Lock"
        return entry
    if len(data) < 208:
        entry.note = f"account too short ({len(data)} bytes)"
        return entry
    if data[:8] != JUPITER_DISCRIMINATOR:
        entry.note = "VestingEscrow discriminator mismatch"
        return entry
    update_mode = data[137]
    cancel_mode = data[138]
    if cancel_mode > 3 or update_mode > 3:
        entry.note = (f"mode bytes out of range (cancel={cancel_mode}, "
                      f"update_recipient={update_mode})")
        return entry
    entry.parsed = True
    entry.recipient = _pubkey(data, 8)
    entry.creator = _pubkey(data, 72)
    entry.cancelable_by_creator = cancel_mode in (1, 3)
    entry.cancelable_by_recipient = cancel_mode in (2, 3)
    entry.recipient_changeable_by_creator = update_mode in (1, 3)
    entry.recipient_changeable_by_recipient = update_mode in (2, 3)
    entry.onchain_unlock_ts = _u64(data, 144)  # cliff_time
    entry.onchain_end_ts = (entry.onchain_unlock_ts
                            + _u64(data, 152) * _u64(data, 176))
    entry.cancelled = _u64(data, 200) != 0    # cancelled_at
    return entry


def parse_streamflow_metadata(entry: LockEntry, owner: str | None,
                              data: bytes) -> LockEntry:
    """Parse a Streamflow 1104-byte metadata account into `entry`."""
    entry.kind = "streamflow"
    if owner != STREAMFLOW_PROGRAM:
        entry.note = f"account owner is {owner}, not Streamflow"
        return entry
    if len(data) != STREAMFLOW_ACCOUNT_LEN:
        entry.note = (f"account is {len(data)} bytes, expected "
                      f"{STREAMFLOW_ACCOUNT_LEN} (aligned proxy or "
                      "other layout, not read)")
        return entry
    escrow_tokens = _pubkey(data, 209)
    expected = entry.token_account
    if expected and expected != ZERO_PUBKEY and escrow_tokens != expected:
        entry.note = ("escrow_tokens field does not match RugCheck "
                      "tokenAccount, layout not trusted")
        return entry
    flags = data[457:463]
    if any(b not in (0, 1) for b in flags):
        entry.note = f"permission flag bytes out of range {list(flags)}"
        return entry
    start = _u64(data, 409)
    end = _u64(data, 33)
    if end <= 0 or end < start:
        entry.note = f"implausible schedule (start={start}, end={end})"
        return entry
    entry.parsed = True
    entry.creator = _pubkey(data, 49)    # sender
    entry.recipient = _pubkey(data, 113)
    entry.cancelable_by_creator = bool(data[457])    # by sender
    entry.cancelable_by_recipient = bool(data[458])
    entry.recipient_changeable_by_creator = bool(data[460])  # transferable
    entry.recipient_changeable_by_recipient = bool(data[461])
    entry.onchain_unlock_ts = end
    entry.onchain_end_ts = end
    entry.cancelled = _u64(data, 25) != 0  # canceled_at
    return entry


def classify_raydium_entry(entry: LockEntry, owner: str | None,
                           data: bytes) -> LockEntry:
    """Classify a Raydium-program locker entry (no permission read)."""
    if entry.program_id == RAYDIUM_LOCK_PROGRAM:
        entry.kind = "raydium_burn_earn"
        if owner == RAYDIUM_LOCK_PROGRAM:
            entry.parsed = True
            entry.cancelable_by_creator = False
            entry.cancelable_by_recipient = False
            entry.recipient_changeable_by_creator = False
            entry.recipient_changeable_by_recipient = False
            entry.note = ("Burn & Earn lock: program IDL has no unlock "
                          "or cancel instruction, permanent by design")
        else:
            entry.note = (f"account owner is {owner}, not the Raydium "
                          "lock program")
        return entry
    entry.kind = "raydium_aggregate"
    if owner in (SPL_TOKEN_PROGRAM, TOKEN_2022_PROGRAM) and len(data) == 82:
        entry.note = ("key is the LP mint: per-market aggregate, no "
                      "lock account exists to read")
    else:
        entry.note = (f"key account owner is {owner} ({len(data)} bytes), "
                      "not an LP mint as expected")
    return entry


def aggregate(entries: list[LockEntry],
              now_ts: float | None = None) -> LockerData:
    """Fold per-entry reads into the aggregate the rules consume.

    Cancelled and fully-unlocked (end < now) locks are excluded
    from the active-permission assessment: their permissions no
    longer constrain anything (expiry itself is lp_lock_quality's
    domain). They are still counted and reported.
    """
    now_ts = time.time() if now_ts is None else now_ts
    out = LockerData(entries=entries)
    programs: set[str] = set()
    for e in entries:
        if e.kind == "raydium_aggregate":
            out.aggregates += 1
            continue
        out.locks_total += 1
        if not e.parsed:
            out.locks_unverified += 1
            continue
        out.locks_parsed += 1
        if e.program_id:
            programs.add(e.program_id)
        if e.cancelled:
            out.locks_cancelled += 1
            continue
        if e.onchain_end_ts and e.onchain_end_ts < now_ts:
            out.locks_expired += 1
            continue
        out.locks_active += 1
        if e.cancelable_by_creator:
            out.any_creator_cancelable = True
        if e.cancelable_by_recipient:
            out.any_recipient_cancelable = True
        if (e.recipient_changeable_by_creator
                or e.recipient_changeable_by_recipient):
            out.any_recipient_changeable = True
    out.programs_parsed = sorted(programs)
    out.all_verified_non_cancelable = (
        out.locks_active > 0
        and out.locks_unverified == 0
        and not out.any_creator_cancelable
        and not out.any_recipient_cancelable)
    return out


# ----------------------------------------------------------------------
# RPC client
# ----------------------------------------------------------------------

class LockerClient:
    """Sequential, throttled, cached locker-account fetcher. Read-only RPC."""

    def __init__(self, rpc_url: str = RPC_URL, timeout: int = 20,
                 retries: int = 3, min_interval: float = 1.0):
        self.rpc_url = rpc_url
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[tuple, LockerData | None] = {}
        self._cache_lock = threading.Lock()
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("solana-rpc-public", self.min_interval).wait()

    def _get_multiple_accounts(self, addresses: list[str]) -> dict | None:
        """address -> {owner, data bytes} (None value = account missing).

        Returns None on transport/RPC failure (never fabricated).
        """
        out: dict[str, dict | None] = {}
        for i in range(0, len(addresses), 100):
            batch = addresses[i:i + 100]
            payload = json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "getMultipleAccounts",
                "params": [batch, {"encoding": "base64",
                                   "commitment": "confirmed"}],
            }).encode("utf-8")
            result = None
            for attempt in range(self.retries):
                self._throttle()
                try:
                    req = urllib.request.Request(
                        self.rpc_url, data=payload, method="POST",
                        headers={"Content-Type": "application/json",
                                 "User-Agent": USER_AGENT})
                    with urllib.request.urlopen(req,
                                                timeout=self.timeout) as resp:
                        body = json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    self.last_error = f"HTTP {e.code} getMultipleAccounts"
                    if e.code == 429 and attempt < self.retries - 1:
                        wait = int(e.headers.get("Retry-After", "10") or 10)
                        time.sleep(min(wait, 60))
                        continue
                    return None
                except (urllib.error.URLError, TimeoutError, ValueError,
                        OSError, http.client.HTTPException) as e:
                    self.last_error = f"{type(e).__name__}: {e}"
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
                result = body.get("result") or {}
                break
            if result is None:
                return None
            for addr, val in zip(batch, result.get("value") or []):
                if val is None:
                    out[addr] = None
                    continue
                raw = val.get("data") or []
                try:
                    data = base64.b64decode(raw[0]) if raw else b""
                except (ValueError, TypeError):
                    data = b""
                out[addr] = {"owner": val.get("owner"), "data": data}
        return out

    def get(self, lockers: list[dict] | None) -> LockerData | None:
        """LockerData for RugCheck locker entries, or None on RPC failure.

        `lockers` items come from RugCheckData.lockers (dicts with
        key / program_id / token_account / unlock_ts / usdc_locked /
        type). An empty list returns an empty LockerData without any
        RPC call. Entries past MAX_LOCKS_FETCHED (largest first) are
        kept as unverifiable, so the aggregate can never claim full
        verification it did not perform.
        """
        if not lockers:
            return LockerData()
        cache_key = tuple(sorted(str(e.get("key")) for e in lockers
                                 if isinstance(e, dict)))
        with self._cache_lock:
            if cache_key in self._cache:
                return self._cache[cache_key]
        entries: list[LockEntry] = []
        for raw in lockers:
            if not isinstance(raw, dict) or not raw.get("key"):
                continue
            entries.append(LockEntry(
                key=str(raw["key"]),
                program_id=raw.get("program_id"),
                locker_type=raw.get("type"),
                token_account=raw.get("token_account"),
                usdc_locked=float(raw.get("usdc_locked") or 0.0),
                rugcheck_unlock_ts=int(raw.get("unlock_ts") or 0),
            ))
        ranked = sorted(entries, key=lambda e: e.usdc_locked, reverse=True)
        fetch_keys = [e.key for e in ranked[:MAX_LOCKS_FETCHED]]
        accounts = self._get_multiple_accounts(fetch_keys)
        if accounts is None:
            with self._cache_lock:
                self._cache[cache_key] = None

            return None
        for e in entries:
            if e.key not in accounts:
                e.note = "not fetched (locker cap reached)"
                continue
            acct = accounts[e.key]
            if acct is None:
                e.note = "lock account not found on-chain (closed?)"
                if e.program_id == JUPITER_LOCK_PROGRAM:
                    e.kind = "jupiter"
                elif e.program_id == STREAMFLOW_PROGRAM:
                    e.kind = "streamflow"
                elif e.program_id in (RAYDIUM_AMM_V4_PROGRAM,
                                      RAYDIUM_LOCK_PROGRAM):
                    e.kind = ("raydium_burn_earn"
                              if e.program_id == RAYDIUM_LOCK_PROGRAM
                              else "raydium_aggregate")
                continue
            owner, data = acct["owner"], acct["data"]
            if e.program_id == JUPITER_LOCK_PROGRAM:
                parse_jupiter_escrow(e, owner, data)
            elif e.program_id == STREAMFLOW_PROGRAM:
                parse_streamflow_metadata(e, owner, data)
            elif e.program_id in (RAYDIUM_AMM_V4_PROGRAM,
                                  RAYDIUM_LOCK_PROGRAM):
                classify_raydium_entry(e, owner, data)
            else:
                e.kind = "unknown_program"
                e.note = f"no parser for locker program {e.program_id}"
        result = aggregate(entries)
        with self._cache_lock:
            self._cache[cache_key] = result

        return result
