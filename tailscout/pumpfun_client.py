"""pump.fun BondingCurve client (stdlib only, read-only Solana RPC).

Ground truth for bonding-curve stage, replacing the LP>=99.9% + age<48h
heuristic (references-extra-2026-12-04.md §2.1, G4):

- The BondingCurve account is a PDA with seeds ["bonding-curve", mint]
  under the pump.fun program 6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P.
- Account layout (Anchor, from pump-public-docs idl/pump.json via
  DeepWiki "Bonding Curve Mechanism"): 8-byte discriminator, then
  virtual_token_reserves u64, virtual_sol_reserves u64,
  real_token_reserves u64, real_sol_reserves u64, token_total_supply
  u64, complete bool (1 byte, offset 48), creator Pubkey (32 bytes).
  Completion = complete == true AND real_token_reserves == 0; the flag
  never reverts. Graduations migrate to PumpSwap since Mar 2025 (§2.2).
- Layout sanity: the 8-byte discriminator must equal
  sha256("account:BondingCurve")[:8] and token_total_supply must equal
  the documented constant 1,000,000,000,000,000. If either check
  fails, the stage is reported "unknown" rather than trusting a
  possibly shifted flag offset. Accounts observed live 2026-12-04 are
  206 bytes (fields appended after `creator` in later program
  versions); pre-creator-fee accounts may be 49 bytes. The flag
  offset is unchanged either way.

PDA derivation is implemented in pure Python (hashlib sha256 + an
ed25519 decompress/on-curve check with stdlib big-int math), so no
third-party Solana library is needed. The on-curve test mirrors
curve25519-dalek's CompressedEdwardsY::decompress: non-canonical y
(>= p) and "negative zero" (x == 0 with sign bit set) fail to
decompress and therefore count as off-curve for PDA purposes.

RPC: POST getAccountInfo (base64) to the public mainnet-beta endpoint.
Non-indexed method, reliable on free endpoints (references §6.2);
mainnet-beta caps ~40 req/10s per method, so calls are throttled and
429s retried with backoff. Missing account (value == null) means the
mint has no bonding curve -> stage "not_pumpfun". Transport/RPC
failures return None (stage "unknown") — never fabricated.
"""

from __future__ import annotations
from .rate_limit import shared_limiter

import base64
import http.client
import hashlib
import json
import struct
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

PUMP_PROGRAM_ID = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
RPC_URL = "https://api.mainnet-beta.solana.com"
USER_AGENT = "tailscout/0.1 (+https://github.com/Fertamax)"

ON_CURVE, GRADUATED, NOT_PUMPFUN, UNKNOWN = (
    "on_curve", "graduated", "not_pumpfun", "unknown")

# Jupiter tokens API `launchpad` slugs that mean pump.fun. Every
# other non-empty slug (letsbonk.fun, raydium-launchlab, stonkfun,
# met-dbc, jup-studio, ...) is a non-pump.fun launchpad.
PUMPFUN_SLUGS = frozenset({"pump.fun", "pumpfun", "pump"})


def is_pumpfun_slug(slug) -> bool:
    return isinstance(slug, str) and slug.strip().lower() in PUMPFUN_SLUGS


def is_other_launchpad(slug) -> bool:
    """True when Jupiter names a launchpad that is not pump.fun."""
    return (isinstance(slug, str) and bool(slug.strip())
            and not is_pumpfun_slug(slug))

_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {c: i for i, c in enumerate(_B58_ALPHABET)}

# ed25519 field prime and curve constant d = -121665/121666 (mod p).
_P = 2 ** 255 - 19
_D = (-121665 * pow(121666, _P - 2, _P)) % _P

# Documented constant total supply (base units) for pump.fun tokens.
EXPECTED_TOTAL_SUPPLY = 1_000_000_000_000_000

# Anchor account discriminator: sha256("account:BondingCurve")[:8].
# Verified live 2026-12-04 against on-curve and graduated accounts.
BONDING_CURVE_DISCRIMINATOR = bytes.fromhex("17b7f83760d8ac60")

# BondingCurve field offsets (8-byte Anchor discriminator first).
_OFF_VIRTUAL_TOKEN = 8
_OFF_VIRTUAL_SOL = 16
_OFF_REAL_TOKEN = 24
_OFF_REAL_SOL = 32
_OFF_TOTAL_SUPPLY = 40
_OFF_COMPLETE = 48
_MIN_ACCOUNT_LEN = 49  # through the complete flag; creator may be absent


