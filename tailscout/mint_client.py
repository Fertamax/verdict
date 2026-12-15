"""Solana mint-account client (stdlib only, read-only RPC).

Reads a token's mint account via getAccountInfo to detect dangerous
Token-2022 extensions (risk-references-2026-12-04.md R5/R1): permanent
delegate, transfer hook, pausable, non-transferable, default account
state frozen, transfer fee. These live only in the mint account —
GeckoTerminal token/info does not surface them, and a Token-2022 mint
can pass every authority/holder rule while being unsellable.

Parsing strategy: request `jsonParsed` first (RPC returns
parsed.info.extensions with named states). If the RPC returns raw
data instead, fall back to a base64 request and parse the Token-2022
extension TLVs directly (mint base = 82 bytes, account-type byte at
82, then type u16 LE / length u16 LE / value entries).

Program IDs: classic SPL Token
TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA; Token-2022
TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb.

Transfer-fee bps: both the older and newer scheduled fees are read
and the maximum is reported (the current epoch is not fetched, so
the max is the conservative figure). Failures return None — never
fabricated.
"""

from __future__ import annotations

import base64
import http.client
import json
import struct
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .pumpfun_client import RPC_URL, USER_AGENT, b58encode
from .rate_limit import shared_limiter

SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
ZERO_PUBKEY = "11111111111111111111111111111111"

# Token-2022 ExtensionType ids (spl-token-2022 interface).
EXT_TRANSFER_FEE_CONFIG = 1
EXT_MINT_CLOSE_AUTHORITY = 3
EXT_CONFIDENTIAL_TRANSFER_MINT = 4
EXT_DEFAULT_ACCOUNT_STATE = 6
EXT_INTEREST_BEARING_CONFIG = 10
EXT_SCALED_UI_AMOUNT = 25
EXT_NON_TRANSFERABLE = 9
EXT_PERMANENT_DELEGATE = 12
EXT_TRANSFER_HOOK = 14
EXT_PAUSABLE = 26

_EXT_NAMES = {
    1: "transferFeeConfig", 2: "transferFeeAmount",
    3: "mintCloseAuthority", 4: "confidentialTransferMint",
    5: "confidentialTransferAccount", 6: "defaultAccountState",
    7: "immutableOwner", 8: "memoTransfer", 9: "nonTransferable",
    10: "interestBearingConfig", 11: "cpiGuard", 12: "permanentDelegate",
    13: "nonTransferableAccount", 14: "transferHook",
    15: "transferHookAccount", 16: "confidentialTransferFeeConfig",
    17: "confidentialTransferFeeAmount", 18: "metadataPointer",
    19: "tokenMetadata", 20: "groupPointer", 21: "tokenGroup",
    22: "groupMemberPointer", 23: "tokenGroupMember",
    24: "confidentialMintBurn", 25: "scaledUiAmount", 26: "pausable",
    27: "pausableAccount",
}

_MINT_BASE_LEN = 82  # SPL mint account size before extensions


def _pubkey_or_none(value) -> str | None:
    """Normalize a pubkey string; zero pubkey / empty means unset."""
    if not value or not isinstance(value, str):
        return None
    return None if value == ZERO_PUBKEY else value


@dataclass
class MintData:
    mint: str
    owner: str | None = None
    program: str | None = None  # "spl-token" | "token-2022" | owner
    extensions: list[str] = field(default_factory=list)
    permanent_delegate: str | None = None
    transfer_hook_program: str | None = None
    transfer_hook_authority: str | None = None
    pausable: bool = False
    paused: bool | None = None
    non_transferable: bool = False
    default_account_state: str | None = None  # initialized|frozen|uninitialized
    transfer_fee_bps: int | None = None
    transfer_fee_authority: str | None = None
    # Extended issuer controls (round 4, risk-references-round4):
    # confidential transfers hide balances/amounts; scaled-UI and
    # interest-bearing change the DISPLAYED balance via a live
    # authority; mint close authority can close the mint account.
    confidential_transfer: bool = False
    confidential_authority: str | None = None
    scaled_ui_multiplier: str | None = None
    scaled_ui_authority: str | None = None
    interest_bearing: bool = False
    interest_rate_authority: str | None = None
    mint_close_authority: str | None = None
    note: str | None = None
    source: str = "solana-rpc-mint"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "owner": self.owner,
            "program": self.program,
            "extensions": self.extensions,
            "permanent_delegate": self.permanent_delegate,
            "transfer_hook_program": self.transfer_hook_program,
            "transfer_hook_authority": self.transfer_hook_authority,
            "pausable": self.pausable,
            "paused": self.paused,
            "non_transferable": self.non_transferable,
            "default_account_state": self.default_account_state,
            "transfer_fee_bps": self.transfer_fee_bps,
            "transfer_fee_authority": self.transfer_fee_authority,
            "confidential_transfer": self.confidential_transfer,
            "confidential_authority": self.confidential_authority,
            "scaled_ui_multiplier": self.scaled_ui_multiplier,
            "scaled_ui_authority": self.scaled_ui_authority,
            "interest_bearing": self.interest_bearing,
            "interest_rate_authority": self.interest_rate_authority,
            "mint_close_authority": self.mint_close_authority,
            "note": self.note,
        }


