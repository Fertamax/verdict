"""CoinGecko Onchain + GeckoTerminal public API client (stdlib only).

Spike-verified 2026-12-04:
- CoinGecko keyless: /onchain/networks/solana/new_pools and
  /trending_pools return 200; /tokens/{address}, /tokens/{address}/info
  and /tokens/{address}/top_holders return 401 without a key;
  /onchain/pools/megafilter on pro-api returns 401 (10002, Analyst+).
- GeckoTerminal public API (no auth): pools, token, and token/info
  return 200. Token info carries mint_authority, freeze_authority,
  holders distribution, developer_holding_percentage, gt_score.

Auth: Demo key -> https://api.coingecko.com/api/v3 + x-cg-demo-api-key.
Pro/Analyst key -> https://pro-api.coingecko.com/api/v3 + x-cg-pro-api-key.
Key is read from COINGECKO_API_KEY; plan from COINGECKO_PLAN (demo|pro).
A local .env file (see .env.example) is loaded if present; real
environment variables always win. The key is never hardcoded or logged.
"""

from __future__ import annotations
from .rate_limit import shared_limiter

import json
import http.client
import os
import threading
import time
import urllib.error
import urllib.request

GT_BASE = "https://api.geckoterminal.com/api/v2"
CG_DEMO_BASE = "https://api.coingecko.com/api/v3"
CG_PRO_BASE = "https://pro-api.coingecko.com/api/v3"

USER_AGENT = "tailscout/0.1 (+https://github.com/Fertamax)"


def _load_dotenv() -> None:
    """Load KEY=VALUE lines from a local .env without overriding real env.

    Looks in the current directory, then the project root (the parent of
    this package). Values are never printed or logged.
    """
    candidates = [
        os.path.join(os.getcwd(), ".env"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"),
    ]
    for path in candidates:
        try:
            with open(path, encoding="utf-8") as fh:
                lines = fh.readlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        return


_load_dotenv()


class ApiError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:200]}")
        self.status = status
        self.body = body


def _get_json(url: str, headers: dict | None = None, timeout: int = 20,
              retries: int = 3) -> dict:
    hdrs = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if headers:
        hdrs.update(headers)
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace") if e.fp else ""
            if e.code == 429 and attempt < retries - 1:
                wait = int(e.headers.get("Retry-After", "10") or 10)
                time.sleep(min(wait, 60))
                last_err = ApiError(e.code, body)
                continue
            raise ApiError(e.code, body) from None
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            # Transport failure after retries (e.g. IncompleteRead
            # on truncated responses): surface as ApiError so
            # callers degrade to partial data instead of crashing.
            raise ApiError(0, f"{type(e).__name__}: {e}") from None
    raise last_err or RuntimeError("request failed")


def parse_categories(payload) -> list[str] | None:
    """Normalize a CoinGecko coin payload's categories (pure).

    Returns the list of category names, or None when the payload
    carries no usable categories list. An empty list stays an
    empty list (listed coin, no categories published).
    """
    if not isinstance(payload, dict):
        return None
    cats = payload.get("categories")
    if not isinstance(cats, list):
        return None
    return [str(c) for c in cats if isinstance(c, str) and c]