# ----------------------------------------------------------------------
# base58
# ----------------------------------------------------------------------

def b58decode(text: str) -> bytes:
    """Decode a base58 string (Bitcoin/Solana alphabet)."""
    if not isinstance(text, str) or not text:
        raise ValueError("empty base58 string")
    num = 0
    for ch in text:
        idx = _B58_INDEX.get(ch)
        if idx is None:
            raise ValueError(f"invalid base58 character: {ch!r}")
        num = num * 58 + idx
    pad = len(text) - len(text.lstrip("1"))
    body = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    return b"\x00" * pad + body


def b58encode(data: bytes) -> str:
    """Encode bytes as base58 (Bitcoin/Solana alphabet)."""
    if not data:
        return ""
    pad = len(data) - len(data.lstrip(b"\x00"))
    num = int.from_bytes(data, "big")
    chars = []
    while num:
        num, rem = divmod(num, 58)
        chars.append(_B58_ALPHABET[rem])
    return "1" * pad + "".join(reversed(chars))


# ----------------------------------------------------------------------
# ed25519 on-curve check + PDA derivation
# ----------------------------------------------------------------------

def is_on_curve(compressed: bytes) -> bool:
    """True if the 32-byte compressed Edwards point decompresses.

    Mirrors curve25519-dalek decompress semantics: y must be canonical
    (< p), x^2 = (y^2 - 1) / (d*y^2 + 1) must have a square root, and
    x == 0 with the sign bit set ("negative zero") is rejected.
    """
    if len(compressed) != 32:
        return False
    sign = compressed[31] >> 7
    y = int.from_bytes(compressed, "little") & ((1 << 255) - 1)
    if y >= _P:
        return False
    y2 = (y * y) % _P
    denom = (_D * y2 + 1) % _P
    if denom == 0:
        return False
    xx = ((y2 - 1) % _P) * pow(denom, _P - 2, _P) % _P
    if xx == 0:
        return sign == 0  # negative zero does not decompress
    # Legendre symbol: 1 -> quadratic residue -> sqrt exists.
    return pow(xx, (_P - 1) // 2, _P) == 1


def find_program_address(seeds: list[bytes],
                         program_id: bytes) -> tuple[bytes, int]:
    """Solana PDA derivation: sha256(seeds || bump || program || marker),
    bump searched 255 -> 0 for the first off-curve hash."""
    if len(program_id) != 32:
        raise ValueError("program_id must be 32 bytes")
    for bump in range(255, -1, -1):
        h = hashlib.sha256()
        for seed in seeds:
            h.update(seed)
        h.update(bytes([bump]))
        h.update(program_id)
        h.update(b"ProgramDerivedAddress")
        candidate = h.digest()
        if not is_on_curve(candidate):
            return candidate, bump
    raise ValueError("no viable PDA bump found")


def bonding_curve_address(mint: str) -> str:
    """Base58 BondingCurve PDA for a mint: seeds ["bonding-curve", mint]."""
    mint_bytes = b58decode(mint)
    if len(mint_bytes) != 32:
        raise ValueError(f"mint is not a 32-byte pubkey: {mint!r}")
    addr, _bump = find_program_address(
        [b"bonding-curve", mint_bytes], b58decode(PUMP_PROGRAM_ID))
    return b58encode(addr)


# ----------------------------------------------------------------------
# BondingCurve account parsing
# ----------------------------------------------------------------------

@dataclass
class CurveData:
    mint: str
    curve_address: str
    stage: str = UNKNOWN
    complete: bool | None = None
    virtual_token_reserves: int | None = None
    virtual_sol_reserves: int | None = None
    real_token_reserves: int | None = None
    real_sol_reserves: int | None = None
    token_total_supply: int | None = None
    layout_sane: bool = False
    account_exists: bool = False
    owner: str | None = None
    note: str | None = None
    source: str = "solana-rpc-pumpfun"

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "curve_address": self.curve_address,
            "stage": self.stage,
            "complete": self.complete,
            "virtual_token_reserves": self.virtual_token_reserves,
            "virtual_sol_reserves": self.virtual_sol_reserves,
            "real_token_reserves": self.real_token_reserves,
            "real_sol_reserves": self.real_sol_reserves,
            "token_total_supply": self.token_total_supply,
            "layout_sane": self.layout_sane,
            "account_exists": self.account_exists,
            "owner": self.owner,
            "note": self.note,
        }