def _program_label(owner: str | None) -> str | None:
    if owner == SPL_TOKEN_PROGRAM:
        return "spl-token"
    if owner == TOKEN_2022_PROGRAM:
        return "token-2022"
    return owner


# ----------------------------------------------------------------------
# jsonParsed parsing
# ----------------------------------------------------------------------

def parse_mint_jsonparsed(mint: str, account: dict) -> MintData:
    """Normalize a jsonParsed getAccountInfo `value` into MintData.

    Pure function, no network.
    """
    out = MintData(mint=mint, owner=account.get("owner"))
    out.program = _program_label(out.owner)
    data = account.get("data") or {}
    parsed = data.get("parsed") if isinstance(data, dict) else None
    if not parsed:
        out.note = "account data not jsonParsed"
        return out
    if parsed.get("type") != "mint":
        out.note = f"account is not a mint (parsed type={parsed.get('type')!r})"
        return out
    info = parsed.get("info") or {}
    for ext in info.get("extensions") or []:
        if not isinstance(ext, dict):
            continue
        name = ext.get("extension")
        state = ext.get("state") or {}
        if name:
            out.extensions.append(str(name))
        if name == "permanentDelegate":
            out.permanent_delegate = _pubkey_or_none(state.get("delegate"))
        elif name == "transferHook":
            out.transfer_hook_program = _pubkey_or_none(state.get("programId"))
            out.transfer_hook_authority = _pubkey_or_none(state.get("authority"))
        elif name in ("pausable", "pausableConfig"):
            # jsonParsed name is "pausableConfig" (verified live
            # 2026-12-05 on TSLAx); older docs say "pausable".
            out.pausable = True
            out.paused = bool(state.get("paused"))
        elif name == "confidentialTransferMint":
            out.confidential_transfer = True
            out.confidential_authority = _pubkey_or_none(
                state.get("authority"))
        elif name in ("scaledUiAmountConfig", "scaledUiAmount"):
            mult = state.get("multiplier")
            out.scaled_ui_multiplier = (
                str(mult) if mult is not None else None)
            out.scaled_ui_authority = _pubkey_or_none(
                state.get("authority"))
        elif name == "interestBearingConfig":
            out.interest_bearing = True
            out.interest_rate_authority = _pubkey_or_none(
                state.get("rateAuthority"))
        elif name == "mintCloseAuthority":
            out.mint_close_authority = _pubkey_or_none(
                state.get("closeAuthority"))
        elif name == "nonTransferable":
            out.non_transferable = True
        elif name == "defaultAccountState":
            raw = str(state.get("accountState") or "").lower()
            out.default_account_state = raw or None
        elif name == "transferFeeConfig":
            bps = []
            for key in ("olderTransferFee", "newerTransferFee"):
                fee = state.get(key) or {}
                val = fee.get("transferFeeBasisPoints")
                if isinstance(val, int):
                    bps.append(val)
            out.transfer_fee_bps = max(bps) if bps else None
            out.transfer_fee_authority = _pubkey_or_none(
                state.get("transferFeeConfigAuthority"))
    return out


# ----------------------------------------------------------------------
# base64 TLV parsing (fallback)
# ----------------------------------------------------------------------