class TailScoutClient:
    """Pools + token info. Uses CoinGecko when a key is set, else GT public."""

    def __init__(self, api_key: str | None = None, plan: str | None = None,
                 min_interval: float = 2.1):
        self.api_key = api_key if api_key is not None else os.environ.get("COINGECKO_API_KEY", "")
        self.plan = (plan or os.environ.get("COINGECKO_PLAN", "demo")).lower()
        self.min_interval = min_interval
        self._last_call = 0.0
        self._categories_cache: dict[str, list[str] | None] = {}
        self._cache_lock = threading.Lock()
        self.categories_error: str | None = None

    @property
    def use_coingecko(self) -> bool:
        return bool(self.api_key)

    def _throttle(self) -> None:
        # Shared per-upstream limiter: parallel branches and
        # sibling client instances cannot burst this provider.
        shared_limiter("geckoterminal-coingecko", self.min_interval).wait()

    def _cg(self, path: str) -> dict:
        if self.plan == "pro":
            base, header = CG_PRO_BASE, "x-cg-pro-api-key"
        else:
            base, header = CG_DEMO_BASE, "x-cg-demo-api-key"
        self._throttle()
        return _get_json(f"{base}{path}", {header: self.api_key})

    def _gt(self, path: str) -> dict:
        self._throttle()
        return _get_json(f"{GT_BASE}{path}")

    # --- pools ---------------------------------------------------------
    def new_pools(self, network: str = "solana", page: int = 1) -> list[dict]:
        if self.use_coingecko:
            data = self._cg(f"/onchain/networks/{network}/new_pools?page={page}")
        else:
            data = self._gt(f"/networks/{network}/new_pools?page={page}")
        return data.get("data", [])

    def trending_pools(self, network: str = "solana", page: int = 1) -> list[dict]:
        if self.use_coingecko:
            data = self._cg(f"/onchain/networks/{network}/trending_pools?page={page}")
        else:
            data = self._gt(f"/networks/{network}/trending_pools?page={page}")
        return data.get("data", [])

    # --- token ---------------------------------------------------------
    def token(self, address: str, network: str = "solana") -> dict:
        if self.use_coingecko:
            data = self._cg(f"/onchain/networks/{network}/tokens/{address}")
        else:
            data = self._gt(f"/networks/{network}/tokens/{address}")
        return data.get("data", {}).get("attributes", {})

    def token_info(self, address: str, network: str = "solana") -> dict:
        """Authorities, holder distribution, dev holding, GT score.

        CoinGecko path needs a key (401 keyless, spike-verified); the
        GeckoTerminal public /info endpoint returns the same fields.
        """
        if self.use_coingecko:
            data = self._cg(f"/onchain/networks/{network}/tokens/{address}/info")
        else:
            data = self._gt(f"/networks/{network}/tokens/{address}/info")
        return data.get("data", {}).get("attributes", {})

    def top_holders(self, address: str, network: str = "solana",
                    holders: int = 10) -> list[dict]:
        """CoinGecko Pro only (docs: pro-api + x-cg-pro-api-key, Beta).

        Raises ApiError(401) without a Pro key — callers must handle it
        and fall back to the holder distribution in token_info.
        """
        data = self._cg(
            f"/onchain/networks/{network}/tokens/{address}/top_holders?holders={holders}"
        )
        return data.get("data", {}).get("attributes", {}).get("holders", [])

    def megafilter(self, page: int = 1, networks: str = "solana",
                   extra: str = "") -> list[dict]:
        """Analyst tier and above (pro-api). Raises ApiError without key."""
        path = f"/onchain/pools/megafilter?page={page}&networks={networks}"
        if extra:
            path += f"&{extra}"
        data = self._cg(path)
        return data.get("data", [])

    def coin_categories(self, address: str,
                        platform: str = "solana") -> list[str] | None:
        """CoinGecko listing categories for one contract (token-type only).

        GET /coins/{platform}/contract/{address}. Works keyless on
        the public API (verified live 2026-12-05: listed coins
        return 200 with categories; unlisted contracts return
        404). With a key configured the keyed base is used.
        Returns the category list, or None when the coin is not
        listed or the call fails; the failure is recorded in
        `categories_error`, never raised, so the token-type panel
        can say the signal is absent instead of guessing.
        Cached per mint for the life of the client.
        """
        with self._cache_lock:
            if address in self._categories_cache:
                return self._categories_cache[address]
        path = f"/coins/{platform}/contract/{address}"
        result: list[str] | None = None
        try:
            if self.use_coingecko:
                data = self._cg(path)
            else:
                self._throttle()
                data = _get_json(f"{CG_DEMO_BASE}{path}", retries=2)
            result = parse_categories(data)
            if result is None:
                self.categories_error = (
                    "CoinGecko payload carried no categories list")
        except ApiError as e:
            self.categories_error = (
                f"CoinGecko categories unavailable (HTTP {e.status})")
        except (urllib.error.URLError, TimeoutError, OSError,
                ValueError, http.client.HTTPException) as e:
            self.categories_error = (
                f"CoinGecko categories unavailable ({type(e).__name__})")
        with self._cache_lock:
            self._categories_cache[address] = result

        return result