def _u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


def parse_bonding_curve(mint: str, curve_address: str, account: dict) -> CurveData:
    """Normalize a getAccountInfo `value` object into CurveData.

    Pure function, no network. `account` is the RPC value dict with
    `owner` and `data` ([base64, "base64"]).
    """
    out = CurveData(mint=mint, curve_address=curve_address,
                    account_exists=True, owner=account.get("owner"))
    if out.owner != PUMP_PROGRAM_ID:
        out.stage = NOT_PUMPFUN
        out.note = (f"account at curve PDA owned by {out.owner}, "
                    "not the pump.fun program")
        return out
    raw = account.get("data") or []
    if not (isinstance(raw, list) and len(raw) >= 2 and raw[1] == "base64"):
        out.note = "unexpected account data encoding"
        return out
    try:
        data = base64.b64decode(raw[0])
    except (ValueError, TypeError) as e:
        out.note = f"base64 decode failed: {e}"
        return out
    if len(data) < _MIN_ACCOUNT_LEN:
        out.note = f"account too short for BondingCurve layout ({len(data)} bytes)"
        return out
    if data[:8] != BONDING_CURVE_DISCRIMINATOR:
        out.note = ("account discriminator is not BondingCurve "
                    f"({data[:8].hex()}); layout unverified, flag not trusted")
        return out
    out.virtual_token_reserves = _u64(data, _OFF_VIRTUAL_TOKEN)
    out.virtual_sol_reserves = _u64(data, _OFF_VIRTUAL_SOL)
    out.real_token_reserves = _u64(data, _OFF_REAL_TOKEN)
    out.real_sol_reserves = _u64(data, _OFF_REAL_SOL)
    out.token_total_supply = _u64(data, _OFF_TOTAL_SUPPLY)
    out.complete = data[_OFF_COMPLETE] != 0
    out.layout_sane = out.token_total_supply == EXPECTED_TOTAL_SUPPLY
    if not out.layout_sane:
        out.note = (f"token_total_supply {out.token_total_supply} != documented "
                    f"{EXPECTED_TOTAL_SUPPLY}; layout unverified, flag not trusted")
        return out  # stage stays UNKNOWN
    out.stage = GRADUATED if out.complete else ON_CURVE
    return out


# ----------------------------------------------------------------------
# RPC client
# ----------------------------------------------------------------------

class PumpFunClient:
    """Sequential, throttled, cached BondingCurve fetcher. Read-only RPC."""

    def __init__(self, rpc_url: str = RPC_URL, timeout: int = 20,
                 retries: int = 3, min_interval: float = 1.0):
        self.rpc_url = rpc_url
        self.timeout = timeout
        self.retries = retries
        self.min_interval = min_interval
        self._cache: dict[str, CurveData | None] = {}
        self._cache_lock = threading.Lock()
        self._last_call = 0.0
        self.last_error: str | None = None

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("solana-rpc-public", self.min_interval).wait()

    def _get_account_info(self, address: str) -> dict | None:
        """RPC getAccountInfo `value`, or None on transport/RPC failure.

        A missing account returns {"value": None} from the RPC — that is
        a successful answer (not_pumpfun), distinguished by the caller.
        """
        payload = json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "getAccountInfo",
            "params": [address, {"encoding": "base64",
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

    def get(self, mint: str) -> CurveData | None:
        """CurveData for a mint (cached), or None on RPC failure.

        Missing curve account -> CurveData with stage "not_pumpfun"
        (a real answer, not a failure). Invalid mint -> None.
        """
        with self._cache_lock:
            if mint in self._cache:
                return self._cache[mint]
        try:
            curve = bonding_curve_address(mint)
        except ValueError as e:
            self.last_error = f"invalid mint: {e}"
            with self._cache_lock:
                self._cache[mint] = None

            return None
        result = self._get_account_info(curve)
        if result is None:
            with self._cache_lock:
                self._cache[mint] = None

            return None
        value = result.get("value")
        if value is None:
            data = CurveData(mint=mint, curve_address=curve,
                             stage=NOT_PUMPFUN, account_exists=False,
                             note="no BondingCurve account at derived PDA")
        else:
            data = parse_bonding_curve(mint, curve, value)
        with self._cache_lock:
            self._cache[mint] = data

        return data
