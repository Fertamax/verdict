"""Hybrid Solana RPC transport (stdlib only).

Endpoint chain, in order:
- HELIUS_VIA_CONNECTOR=1 (explicit opt-in, Muse local runs):
  Helius primary through the custom.helius connector helper
  subprocess, which applies the Secure Vault surrogate itself;
  no key exists in this process, its environment, or any file.
  Public mainnet-beta RPC is the automatic per-call fallback.
- HELIUS_API_KEY set (real environment or local .env, gitignored):
  Helius primary (https://mainnet.helius-rpc.com/?api-key=<key>),
  public mainnet-beta RPC as automatic fallback.
- No key: public mainnet-beta RPC only (keyless, the hosted
  Railway service runs this way).
- An explicit rpc_url argument replaces the chain with that single
  endpoint (tests, custom providers).

Failover is per call: a failed attempt (transport error, timeout,
HTTP error, RPC 429) moves to the next endpoint on the next
attempt, so one dead or rate-limited endpoint does not fail the
whole check. The retry budget is shared and bounded: at most
retries x endpoints attempts per call, never an open loop. The
endpoint that served the last successful call is recorded as
last_source ("solana-rpc-helius" / "solana-rpc-public") so results
can label where their figures came from.

Signature-scan caps follow the primary endpoint: 10,000 on the
Helius path (archival calls are reliable there), 3,000 on the
public path (large responses truncate on some egress paths,
observed live 2026-12-05).

The key is read from the environment only and placed in the
request URL. It is never printed, logged, committed, or written
into any output; error strings are scrubbed of it defensively. A
key held in an external vault (for example Muse's Secure
Vault) cannot be read by this code: local Helius use requires the
user to put their own key in .env (see .env.example), or, inside
Muse, the connector mode above, where the vault surrogate is
applied by the connector helper and this code never sees a key.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .rate_limit import shared_limiter

PUBLIC_RPC_URL = "https://api.mainnet-beta.solana.com"
HELIUS_RPC_BASE = "https://mainnet.helius-rpc.com/"

PUBLIC_SIG_CAP = 3000
HELIUS_SIG_CAP = 10000

LABEL_HELIUS = "solana-rpc-helius"
LABEL_PUBLIC = "solana-rpc-public"
LABEL_CUSTOM = "solana-rpc-custom"

# Connector mode (Muse local runs only): the custom.helius
# helper applies the Secure Vault surrogate; this code only ever
# exchanges plain JSON-RPC with it over stdio. Explicit opt-in
# only, never auto-detected, so standalone and hosted behavior
# cannot change by accident.
CONNECTOR_URL = "connector://custom.helius"
CONNECTOR_HELPER_DEFAULT = os.path.expanduser(
    "~/workspace/custom-connectors/custom.helius/bin/helius_rpc.py")
_CONNECTOR_TRUE = {"1", "true", "yes", "on"}
_SURROGATE_RE = re.compile(r"hsurr:[A-Za-z0-9_\-]+")


def connector_helper_path(environ: dict | None = None) -> str:
    env = os.environ if environ is None else environ
    return str(env.get("HELIUS_CONNECTOR_HELPER", "")
               or CONNECTOR_HELPER_DEFAULT)


def connector_mode(environ: dict | None = None) -> bool:
    """True only on the explicit HELIUS_VIA_CONNECTOR opt-in AND
    a helper file present at the resolved path."""
    env = os.environ if environ is None else environ
    flag = str(env.get("HELIUS_VIA_CONNECTOR", "") or "").strip().lower()
    if flag not in _CONNECTOR_TRUE:
        return False
    return os.path.isfile(connector_helper_path(environ))


def helius_api_key(environ: dict | None = None) -> str:
    """The Helius key from the environment, or "" when unset.

    Loads a local .env first (same loader as the CoinGecko client;
    real environment variables always win). Returned for URL
    construction only; never log it.
    """
    env = os.environ if environ is None else environ
    if environ is None:
        try:
            from .coingecko_client import _load_dotenv
            _load_dotenv()
        except Exception:
            pass  # .env is optional; absence is not an error
    return str(env.get("HELIUS_API_KEY", "") or "").strip()


def helius_rpc_url(key: str) -> str:
    """Helius endpoint URL carrying the key as the api-key param."""
    return HELIUS_RPC_BASE + "?api-key=" + urllib.parse.quote(key, safe="")


@dataclass(frozen=True)
class RpcEndpoint:
    url: str
    label: str
    is_helius: bool = False
    via_connector: bool = False

    @property
    def sig_cap(self) -> int:
        return HELIUS_SIG_CAP if self.is_helius else PUBLIC_SIG_CAP


def _endpoint_for(url: str) -> RpcEndpoint:
    if url.startswith(HELIUS_RPC_BASE):
        return RpcEndpoint(url, LABEL_HELIUS, True)
    if url == PUBLIC_RPC_URL:
        return RpcEndpoint(url, LABEL_PUBLIC, False)
    return RpcEndpoint(url, LABEL_CUSTOM, False)


def rpc_endpoints(rpc_url: str | None = None,
                  environ: dict | None = None) -> list[RpcEndpoint]:
    """The ordered endpoint chain (primary first)."""
    if rpc_url:
        return [_endpoint_for(rpc_url)]
    if connector_mode(environ):
        return [RpcEndpoint(CONNECTOR_URL, LABEL_HELIUS, True,
                            via_connector=True),
                RpcEndpoint(PUBLIC_RPC_URL, LABEL_PUBLIC, False)]
    key = helius_api_key(environ)
    if key:
        return [RpcEndpoint(helius_rpc_url(key), LABEL_HELIUS, True),
                RpcEndpoint(PUBLIC_RPC_URL, LABEL_PUBLIC, False)]
    return [RpcEndpoint(PUBLIC_RPC_URL, LABEL_PUBLIC, False)]


def resolve_rpc_url(rpc_url: str | None = None,
                    environ: dict | None = None) -> tuple[str, bool]:
    """Primary endpoint as (url, is_helius). Compat helper."""
    primary = rpc_endpoints(rpc_url, environ)[0]
    return primary.url, primary.is_helius


def sig_cap(is_helius: bool) -> int:
    return HELIUS_SIG_CAP if is_helius else PUBLIC_SIG_CAP


class HybridRpc:
    """JSON-RPC caller with per-call failover across endpoints.

    call() returns the RPC `result` (dict/list/scalar) or None on
    failure; it never raises for transport problems. last_source
    names the endpoint that served the most recent successful
    call; last_error carries a scrubbed failure description.
    """

    def __init__(self, rpc_url: str | None = None,
                 environ: dict | None = None,
                 timeout: int = 25, retries: int = 3,
                 min_interval: float = 1.0,
                 user_agent: str = "tailscout/0.1",
                 sleep_fn=time.sleep,
                 connector_runner=None):
        self.endpoints = rpc_endpoints(rpc_url, environ)
        self._helper = connector_helper_path(environ)
        self._connector_runner = connector_runner or self._run_helper
        self.timeout = timeout
        self.retries = max(1, retries)
        self.min_interval = min_interval
        self.user_agent = user_agent
        self._sleep = sleep_fn
        self._last_call = 0.0
        self.last_source: str | None = None
        self.last_error: str | None = None
        key = helius_api_key(environ) if rpc_url is None else ""
        self._secret = key or None

    @property
    def primary(self) -> RpcEndpoint:
        return self.endpoints[0]

    @property
    def url(self) -> str:
        """Primary endpoint URL (may carry the key; never log it)."""
        return self.primary.url

    @property
    def using_helius(self) -> bool:
        return self.primary.is_helius

    def _scrub(self, text: str) -> str:
        if self._secret and self._secret in text:
            text = text.replace(self._secret, "***")
        # Connector mode never holds a key, but scrub any vault
        # surrogate token defensively if one ever surfaces.
        return _SURROGATE_RE.sub("***", text)

    def _run_helper(self, payload: bytes, timeout: float) -> str:
        """Default connector runner: helper subprocess, JSON stdio."""
        proc = subprocess.run(
            [sys.executable, self._helper, "rpc-stdio"],
            input=payload, capture_output=True, timeout=timeout)
        if proc.returncode != 0:
            detail = proc.stdout.decode("utf-8", "replace")[:300]
            raise OSError(f"connector helper exit {proc.returncode}: "
                          f"{detail}")
        return proc.stdout.decode("utf-8", "replace")

    def _call_connector(self, ep: RpcEndpoint, method: str,
                        params: list) -> dict:
        """One connector attempt; returns the JSON-RPC body dict.

        Raises OSError/ValueError on transport or helper failure
        so call() can fail over to the next endpoint.
        """
        payload = json.dumps({"method": method,
                              "params": params}).encode("utf-8")
        out = self._connector_runner(payload, self.timeout + 15)
        parsed = json.loads(out)
        if not isinstance(parsed, dict) or "body" not in parsed:
            raise ValueError("connector helper returned no body")
        status = parsed.get("status")
        if status != 200:
            raise OSError(f"connector HTTP {status} ({method})")
        return parsed["body"]

    # Helius free tier allows about 10 requests per second, so
    # its spacing can be 0.25s. The public RPC stays at the
    # caller interval (1s in production). Limiters are shared
    # per endpoint across every HybridRpc instance, so parallel
    # branches cannot burst either endpoint.
    HELIUS_MIN_INTERVAL = 0.25

    def _throttle(self, ep: RpcEndpoint | None = None) -> None:
        if ep is not None and ep.is_helius:
            interval = (min(self.min_interval,
                            self.HELIUS_MIN_INTERVAL)
                        if self.min_interval > 0 else 0.0)
            name = "solana-rpc-helius"
        elif ep is not None and ep.label == LABEL_PUBLIC:
            interval = self.min_interval
            name = "solana-rpc-public"
        elif ep is not None:
            interval = self.min_interval
            name = "solana-rpc-custom"
        else:
            interval = self.min_interval
            name = "solana-rpc-public"
        if self._sleep is time.sleep:
            shared_limiter(name, interval).wait()
        else:
            # Injected sleep (tests): keep the old single-client
            # spacing so timing assertions stay deterministic.
            delta = time.monotonic() - self._last_call
            if delta < interval:
                self._sleep(interval - delta)
            self._last_call = time.monotonic()

    def call(self, method: str, params: list):
        payload = json.dumps({"jsonrpc": "2.0", "id": 1,
                              "method": method,
                              "params": params}).encode("utf-8")
        total_attempts = self.retries * len(self.endpoints)
        for attempt in range(total_attempts):
            ep = self.endpoints[attempt % len(self.endpoints)]
            self._throttle(ep)
            if ep.via_connector:
                try:
                    body = self._call_connector(ep, method, params)
                except (OSError, ValueError,
                        subprocess.SubprocessError) as e:
                    self.last_error = self._scrub(
                        f"{ep.label} connector {type(e).__name__}: {e}")
                    if attempt < total_attempts - 1:
                        self._sleep(2 * (attempt + 1))
                        continue
                    return None
                if "error" in body:
                    err = body["error"] or {}
                    self.last_error = self._scrub(
                        f"{ep.label} RPC error {err.get('code')}: "
                        f"{err.get('message')}")
                    if err.get("code") == 429 \
                            and attempt < total_attempts - 1:
                        self._sleep(10 * (attempt + 1))
                        continue
                    return None
                self.last_source = ep.label
                self.last_error = None
                return body.get("result")
            try:
                req = urllib.request.Request(
                    ep.url, data=payload, method="POST",
                    headers={"Content-Type": "application/json",
                             "User-Agent": self.user_agent,
                             # Some egress proxies truncate keep-alive
                             # responses (IncompleteRead, 2026-12-05).
                             "Connection": "close"})
                with urllib.request.urlopen(
                        req, timeout=self.timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.last_error = self._scrub(
                    f"{ep.label} HTTP {e.code} ({method})")
                if attempt < total_attempts - 1:
                    self._sleep(10 * (attempt + 1) if e.code == 429
                                else 2 * (attempt + 1))
                    continue
                return None
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError, http.client.HTTPException) as e:
                # http.client.HTTPException covers IncompleteRead on
                # large responses (observed live 2026-12-05).
                self.last_error = self._scrub(
                    f"{ep.label} {type(e).__name__}: {e}")
                if attempt < total_attempts - 1:
                    self._sleep(2 * (attempt + 1))
                    continue
                return None
            if "error" in body:
                err = body["error"] or {}
                self.last_error = self._scrub(
                    f"{ep.label} RPC error {err.get('code')}: "
                    f"{err.get('message')}")
                if err.get("code") == 429 \
                        and attempt < total_attempts - 1:
                    self._sleep(10 * (attempt + 1))
                    continue
                return None
            self.last_source = ep.label
            self.last_error = None
            return body.get("result")
        return None