def parse_mint_base64(mint: str, account: dict) -> MintData:
    """Normalize a base64 getAccountInfo `value` into MintData.

    Parses Token-2022 extension TLVs after the 82-byte mint base.
    Pure function, no network.
    """
    out = MintData(mint=mint, owner=account.get("owner"))
    out.program = _program_label(out.owner)
    raw = account.get("data") or []
    if not (isinstance(raw, list) and len(raw) >= 2 and raw[1] == "base64"):
        out.note = "unexpected account data encoding"
        return out
    try:
        data = base64.b64decode(raw[0])
    except (ValueError, TypeError) as e:
        out.note = f"base64 decode failed: {e}"
        return out
    if out.program != "token-2022":
        return out  # classic SPL mint: no extensions possible
    if len(data) <= _MINT_BASE_LEN:
        out.note = "token-2022 mint without extension area"
        return out
    # Byte 82 = account type (1 = Mint); TLV entries follow.
    pos = _MINT_BASE_LEN + 1
    while pos + 4 <= len(data):
        ext_type, ext_len = struct.unpack_from("<HH", data, pos)
        pos += 4
        if ext_type == 0:
            break  # Uninitialized padding
        value = data[pos:pos + ext_len]
        if len(value) < ext_len:
            out.note = "truncated extension TLV"
            break
        out.extensions.append(_EXT_NAMES.get(ext_type, f"type{ext_type}"))
        if ext_type == EXT_PERMANENT_DELEGATE and len(value) >= 32:
            out.permanent_delegate = _pubkey_or_none(b58encode(value[:32]))
        elif ext_type == EXT_TRANSFER_HOOK and len(value) >= 64:
            out.transfer_hook_authority = _pubkey_or_none(b58encode(value[:32]))
            out.transfer_hook_program = _pubkey_or_none(b58encode(value[32:64]))
        elif ext_type == EXT_PAUSABLE and len(value) >= 33:
            out.pausable = True
            out.paused = value[32] != 0
        elif ext_type == EXT_NON_TRANSFERABLE:
            out.non_transferable = True
        elif ext_type == EXT_DEFAULT_ACCOUNT_STATE and len(value) >= 1:
            out.default_account_state = {0: "uninitialized",
                                         1: "initialized",
                                         2: "frozen"}.get(value[0])
        elif ext_type == EXT_TRANSFER_FEE_CONFIG and len(value) >= 108:
            older_bps = struct.unpack_from("<H", value, 88)[0]
            newer_bps = struct.unpack_from("<H", value, 106)[0]
            out.transfer_fee_bps = max(older_bps, newer_bps)
            out.transfer_fee_authority = _pubkey_or_none(b58encode(value[:32]))
        elif ext_type == EXT_MINT_CLOSE_AUTHORITY and len(value) >= 32:
            out.mint_close_authority = _pubkey_or_none(b58encode(value[:32]))
        elif ext_type == EXT_CONFIDENTIAL_TRANSFER_MINT and len(value) >= 32:
            out.confidential_transfer = True
            out.confidential_authority = _pubkey_or_none(b58encode(value[:32]))
        elif ext_type == EXT_INTEREST_BEARING_CONFIG and len(value) >= 32:
            out.interest_bearing = True
            out.interest_rate_authority = _pubkey_or_none(b58encode(value[:32]))
        elif ext_type == EXT_SCALED_UI_AMOUNT and len(value) >= 40:
            out.scaled_ui_authority = _pubkey_or_none(b58encode(value[:32]))
            mult = struct.unpack_from("<d", value, 32)[0]
            out.scaled_ui_multiplier = repr(mult)
        pos += ext_len
    return out


# ----------------------------------------------------------------------
# RPC client
# ----------------------------------------------------------------------

class MintClient:
    """Sequential, throttled, cached mint-account fetcher. Read-only RPC."""

    def __init__(self, rpc_url: str = RPC_URL, timeout: int = 20,
                 retries: int = 3, min_interval: float = 1.0):
        self.rpc_url = rpc_url
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, MintData | None] = {}
        self._cache_lock = threading.Lock()
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("solana-rpc-public", self.min_interval).wait()

    def _get_account_info(self, address: str, encoding: str) -> dict | None:
        """RPC getAccountInfo `result`, or None on transport/RPC failure."""
        payload = json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "getAccountInfo",
            "params": [address, {"encoding": encoding,
                                 "commitment": "confirmed"}],
        }).encode("utf-8")
        for attempt in range(self.retries):
            self._throttle()
            try:
                req = urllib.request.Request(
                    self.rpc_url, data=payload, method="POST",
                    headers={"Content-Type": "application/json",
                             "User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = f"HTTP {e.code} for {address}"
                if e.code == 429 and attempt < self.retries - 1:
                    wait = int(e.headers.get("Retry-After", "10") or 10)
                    time.sleep(min(wait, 60))
                    continue
                return None
            except (urllib.error.URLError, TimeoutError, ValueError, OSError, http.client.HTTPException) as e:
                self.last_error = f"{type(e).__name__}: {e}"
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return None
            if "error" in body:
                err = body["error"] or {}
                self.last_error = f"RPC error {err.get('code')}: {err.get('message')}"
                if err.get("code") == 429 and attempt < self.retries - 1:
                    time.sleep(10 * (attempt + 1))
                    continue
                return None
            return body.get("result") or {}
        return None

    def get(self, mint: str) -> MintData | None:
        """MintData for a mint (cached), or None on RPC failure.

        jsonParsed first; if the account comes back unparsed, retry
        with base64 and parse extension TLVs directly.
        """
        with self._cache_lock:
            if mint in self._cache:
                return self._cache[mint]
        result = self._get_account_info(mint, "jsonParsed")
        if result is None:
            with self._cache_lock:
                self._cache[mint] = None

            return None
        value = result.get("value")
        if value is None:
            data = MintData(mint=mint, note="mint account not found")
            with self._cache_lock:
                self._cache[mint] = data

            return data
        data = parse_mint_jsonparsed(mint, value)
        if data.note == "account data not jsonParsed":
            result64 = self._get_account_info(mint, "base64")
            if result64 is None:
                with self._cache_lock:
                    self._cache[mint] = None

                return None
            value64 = result64.get("value")
            if value64 is not None:
                data = parse_mint_base64(mint, value64)
        with self._cache_lock:
            self._cache[mint] = data

        return data
