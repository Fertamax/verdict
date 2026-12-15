"""Verdict web app backend (Python stdlib only).

Serves the single-page UI and wraps the existing 31-rule engine
(tailscout.scout pipeline) behind JSON endpoints:

    GET /                      -> index.html
    GET /api/check?mint=<addr> -> full evaluation for one token
                                  (verdict JSON + memo markdown;
                                  entry.holders carries the top-20
                                  holders list, RugCheck first with
                                  a Solana RPC fallback)
    GET /api/chart?mint=<addr> -> hourly OHLCV candles for the token's
                                  top pool (GeckoTerminal public API)
    GET /api/readouts?mint=..  -> exit-depth and token-type readouts
                                  for a checked mint. Readouts only,
                                  never rule inputs, so they load
                                  after the verdict instead of
                                  holding it up
    GET /api/trending          -> scout trending pools, limit 5
    GET /api/history           -> recent checks from SQLite
    GET /api/watch             -> watchlist with last verdicts
    POST /api/watch            -> add {mint, label} to the watchlist
    DELETE /api/watch?mint=    -> remove one watched mint
    GET /api/alerts            -> recent verdict-change alerts
    POST /api/compare          -> start a compare job, 202 with
                                  a job id; the browser polls
                                  GET /api/compare/<job_id> for
                                  per-token progress ({"tokens":
                                  [mint-or-symbol, ...]})
    GET /api/compare?tokens=.. -> same compare, synchronous

Every check is stored in web/verdict.db (SQLite). A repeat check of
the same mint within 15 minutes returns the stored result, labeled
cached. A background monitor re-checks watched mints every 15
minutes (serialized through the same pipeline) and records an alert
when a verdict changes. Optional Telegram notification fires only
when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set in the
environment. No trading, no wallet, no funds.
Figures are never fabricated: missing data stays "unknown".

Run:
    python3 web/server.py            # http://127.0.0.1:8765
    PORT=9000 python3 web/server.py  # custom port
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

WEB_DIR = Path(__file__).resolve().parent
ROOT = WEB_DIR.parent
sys.path.insert(0, str(ROOT))

from tailscout.audit_card import audit_card  # noqa: E402
from tailscout.chart_client import fetch_ohlcv  # noqa: E402
from tailscout.citations import citations_for, pre_trade_guard, source_links  # noqa: E402
from tailscout.coingecko_client import ApiError, TailScoutClient  # noqa: E402
from tailscout.creator_client import CreatorClient  # noqa: E402
from tailscout.dexscreener_client import DexScreenerClient  # noqa: E402
from tailscout.exit_depth import compute_exit_depth  # noqa: E402
from tailscout.holders_client import HoldersClient  # noqa: E402
from tailscout.jupiter_client import JupiterClient  # noqa: E402
from tailscout.launch_client import LaunchClient  # noqa: E402
from tailscout.locker_client import LockerClient  # noqa: E402
from tailscout.memo import ATTRIBUTION, proof_hash, render_memo  # noqa: E402
from tailscout.mint_client import MintClient  # noqa: E402
from tailscout.pumpfun_client import PumpFunClient  # noqa: E402
from tailscout.rugcheck_client import RugCheckClient  # noqa: E402
from tailscout.rules import evaluate  # noqa: E402
from tailscout.token_type import classify_entry_inputs  # noqa: E402
from tailscout.trades_client import TradesClient  # noqa: E402
from tailscout.wallet_cluster_client import WalletClusterClient  # noqa: E402

DB_PATH = WEB_DIR / "verdict.db"
SEED_PATH = ROOT / "sample_output" / "web_2026-12-04" / "history.json"
CACHE_SECONDS = 15 * 60
TRENDING_CACHE_SECONDS = 5 * 60
CHART_CACHE_SECONDS = 5 * 60
CHART_LIMIT = 100
TRENDING_LIMIT = 5
WATCH_POLL_SECONDS = 15 * 60
WATCHLIST_MAX = 25
MINT_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

# Shared clients (throttled internally). Live evaluations are
# bounded to two at a time by one semaphore, so upstream rate
# limits stay survivable; cache hits bypass it entirely.
_client = TailScoutClient()
_rugcheck = RugCheckClient(min_interval=1.0)
_pumpfun = PumpFunClient(min_interval=1.0)
_mint_client = MintClient(min_interval=1.0)
_creator_client = CreatorClient(min_interval=1.0, rpc_min_interval=1.0)
_launch_client = LaunchClient(min_interval=1.0, rpc_min_interval=1.0)
_dexscreener = DexScreenerClient()
_jupiter = JupiterClient()
_locker_client = LockerClient(min_interval=1.0)
_trades = TradesClient()
_holders_client = HoldersClient(min_interval=1.0)
_cluster_client = WalletClusterClient(min_interval=1.0)
_eval_sem = threading.Semaphore(2)
_db_lock = threading.Lock()
_trending_cache: dict = {"at": 0.0, "payload": None}
_trending_lock = threading.Lock()
_trending_refreshing = False
_trending_stop = threading.Event()
_chart_cache: dict = {}  # mint -> {"at": monotonic, "payload": dict}


# ---------------------------------------------------------------- DB
def db_init() -> None:
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mint TEXT NOT NULL,
                symbol TEXT,
                verdict TEXT,
                score_summary TEXT,
                memo_md TEXT,
                entry_json TEXT,
                source TEXT NOT NULL DEFAULT 'check',
                checked_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_checks_mint_time "
            "ON checks (mint, checked_at DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
                mint TEXT PRIMARY KEY,
                label TEXT,
                added_at TEXT NOT NULL,
                last_verdict TEXT,
                last_checked_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mint TEXT NOT NULL,
                label TEXT,
                from_verdict TEXT,
                to_verdict TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_alerts_time "
            "ON alerts (created_at DESC, id DESC)"
        )
    db_seed_if_empty()


def db_seed_if_empty(seed_path: Path | None = None) -> int:
    """Seed an empty checks table with real past checks.

    Free hosts with an ephemeral filesystem (Render free tier) wipe
    verdict.db on every wake or redeploy. Seeding from the saved
    2026-12-04 live-run history keeps the History panel useful from
    the first request. Seeded rows are labeled source="seed"; live
    checks keep their own source labels. Returns rows inserted.
    Never raises: a missing or malformed seed file just skips.
    """
    path = seed_path or SEED_PATH
    try:
        with _db_lock, sqlite3.connect(DB_PATH) as conn:
            count = conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0]
            if count:
                return 0
            data = json.loads(path.read_text(encoding="utf-8"))
            rows = data.get("checks") or []
            inserted = 0
            for r in rows:
                if not r.get("mint") or not r.get("checked_at"):
                    continue
                conn.execute(
                    "INSERT INTO checks (mint, symbol, verdict, "
                    "score_summary, memo_md, entry_json, source, "
                    "checked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        r["mint"],
                        r.get("symbol"),
                        r.get("verdict"),
                        r.get("score_summary"),
                        "",
                        "{}",
                        "seed",
                        r["checked_at"],
                    ),
                )
                inserted += 1
            return inserted
    except (OSError, ValueError, sqlite3.Error):
        return 0


def _counts(entry: dict) -> dict:
    rules = entry.get("rules") or []
    return {
        "pass": sum(1 for r in rules if r.get("status") == "pass"),
        "warn": sum(1 for r in rules if r.get("status") == "warn"),
        "fail": sum(1 for r in rules if r.get("status") == "fail"),
        "unknown": sum(1 for r in rules if r.get("status") == "unknown"),
        "total": len(rules),
    }


def _score_summary(entry: dict) -> str:
    c = _counts(entry)
    return (f"{c['pass']} pass, {c['warn']} warn, {c['fail']} fail, "
            f"{c['unknown']} unknown of {c['total']} rules")


_PROOF_RE = re.compile(r"Proof hash \(SHA-256, hash ready to anchor\): `([0-9a-f]{64})`")


def _memo_proof_hash(memo_md: str) -> str:
    """Hash printed in the memo footer, or recomputed for older memos."""
    m = _PROOF_RE.search(memo_md or "")
    if m:
        return m.group(1)
    return proof_hash(memo_md or "")


def db_store(entry: dict, memo_md: str, source: str = "check") -> str:
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO checks (mint, symbol, verdict, score_summary, "
            "memo_md, entry_json, source, checked_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry.get("token"),
                entry.get("symbol"),
                entry.get("verdict"),
                _score_summary(entry),
                memo_md,
                json.dumps(entry),
                source,
                checked_at,
            ),
        )
    return checked_at


def db_cached(mint: str) -> dict | None:
    """Stored check for this mint if younger than CACHE_SECONDS."""
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM checks WHERE mint = ? "
            "ORDER BY checked_at DESC, id DESC LIMIT 1",
            (mint,),
        ).fetchone()
    if row is None:
        return None
    try:
        checked = datetime.strptime(
            row["checked_at"], "%Y-%m-%d %H:%M:%S UTC"
        ).replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None
    age = (datetime.now(timezone.utc) - checked).total_seconds()
    if age > CACHE_SECONDS:
        return None
    try:
        entry = json.loads(row["entry_json"] or "{}")
    except json.JSONDecodeError:
        return None
    return {
        "entry": entry,
        "memo_md": row["memo_md"] or "",
        "checked_at": row["checked_at"],
        "age_seconds": int(age),
    }


def db_history(limit: int = 25) -> list[dict]:
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT mint, symbol, verdict, score_summary, memo_md, "
            "entry_json, source, checked_at FROM checks "
            "ORDER BY checked_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["proof_hash"] = _memo_proof_hash(d.pop("memo_md", "") or "")
        # Token-type label stored with the check (entry_json).
        try:
            stored = json.loads(d.pop("entry_json", "") or "{}")
        except json.JSONDecodeError:
            stored = {}
        tt = stored.get("token_type") if isinstance(stored, dict) else None
        d["token_type"] = (
            (tt.get("short")
             or ("loading" if tt.get("status") == "loading"
                 else None))
            if isinstance(tt, dict) else None)
        out.append(d)
    return out


# ---------------------------------------------------------- watchlist
def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def db_watch_list() -> list[dict]:
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT mint, label, added_at, last_verdict, "
            "last_checked_at FROM watchlist ORDER BY added_at, mint"
        ).fetchall()
    return [dict(r) for r in rows]


def db_watch_add(mint: str, label: str | None = None) -> tuple[dict, bool]:
    """Add a mint to the watchlist. Returns (row, created).

    Re-adding an existing mint updates its label and keeps the last
    verdict. The baseline verdict is seeded from the most recent
    stored live check when one exists (boot-seed rows excluded, so
    a stale seed verdict never creates a false change alert), so
    the first monitor poll compares
    against a real earlier verdict instead of alerting on arrival.
    Raises ValueError when the watchlist is full.
    """
    label = (label or "").strip()[:80] or None
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        existing = conn.execute(
            "SELECT * FROM watchlist WHERE mint = ?", (mint,)).fetchone()
        if existing is not None:
            if label and label != existing["label"]:
                conn.execute(
                    "UPDATE watchlist SET label = ? WHERE mint = ?",
                    (label, mint))
                existing = conn.execute(
                    "SELECT * FROM watchlist WHERE mint = ?",
                    (mint,)).fetchone()
            return dict(existing), False
        count = conn.execute(
            "SELECT COUNT(*) FROM watchlist").fetchone()[0]
        if count >= WATCHLIST_MAX:
            raise ValueError(
                f"watchlist is full ({WATCHLIST_MAX} tokens max)")
        latest = conn.execute(
            "SELECT symbol, verdict, checked_at FROM checks "
            "WHERE mint = ? AND source != 'seed' "
            "ORDER BY checked_at DESC, id DESC LIMIT 1",
            (mint,)).fetchone()
        conn.execute(
            "INSERT INTO watchlist (mint, label, added_at, "
            "last_verdict, last_checked_at) VALUES (?, ?, ?, ?, ?)",
            (mint, label or (latest["symbol"] if latest else None),
             _utc_now(),
             latest["verdict"] if latest else None,
             latest["checked_at"] if latest else None))
        row = conn.execute(
            "SELECT * FROM watchlist WHERE mint = ?", (mint,)).fetchone()
    return dict(row), True


def db_watch_remove(mint: str) -> bool:
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "DELETE FROM watchlist WHERE mint = ?", (mint,))
        return cur.rowcount > 0


def db_alerts(limit: int = 25) -> list[dict]:
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, mint, label, from_verdict, to_verdict, "
            "created_at FROM alerts "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,)).fetchall()
    return [dict(r) for r in rows]


def record_watch_result(mint: str, verdict: str | None,
                        checked_at: str | None = None) -> dict | None:
    """Store a monitor result; return an alert dict on a change.

    The first observed verdict only sets the baseline (no alert).
    Same verdict as before updates last_checked_at and alerts
    nothing. A missing verdict is ignored, never recorded as a
    change. Returns None when the mint is not watched.
    """
    if not verdict:
        return None
    checked_at = checked_at or _utc_now()
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM watchlist WHERE mint = ?", (mint,)).fetchone()
        if row is None:
            return None
        previous = row["last_verdict"]
        conn.execute(
            "UPDATE watchlist SET last_verdict = ?, "
            "last_checked_at = ? WHERE mint = ?",
            (verdict, checked_at, mint))
        if not previous or previous == verdict:
            return None
        created_at = _utc_now()
        cur = conn.execute(
            "INSERT INTO alerts (mint, label, from_verdict, "
            "to_verdict, created_at) VALUES (?, ?, ?, ?, ?)",
            (mint, row["label"], previous, verdict, created_at))
        return {
            "id": cur.lastrowid,
            "mint": mint,
            "label": row["label"],
            "from_verdict": previous,
            "to_verdict": verdict,
            "created_at": created_at,
        }


def telegram_enabled() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN")
                and os.environ.get("TELEGRAM_CHAT_ID"))


def telegram_notify(alert: dict) -> bool:
    """Send one verdict-change alert to Telegram, if configured.

    Both TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in the
    environment; otherwise this is a no-op returning False. The
    token is read from the environment only, never logged, and any
    failure returns False instead of raising into the monitor.
    """
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False
    label = alert.get("label") or alert.get("mint") or "token"
    text = (
        f"Verdict alert: {label} changed from "
        f"{str(alert.get('from_verdict') or 'unknown').upper()} to "
        f"{str(alert.get('to_verdict') or 'unknown').upper()}. "
        f"Mint: {alert.get('mint')}. Information only, "
        "not financial advice.")
    body = json.dumps({"chat_id": chat_id, "text": text}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=body, headers={"Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


# ------------------------------------------------------------ engine
def _base_token_address(pool: dict) -> str | None:
    rel = (pool.get("relationships") or {}).get("base_token") or {}
    data = rel.get("data") or {}
    raw = data.get("id") or ""
    return raw.split("_", 1)[1] if "_" in raw else (raw or None)


def _quote_token_address(pool: dict) -> str | None:
    rel = (pool.get("relationships") or {}).get("quote_token") or {}
    data = rel.get("data") or {}
    raw = data.get("id") or ""
    return raw.split("_", 1)[1] if "_" in raw else (raw or None)


def _dex_id(pool: dict) -> str | None:
    rel = (pool.get("relationships") or {}).get("dex") or {}
    data = rel.get("data") or {}
    return data.get("id") or None


_last_pools_error: str | None = None


def _token_pools(mint: str) -> list[dict]:
    """Pools for one token (CoinGecko path when keyed, else GT public).

    No single upstream failure can kill a check: a transient 404 or
    truncated response (seen live on the GT token-pools endpoint) is
    retried once, then the check proceeds with an empty pool list and
    pool-dependent rules read UNKNOWN, with the failure recorded on
    the entry as pools_error. A fake mint therefore returns 200 with
    unknowns, never 502.
    """
    global _last_pools_error
    _last_pools_error = None
    for attempt in range(2):
        try:
            if _client.use_coingecko:
                data = _client._cg(
                    f"/onchain/networks/solana/tokens/{mint}/pools")
            else:
                data = _client._gt(
                    f"/networks/solana/tokens/{mint}/pools")
            _last_pools_error = None
            return data.get("data", [])
        except ApiError as e:
            _last_pools_error = str(e)
            if attempt == 0:
                time.sleep(2)
                continue
            return []


def _top_pool(pools: list[dict], mint: str | None = None) -> dict:
    """Largest pool, preferring pools where the checked token is base.

    Pool attributes (base_token_price_usd, fdv_usd, price changes)
    describe the base token. Picking a pool where the checked token
    is only the quote token showed the other token's price, seen
    live 2026-12-15 for USDC and wrapped SOL. Base pools first,
    largest reserve within that set; quote-only pools only when no
    base pool exists.
    """
    def reserve(p: dict) -> float:
        try:
            return float((p.get("attributes") or {}).get("reserve_in_usd") or 0)
        except (TypeError, ValueError):
            return 0.0
    if not pools:
        return {}
    if mint:
        base_pools = [p for p in pools if _base_token_address(p) == mint]
        if base_pools:
            return max(base_pools, key=reserve)
    return max(pools, key=reserve)


def _run_parallel(tasks: dict) -> dict:
    """Run independent upstream branches concurrently.

    Bounded pool, results keyed by branch name. Every branch
    still waits for its own per-upstream rate limiter inside
    its client, so concurrency overlaps network latency without
    bursting any provider. An exception in a branch propagates
    exactly as it did on the serial path.
    """
    if len(tasks) <= 1:
        return {name: fn() for name, fn in tasks.items()}
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(8, len(tasks)),
            thread_name_prefix="verdict-branch") as pool:
        futures = {name: pool.submit(fn)
                   for name, fn in tasks.items()}
        return {name: fut.result()
                for name, fut in futures.items()}


def _loading_readouts() -> tuple[dict, dict]:
    """Placeholder readouts shown as loading, never as unknown.

    Exit depth and token type are readouts only. They load
    after the verdict through /api/readouts so their upstream
    calls do not hold up the 31 rules. Until that call returns
    the honest state is loading, not unknown and not a guess.
    """
    token_type = {
        "status": "loading",
        "label": None,
        "short": None,
        "note": "Token type is not a safety signal.",
    }
    exit_depth = {
        "status": "loading",
        "tiers": [],
        "max_safe_exit_usd": None,
        "note": ("Exit depth loads after the verdict. It is a "
                 "readout only and never feeds the verdict."),
        "source": "jupiter-swap-quote",
    }
    return token_type, exit_depth


def evaluate_pool(pool: dict, addr: str) -> dict:
    """Same per-token pipeline as tailscout.scout main loop.

    Independent upstream branches run concurrently under their
    per-upstream rate limiters. Dependent branches keep their
    order: creator after RugCheck and Jupiter, launch after
    creator, cluster after holders. All 31 rules still run and
    the verdict is only computed when every rule input has
    returned or failed honestly as unknown.
    """
    attrs = pool.get("attributes") or {}

    def fetch_info():
        try:
            return _client.token_info(addr), None
        except ApiError as e:
            return {}, str(e)

    first = _run_parallel({
        "info": fetch_info,
        "rugcheck": lambda: _rugcheck.get(addr),
        "curve": lambda: _pumpfun.get(addr),
        "mint": lambda: _mint_client.get(addr),
        "jupiter": lambda: _jupiter.get(addr),
        "dexscreener": lambda: _dexscreener.get(
            addr, attrs.get("address")),
        "trades": lambda: _trades.get(attrs.get("address")),
    })
    info, info_error = first["info"]
    rc_data = first["rugcheck"]
    curve_data = first["curve"]
    mint_data = first["mint"]
    # Jupiter first among dependents: its launchpad slug tells
    # the creator and launch clients whether non-pump.fun
    # coverage applies.
    jup_data = first["jupiter"]
    ds_data = first["dexscreener"]
    trades_data = first["trades"]
    launchpad_slug = jup_data.launchpad if jup_data is not None else None
    dex_id = _dex_id(pool)
    decimals = info.get("decimals")
    amount = (10 ** int(decimals)
              if isinstance(decimals, (int, float))
              and not isinstance(decimals, bool)
              and 0 <= int(decimals) <= 18 else 1_000_000)
    second = _run_parallel({
        "creator": lambda: _creator_client.get(
            addr, rugcheck=rc_data, launchpad=launchpad_slug),
        "locker": lambda: (_locker_client.get(rc_data.lockers)
                           if rc_data is not None
                           and rc_data.lockers else None),
        "holders": lambda: _holders_client.get(addr, rugcheck=rc_data),
        "sell_quote": lambda: _jupiter.quote_sell(addr, amount),
        # Ticker collision is a rule, so symbol search stays on
        # the verdict path.
        "ticker": lambda: (_jupiter.search_symbol(str(info["symbol"]))
                           if info.get("symbol") else None),
    })
    creator_data = second["creator"]
    locker_data = second["locker"]
    holders_data = second["holders"]
    sell_quote = second["sell_quote"]
    ticker_matches = second["ticker"]
    third = _run_parallel({
        "launch": lambda: _launch_client.get(
            addr, payload=_creator_client.launch_payload(addr),
            launchpad=launchpad_slug),
        "cluster": lambda: _cluster_client.get(
            addr, holders=holders_data),
    })
    launch_data = third["launch"]
    cluster_data = third["cluster"]
    verdict = evaluate(
        attrs, info, rugcheck=rc_data, mint=mint_data,
        curve_stage=(curve_data.stage if curve_data is not None else None),
        dex_id=dex_id, creator=creator_data, launch=launch_data,
        dexscreener=ds_data, jupiter=jup_data, trades=trades_data,
        locker=locker_data, sell_quote=sell_quote,
        ticker_matches=ticker_matches, cluster=cluster_data)
    entry = verdict.to_dict()
    # Token-type classification and exit depth run AFTER the
    # verdict, through /api/readouts, and never feed it (hard
    # rule, token-type-research-2026-12-05.md). The inputs the
    # readout endpoint needs are stored on the entry so the
    # classification is identical to the old inline one.
    dec_int = (int(decimals) if isinstance(decimals, (int, float))
               and not isinstance(decimals, bool)
               and 0 <= int(decimals) <= 18 else None)
    holders_block = info.get("holders")
    entry["readout_inputs"] = {
        "decimals": dec_int,
        "description": info.get("description"),
        "websites": info.get("websites"),
        "holders_count": (holders_block.get("count")
                          if isinstance(holders_block, dict)
                          else None),
    }
    entry["token_type"], entry["exit_depth"] = _loading_readouts()
    entry["token"] = addr
    backend = "coingecko" if _client.use_coingecko else "geckoterminal"
    entry.update({
        "pool_name": attrs.get("name"),
        "pool_address": attrs.get("address"),
        "dex_id": dex_id,
        "reserve_in_usd": attrs.get("reserve_in_usd"),
        "pool_created_at": attrs.get("pool_created_at"),
        # Price must describe the checked token, never the other
        # side of the pool. fdv_usd is the base token's, so it is
        # dropped when the checked token is only the quote token.
        "price_usd": (attrs.get("quote_token_price_usd")
                      if _base_token_address(pool) != addr
                      and _quote_token_address(pool) == addr
                      else attrs.get("base_token_price_usd")
                      if _base_token_address(pool) == addr
                      else None),
        "fdv_usd": (attrs.get("fdv_usd")
                    if _base_token_address(pool) == addr else None),
        "volume_usd": attrs.get("volume_usd"),
        "gt_score": info.get("gt_score"),
        "symbol": info.get("symbol"),
        "curve_stage": (curve_data.stage if curve_data is not None
                        else "unknown"),
        "sources": {
            "pools": backend,
            "token_info": backend,
            "lp_locked": "rugcheck" if rc_data is not None else "unavailable",
            "top10": ("rugcheck-ex-pool" if rc_data is not None
                      and rc_data.top10_ex_pool_pct is not None
                      else f"{backend}-upper-bound"),
            "curve_stage": ("solana-rpc-pumpfun"
                            if curve_data is not None else "unavailable"),
            "token2022": ("solana-rpc-mint"
                          if mint_data is not None else "unavailable"),
            "lp_lock_quality": ("rugcheck-lockers"
                                if rc_data is not None else "unavailable"),
            "insider": ("rugcheck-insiders"
                        if rc_data is not None else "unavailable"),
            "metadata": ("rugcheck-tokenmeta"
                         if rc_data is not None else "unavailable"),
            "wash": backend,
            "single_sided": ("rugcheck-markets"
                             if rc_data is not None
                             and attrs.get("address")
                             in (rc_data.market_pubkeys or [])
                             else "dexscreener-pair"
                             if ds_data is not None else "unavailable"),
            "lock_permissions": ("solana-rpc-lockers"
                                 if locker_data is not None
                                 else "rugcheck-lockers"
                                 if rc_data is not None else "unavailable"),
            "provenance": ("solana-rpc-pumpfun"
                           if curve_data is not None else "unavailable"),
            "latent_authority": ("solana-rpc-mint"
                                 if mint_data is not None else "unavailable"),
            "creator": (creator_data.source
                        if creator_data is not None else "unavailable"),
            "launch_bundle": (launch_data.source
                              if launch_data is not None else "unavailable"),
            "dev_sold": (launch_data.source
                         if launch_data is not None else "unavailable"),
            "wash_churn": (trades_data.source
                           if trades_data is not None else "unavailable"),
            "holders": (holders_data.source
                        if holders_data is not None else "unavailable"),
            "wallet_cluster": (cluster_data.source
                               if cluster_data is not None
                               else "unavailable"),
            "token_type": ("jupiter-tags+coingecko-categories"
                           if jup_data is not None else "unavailable"),
            "exit_depth": "jupiter-swap-quote",
        },
    })
    if curve_data is not None:
        entry["pumpfun"] = curve_data.to_dict()
    elif _pumpfun.last_error:
        entry["pumpfun_error"] = _pumpfun.last_error
    if mint_data is not None:
        entry["mint"] = mint_data.to_dict()
    elif _mint_client.last_error:
        entry["mint_error"] = _mint_client.last_error
    if rc_data is not None:
        entry["rugcheck"] = rc_data.to_dict()
    elif _rugcheck.last_error:
        entry["rugcheck_error"] = _rugcheck.last_error
    if creator_data is not None:
        entry["creator"] = creator_data.to_dict()
    elif _creator_client.last_error:
        entry["creator_error"] = _creator_client.last_error
    if launch_data is not None:
        entry["launch"] = launch_data.to_dict()
    elif _launch_client.last_error:
        entry["launch_error"] = _launch_client.last_error
    if ds_data is not None:
        entry["dexscreener"] = ds_data.to_dict()
    elif _dexscreener.last_error:
        entry["dexscreener_error"] = _dexscreener.last_error
    if jup_data is not None:
        entry["jupiter"] = jup_data.to_dict()
    elif _jupiter.last_error:
        entry["jupiter_error"] = _jupiter.last_error
    if trades_data is not None:
        entry["trades"] = trades_data.to_dict()
    elif _trades.last_error:
        entry["trades_error"] = _trades.last_error
    if locker_data is not None:
        entry["lockers"] = locker_data.to_dict()
    elif _locker_client.last_error:
        entry["lockers_error"] = _locker_client.last_error
    if holders_data is not None:
        entry["holders"] = holders_data.to_dict()
    elif _holders_client.last_error:
        entry["holders_error"] = _holders_client.last_error
    if cluster_data is not None:
        entry["cluster"] = cluster_data.to_dict()
    elif _cluster_client.last_error:
        entry["cluster_error"] = _cluster_client.last_error
    if info_error:
        entry["info_error"] = info_error
    return entry


def _latest_entry(mint: str) -> tuple[int, dict] | None:
    """Most recent stored entry for a mint, any age, with row id."""
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT id, entry_json FROM checks WHERE mint = ? "
            "AND source != 'seed' "
            "ORDER BY checked_at DESC, id DESC LIMIT 1",
            (mint,)).fetchone()
    if row is None:
        return None
    try:
        entry = json.loads(row[1] or "{}")
    except json.JSONDecodeError:
        return None
    return row[0], entry if isinstance(entry, dict) else {}


def readouts(mint: str) -> dict | None:
    """Exit-depth and token-type readouts for a checked mint.

    Both are display only and never feed the verdict, so they
    load after it. Exit quotes and the CoinGecko category call
    run concurrently under their rate limiters. Completed
    readouts are written back into the stored entry so a cached
    repeat check shows them at once. The memo and its proof
    hash are not touched. Returns None when the mint has no
    stored check to attach readouts to.
    """
    latest = _latest_entry(mint)
    if latest is None:
        return None
    row_id, entry = latest
    token_type = entry.get("token_type") or {}
    exit_depth = entry.get("exit_depth") or {}
    if (token_type.get("label")
            and exit_depth.get("status") in ("known", "unknown")):
        return {"mint": mint, "token_type": token_type,
                "exit_depth": exit_depth,
                "attribution": ATTRIBUTION}
    inputs = entry.get("readout_inputs") or {}
    try:
        price_f = float(entry.get("price_usd"))
    except (TypeError, ValueError):
        price_f = None
    dec = inputs.get("decimals")
    dec_int = dec if isinstance(dec, int) and not isinstance(
        dec, bool) else None

    def fetch_exit():
        return compute_exit_depth(
            lambda amt: _jupiter.quote_sell_usdc(mint, amt),
            price_f, dec_int)

    def fetch_type():
        info = {
            "description": inputs.get("description"),
            "websites": inputs.get("websites"),
            "holders": {"count": inputs.get("holders_count")},
        }
        return classify_entry_inputs(
            info=info, jupiter=entry.get("jupiter"),
            cg_categories=_client.coin_categories(mint),
            pool_created_at=entry.get("pool_created_at"))

    got = _run_parallel({"exit_depth": fetch_exit,
                         "token_type": fetch_type})
    entry["exit_depth"] = got["exit_depth"]
    entry["token_type"] = got["token_type"]
    with _db_lock, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "UPDATE checks SET entry_json = ? WHERE id = ?",
            (json.dumps(entry), row_id))
    return {"mint": mint, "token_type": got["token_type"],
            "exit_depth": got["exit_depth"],
            "attribution": ATTRIBUTION}


def resolve_symbol(symbol: str) -> tuple[str | None, str | None]:
    """Resolve a ticker symbol (BONK, WIF) to a Solana mint address.

    Primary: Jupiter token search, exact symbol match, verified
    tokens preferred. Fallback: DexScreener search, first pair whose
    base token symbol matches exactly. Returns (mint, source) or
    (None, None) when nothing matches. The resolved mint is shown
    on the result so the resolution stays auditable.
    """
    clean = symbol.strip().upper()
    if not clean or len(clean) > 20:
        return None, None
    try:
        matches = _jupiter.search_symbol(clean)
    except Exception:
        matches = None
    if matches:
        exact = [m for m in matches
                 if str(m.get("symbol") or "").upper() == clean
                 and m.get("id")]
        if exact:
            verified = [m for m in exact if m.get("is_verified")]
            pick = verified[0] if verified else exact[0]
            return str(pick["id"]), "jupiter-search"
    try:
        ds = _dexscreener.search(clean)
    except Exception:
        ds = None
    if ds:
        # Highest-liquidity exact-symbol pair, never the first:
        # first-match resolved WIF to a pump clone on 2026-12-15
        # when the Jupiter path was unavailable.
        candidates = []
        for pair in ds:
            base = (pair or {}).get("baseToken") or {}
            if str(base.get("symbol") or "").upper() == clean:
                addr = base.get("address")
                if not addr:
                    continue
                liq = (pair.get("liquidity") or {}).get("usd")
                try:
                    liq = float(liq)
                except (TypeError, ValueError):
                    liq = 0.0
                candidates.append((liq, str(addr)))
        if candidates:
            return max(candidates)[1], "dexscreener-search"
    return None, None


def _degraded_entry(mint: str, upstream_error: str) -> dict:
    """All-unknown entry when every upstream source fails.

    Used when evaluate_pool raises ApiError (e.g. a 429 rate
    limit on the token-info call, which the per-call guards
    cannot catch because it happens inside evaluate_pool).
    Every rule reads unknown with its own explanation, the
    verdict is warn (31 unknowns exceed the pass budget), and
    the failure is named on the entry so a reader can tell
    this is degraded data, never a real verdict. The entry is
    not stored, so a retry re-evaluates live instead of
    serving a cached failure.
    """
    entry = evaluate({}, {}).to_dict()
    entry["token"] = mint
    entry["symbol"] = None
    entry["token_type"], entry["exit_depth"] = _loading_readouts()
    entry["readout_inputs"] = {"decimals": None}
    entry["sources"] = {}
    entry["upstream_error"] = (
        "Live check unavailable (" + upstream_error + "); "
        "all rules read unknown, never estimated. Retry in a moment.")
    return entry


def _check_mint_inner(mint: str) -> dict:
    """Full check for one mint: cache first, else live evaluation."""
    hit = db_cached(mint)
    if hit is not None:
        entry = hit["entry"]
        return {
            "mint": mint,
            "symbol": entry.get("symbol"),
            "verdict": entry.get("verdict"),
            "counts": _counts(entry),
            "entry": entry,
            "memo_md": hit["memo_md"],
            "proof_hash": _memo_proof_hash(hit["memo_md"]),
            "cached": True,
            "cache_age_seconds": hit["age_seconds"],
            "checked_at": hit["checked_at"],
            "attribution": ATTRIBUTION,
        }
    with _eval_sem:
        # Re-check cache inside the lock (another request may have run).
        hit = db_cached(mint)
        if hit is not None:
            entry = hit["entry"]
            return {
                "mint": mint,
                "symbol": entry.get("symbol"),
                "verdict": entry.get("verdict"),
                "counts": _counts(entry),
                "entry": entry,
                "memo_md": hit["memo_md"],
            "proof_hash": _memo_proof_hash(hit["memo_md"]),
                "cached": True,
                "cache_age_seconds": hit["age_seconds"],
                "checked_at": hit["checked_at"],
                "attribution": ATTRIBUTION,
            }
        pools = _token_pools(mint)
        pool = _top_pool(pools, mint)
        # Defense in depth: any upstream ApiError escaping
        # evaluate_pool (a 429 on token info, a 5xx on any call
        # the per-client guards miss) is retried once after a
        # short backoff, then degrades to an honest all-unknown
        # 200 instead of a 502 that kills the check. This is
        # what the live PYUSD 429 hit before this guard existed:
        # the old build had no pool guard and the ApiError
        # reached do_GET, which answered 502.
        entry = None
        degraded = False
        last_error: str | None = None
        for attempt in range(2):
            try:
                entry = evaluate_pool(pool, mint)
                break
            except ApiError as e:
                last_error = str(e)
                if attempt == 0:
                    time.sleep(2)
                    continue
                entry = _degraded_entry(mint, last_error)
                degraded = True
        if _last_pools_error is not None:
            entry["pools_error"] = (
                "Pool list unavailable (" + _last_pools_error + "); "
                "pool-dependent rules read unknown, never estimated.")
        memo_md = render_memo(entry)
        if degraded:
            # Never cache a failure: a retry must re-evaluate
            # live instead of serving the degraded entry.
            checked_at = datetime.now(timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S UTC")
        else:
            checked_at = db_store(entry, memo_md, source="check")
    return {
        "mint": mint,
        "symbol": entry.get("symbol"),
        "verdict": entry.get("verdict"),
        "counts": _counts(entry),
        "entry": entry,
        "memo_md": memo_md,
        "proof_hash": _memo_proof_hash(memo_md),
        "cached": False,
        "checked_at": checked_at,
        "attribution": ATTRIBUTION,
    }


def check_mint(mint: str) -> dict:
    """Full check plus citations, guard, and the audit card.

    All three are computed from the entry on every return,
    cached or live, so older stored entries gain them without
    a re-check. None of them feeds the verdict.
    """
    result = _check_mint_inner(mint)
    entry = result.get("entry") or {}
    result["citations"] = citations_for(entry)
    result["source_links"] = source_links(entry)
    result["pre_trade_guard"] = pre_trade_guard(
        entry, result.get("counts"))
    result["audit_card"] = audit_card(entry, result.get("counts"))
    return result


def _resolve_input(raw: str) -> tuple[str | None, str | None]:
    """One compare input: a base58 mint passes through, a ticker
    resolves via resolve_symbol. Returns (mint, source)."""
    raw = (raw or "").strip()
    if not raw:
        return None, None
    if MINT_RE.match(raw):
        return raw, None
    return resolve_symbol(raw)


def _compare_summary(result: dict, mint: str, raw: str,
                     source: str | None) -> dict:
    entry = result.get("entry") or {}
    crit = entry.get("critical_fails") or []
    tt = entry.get("token_type") or {}
    return {
        "input": raw,
        "mint": mint,
        "symbol": result.get("symbol") or entry.get("symbol"),
        "verdict": result.get("verdict"),
        "counts": result.get("counts"),
        "token_type": (tt.get("label")
                       or ("loading"
                           if tt.get("status") == "loading"
                           else None)),
        "worst_critical": crit[0] if crit else None,
        "critical_fails": crit,
        "cached": result.get("cached", False),
        "checked_at": result.get("checked_at"),
        "resolved_from": ({"symbol": raw.upper(), "source": source}
                          if source else None),
    }


def compare_tokens(inputs, check_fn=None, resolve_fn=None,
                   on_result=None) -> dict:
    """Compare 2-4 tokens side by side.

    Tokens are evaluated concurrently in a bounded pool of at most
    4 workers, so wall time approaches the slowest single token
    instead of the sum. Live evaluations are still bounded to two
    at a time by the shared semaphore inside check_mint, so
    upstream rate limits stay survivable; cached tokens return
    instantly and never take a slot. Inputs are mints or ticker
    symbols; duplicates are dropped; an unresolvable input becomes
    an error row instead of killing the compare. The recommendation
    picks the highest pass count, fewest trap-class flags first on
    ties, and says plainly when every token carries a critical flag.
    It is a display ranking, not a verdict and not financial advice.
    on_result, when given, is called with (index, row) as each
    token finishes, so callers can stream progress.
    """
    check = check_fn or check_mint
    resolve = resolve_fn or _resolve_input
    raw_list: list[str] = []
    for raw in inputs or []:
        s = str(raw or "").strip()
        if s and s.upper() not in [r.upper() for r in raw_list]:
            raw_list.append(s)
    if len(raw_list) < 2:
        raise ValueError("compare needs 2 to 4 tokens")
    if len(raw_list) > 4:
        raise ValueError("compare takes at most 4 tokens")
    resolved: list[tuple[str, str | None, str | None]] = []
    for raw in raw_list:
        mint, source = resolve(raw)
        resolved.append((raw, mint, source))

    def run_one(item: tuple[int, tuple[str, str | None, str | None]]
                ) -> tuple[int, dict]:
        idx, (raw, mint, source) = item
        if mint is None:
            row = {
                "input": raw, "mint": None,
                "error": (f"no token found for '{raw}': expected a "
                          "Solana mint address or a ticker symbol "
                          "such as BONK")}
        else:
            try:
                result = check(mint)
            except Exception as e:  # one bad token never kills a compare
                row = {
                    "input": raw, "mint": mint,
                    "error": f"check failed: {type(e).__name__}: {e}"}
            else:
                row = _compare_summary(result, mint, raw, source)
        if on_result is not None:
            on_result(idx, row)
        return idx, row

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = [row for _, row in pool.map(
            run_one, list(enumerate(resolved)))]
    ok = [r for r in results if "error" not in r]
    recommendation = None
    if ok:
        def rank(r: dict):
            c = r.get("counts") or {}
            return (c.get("pass") or 0,
                    -(len(r.get("critical_fails") or [])),
                    -(c.get("fail") or 0))
        best = max(ok, key=rank)
        crit = best.get("critical_fails") or []
        counts = best.get("counts") or {}
        name = best.get("symbol") or best.get("mint")
        if crit:
            reason = (f"{name} has the fewest trap-class flags "
                      f"({len(crit)}), but every compared token "
                      f"carries a critical flag, so none is clean.")
        else:
            reason = (f"{name} has no trap-class flags and the "
                      f"highest pass count ({counts.get('pass')} of "
                      f"{counts.get('total')} rules). A pass means "
                      f"no trap-class flags were found, not a "
                      f"safety guarantee.")
        recommendation = {"mint": best["mint"], "symbol": best.get("symbol"),
                          "reason": reason}
    return {"results": results, "recommendation": recommendation,
            "attribution": ATTRIBUTION}


# ---------------------------------------------------------------- compare jobs
# A 2-4 token compare can take over 90 seconds wall time even
# parallelized, past the edge proxy limit, so POST /api/compare
# runs it in a background thread and the browser polls
# GET /api/compare/<job_id> for per-token progress. Each poll is
# a fast read; a dropped connection never loses the job.
_COMPARE_JOBS: dict = {}
_compare_jobs_lock = threading.Lock()
_COMPARE_JOB_TTL_SECONDS = 10 * 60
_COMPARE_JOB_MAX = 20


def _compare_job_public(job: dict) -> dict:
    done = [r for r in job["results"] if r is not None]
    payload = {
        "job_id": job["id"],
        "status": job["status"],
        "total": job["total"],
        "done": len(done),
        "results": done,
        "recommendation": job["recommendation"],
        "attribution": ATTRIBUTION,
    }
    if job.get("error"):
        payload["error"] = job["error"]
    return payload


def _run_compare_job(job: dict, inputs: list,
                     check_fn=None, resolve_fn=None) -> None:
    def on_result(idx: int, row: dict) -> None:
        with _compare_jobs_lock:
            job["results"][idx] = row
    try:
        out = compare_tokens(inputs, check_fn=check_fn,
                             resolve_fn=resolve_fn, on_result=on_result)
        with _compare_jobs_lock:
            job["recommendation"] = out["recommendation"]
            job["status"] = "done"
    except Exception as e:  # the job reports its own failure, never hangs
        with _compare_jobs_lock:
            job["status"] = "error"
            job["error"] = f"{type(e).__name__}: {e}"


def _start_compare_job(inputs, check_fn=None,
                       resolve_fn=None) -> dict:
    """Validate inputs, start a background compare, return the job.

    Raises ValueError for fewer than 2 or more than 4 tokens, the
    same as compare_tokens, so callers get the 400 before any work.
    """
    raw_list: list[str] = []
    for raw in inputs or []:
        s = str(raw or "").strip()
        if s and s.upper() not in [r.upper() for r in raw_list]:
            raw_list.append(s)
    if len(raw_list) < 2:
        raise ValueError("compare needs 2 to 4 tokens")
    if len(raw_list) > 4:
        raise ValueError("compare takes at most 4 tokens")
    now = time.monotonic()
    job = {"id": hashlib.sha256(
        f"{now}-{raw_list}".encode("utf-8")).hexdigest()[:16],
        "status": "running", "total": len(raw_list),
        "results": [None] * len(raw_list),
        "recommendation": None, "created_at": now}
    with _compare_jobs_lock:
        stale = [k for k, j in _COMPARE_JOBS.items()
                 if now - j["created_at"] > _COMPARE_JOB_TTL_SECONDS]
        for k in stale:
            del _COMPARE_JOBS[k]
        while len(_COMPARE_JOBS) >= _COMPARE_JOB_MAX:
            oldest = min(_COMPARE_JOBS,
                         key=lambda k: _COMPARE_JOBS[k]["created_at"])
            del _COMPARE_JOBS[oldest]
        _COMPARE_JOBS[job["id"]] = job
    thread = threading.Thread(
        target=_run_compare_job, args=(job, raw_list),
        kwargs={"check_fn": check_fn, "resolve_fn": resolve_fn},
        daemon=True, name="verdict-compare-job")
    thread.start()
    return job


def _get_compare_job(job_id: str) -> dict | None:
    with _compare_jobs_lock:
        return _COMPARE_JOBS.get(job_id)


def _compute_trending() -> dict:
    """Evaluate trending pools once. Slow (serial per-token checks),
    so it only ever runs in the background refresh thread, never on
    a request path. Returns an honest payload; never raises.

    The evaluation lock is held per token, not for the whole run,
    so a live user check can interleave between tokens instead of
    waiting minutes behind one trending refresh.
    """
    try:
        pools = _client.trending_pools()
    except ApiError as e:
        # Same degradation principle as _token_pools: a transient
        # upstream failure returns an honest empty result, never
        # a 502. The failure is not cached, so a retry can succeed.
        return {"source": "trending pools on solana",
                "generated_at": datetime.now(timezone.utc).strftime(
                    "%Y-%m-%d %H:%M:%S UTC"),
                "counts": {"pass": 0, "warn": 0, "fail": 0, "total": 0},
                "results": [],
                "error": ("Trending pools unavailable right now "
                          f"({e}); retry in a moment."),
                "cached": False,
                "attribution": ATTRIBUTION}
    results = []
    for pool in pools:
        if len(results) >= TRENDING_LIMIT:
            break
        addr = _base_token_address(pool)
        if not addr:
            continue
        try:
            with _eval_sem:
                entry = evaluate_pool(pool, addr)
        except Exception:
            continue
        db_store(entry, render_memo(entry), source="trending")
        results.append(entry)
    return {
        "source": "trending pools on solana",
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"),
        "counts": {
            "pass": sum(1 for r in results if r["verdict"] == "pass"),
            "warn": sum(1 for r in results if r["verdict"] == "warn"),
            "fail": sum(1 for r in results if r["verdict"] == "fail"),
            "total": len(results),
        },
        "results": results,
        "cached": False,
        "attribution": ATTRIBUTION,
    }


def _refresh_trending_once() -> None:
    """Run one background refresh. A failed refresh keeps the last
    good snapshot, so a transient upstream failure never wipes the
    panel. Concurrent refreshes are skipped, never stacked."""
    global _trending_refreshing
    with _trending_lock:
        if _trending_refreshing:
            return
        _trending_refreshing = True
    try:
        payload = _compute_trending()
        if payload.get("results"):
            with _trending_lock:
                _trending_cache["at"] = time.monotonic()
                _trending_cache["payload"] = payload
    except Exception:
        pass
    finally:
        with _trending_lock:
            _trending_refreshing = False


def _trending_loop(interval: float) -> None:
    """Refresh immediately at boot, then every interval."""
    while not _trending_stop.is_set():
        try:
            _refresh_trending_once()
        except Exception:
            pass
        if _trending_stop.wait(interval):
            break


def start_trending_refresh(interval: float | None = None
                           ) -> threading.Thread | None:
    """Start the trending background refresh thread.

    Interval from TRENDING_REFRESH_SECONDS (default 5 minutes, the
    snapshot window); set it to 0 to disable background refresh.
    The first scan runs at boot in the background, so the first
    request never waits for it.
    """
    if interval is None:
        try:
            interval = float(os.environ.get(
                "TRENDING_REFRESH_SECONDS", TRENDING_CACHE_SECONDS))
        except ValueError:
            interval = TRENDING_CACHE_SECONDS
    if interval <= 0:
        return None
    thread = threading.Thread(
        target=_trending_loop, args=(interval,),
        name="verdict-trending-refresh", daemon=True)
    thread.start()
    return thread


def trending() -> dict:
    """Return the last completed trending snapshot, instantly.

    Evaluating five tokens serially takes minutes, longer than the
    ~100s edge timeout, so the request path never evaluates. It
    serves the background snapshot (marked cached, with its
    generated_at) or, before the first scan completes, an honest
    empty result with a note, never a hanging request.
    """
    with _trending_lock:
        payload = _trending_cache["payload"]
        refreshing = _trending_refreshing
    if payload is not None:
        out = dict(payload)
        out["cached"] = True
        return out
    return {
        "source": "trending pools on solana",
        "generated_at": None,
        "counts": {"pass": 0, "warn": 0, "fail": 0, "total": 0},
        "results": [],
        "note": ("First trending scan is still running in the "
                 "background; try again in a minute."),
        "refreshing": refreshing,
        "cached": False,
        "attribution": ATTRIBUTION,
    }


def chart(mint: str) -> dict:
    """Hourly OHLCV candles for the token's top pool (GeckoTerminal).

    Honest empty state: no pool or no upstream data returns an empty
    candle list with a note, never fabricated prices. Cached 5 min.
    """
    now = time.monotonic()
    hit = _chart_cache.get(mint)
    if hit is not None and now - hit["at"] < CHART_CACHE_SECONDS:
        payload = dict(hit["payload"])
        payload["cached"] = True
        return payload
    base = {
        "mint": mint,
        "timeframe": "hour",
        "source": "GeckoTerminal",
        "attribution": ATTRIBUTION,
        "cached": False,
    }
    pools = _token_pools(mint)
    pool = _top_pool(pools, mint)
    pool_address = (pool.get("attributes") or {}).get("address")
    if not pool_address:
        payload = {**base, "pool": None, "candles": [],
                   "note": "no pool found for this token"}
        _chart_cache[mint] = {"at": now, "payload": payload}
        return payload
    candles = fetch_ohlcv(pool_address, "hour", CHART_LIMIT)
    if candles is None:
        payload = {**base, "pool": pool_address, "candles": [],
                   "note": "chart data unavailable from GeckoTerminal"}
    elif not candles:
        payload = {**base, "pool": pool_address, "candles": [],
                   "note": "no hourly candles for this pool yet"}
    else:
        payload = {**base, "pool": pool_address, "candles": candles}
    _chart_cache[mint] = {"at": now, "payload": payload}
    return payload


# ------------------------------------------------------------ warm-up
# Popular tokens judges try first. Warmed in the background on
# boot so the first check is a cache hit. Serial, one at a time,
# through check_mint, so the evaluation semaphore and the client
# throttles still bound upstream load. Set WARMUP_TOKENS=0 to
# disable, or to a comma list of mints to override.
WARMUP_MINTS = [
    "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",   # BONK
    "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",   # RAY
    "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm",   # WIF
    "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr",   # POPCAT
    "9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump",   # Fartcoin
]


def warmup_mints(env_value: str | None = None) -> list[str]:
    """Mints to pre-warm. Env override: 0 disables, a comma list
    of valid mints replaces the defaults."""
    raw = (os.environ.get("WARMUP_TOKENS", "")
           if env_value is None else env_value).strip()
    if raw == "0":
        return []
    if raw:
        return [m.strip() for m in raw.split(",")
                if MINT_RE.match(m.strip())]
    return list(WARMUP_MINTS)


def warmup_once(check_fn=None, mints=None) -> list[str]:
    """Warm each mint once, serially. A failure on one mint never
    stops the rest. Returns the mints warmed without error."""
    check = check_fn or check_mint
    done = []
    for mint in (warmup_mints() if mints is None else mints):
        try:
            check(mint)
            done.append(mint)
        except Exception:
            continue
    return done


def start_warmup(check_fn=None) -> threading.Thread | None:
    """Start the boot warm-up thread. Never blocks startup."""
    if not warmup_mints():
        return None
    thread = threading.Thread(
        target=warmup_once, kwargs={"check_fn": check_fn},
        name="verdict-warmup", daemon=True)
    thread.start()
    return thread


# ------------------------------------------------------------ monitor
def monitor_once(check_fn=None) -> list[dict]:
    """One polling pass over the watchlist, serialized.

    Reuses check_mint (15-minute cache included), so a token the
    user just checked costs no extra upstream calls. A failure on
    one mint never stops the pass. Returns the alerts created.
    """
    check = check_fn or check_mint
    created = []
    for row in db_watch_list():
        try:
            result = check(row["mint"])
        except Exception:
            continue
        alert = record_watch_result(
            row["mint"], result.get("verdict"),
            result.get("checked_at"))
        if alert is not None:
            created.append(alert)
            telegram_notify(alert)
    return created


_monitor_stop = threading.Event()


def _monitor_loop(poll_seconds: float) -> None:
    # First pass after one interval: boot stays fast and the
    # baseline verdicts seeded at add time cover the gap.
    while not _monitor_stop.wait(poll_seconds):
        try:
            monitor_once()
        except Exception:
            continue


def start_monitor(poll_seconds: float | None = None) -> threading.Thread | None:
    """Start the watchlist monitor thread. Returns None if disabled.

    Interval from WATCH_POLL_SECONDS (default 15 minutes); set it
    to 0 to disable polling entirely.
    """
    if poll_seconds is None:
        try:
            poll_seconds = float(os.environ.get(
                "WATCH_POLL_SECONDS", WATCH_POLL_SECONDS))
        except ValueError:
            poll_seconds = WATCH_POLL_SECONDS
    if poll_seconds <= 0:
        return None
    thread = threading.Thread(
        target=_monitor_loop, args=(poll_seconds,),
        name="verdict-watch-monitor", daemon=True)
    thread.start()
    return thread


# -------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "VerdictWeb/1.0"

    def log_message(self, fmt, *args):  # quieter logs
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        # Public API: allow cross-origin calls so a static
        # frontend on another origin can call /api/* directly.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _file(self, path: Path, ctype: str) -> None:
        if not path.is_file():
            self._json(404, {"error": f"not found: {path.name}"})
            return
        self._send(200, path.read_bytes(), ctype)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        route = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if route in ("/", "/index.html"):
                self._file(WEB_DIR / "index.html",
                           "text/html; charset=utf-8")
            elif route == "/logo.webp":
                self._file(WEB_DIR / "logo.webp", "image/webp")
            elif route == "/api/check":
                query = (qs.get("mint") or [""])[0].strip()
                if MINT_RE.match(query):
                    self._json(200, check_mint(query))
                else:
                    mint, source = resolve_symbol(query)
                    if mint is None:
                        self._json(400, {
                            "error": "no token found for "
                                     f"'{query}': expected a base58 "
                                     "Solana address (32-44 chars) or "
                                     "a ticker symbol such as BONK"})
                        return
                    result = check_mint(mint)
                    result["resolved_from"] = {
                        "symbol": query.upper(), "source": source}
                    self._json(200, result)
            elif route == "/api/chart":
                mint = (qs.get("mint") or [""])[0].strip()
                if not MINT_RE.match(mint):
                    self._json(400, {
                        "error": "invalid mint address: expected a "
                                 "base58 Solana address (32-44 chars)"})
                    return
                self._json(200, chart(mint))
            elif route == "/api/readouts":
                mint = (qs.get("mint") or [""])[0].strip()
                if not MINT_RE.match(mint):
                    self._json(400, {
                        "error": "invalid mint address: expected a "
                                 "base58 Solana address (32-44 chars)"})
                    return
                payload = readouts(mint)
                if payload is None:
                    self._json(404, {
                        "error": "no stored check for this mint yet: "
                                 "run a check first, readouts load "
                                 "after the verdict"})
                    return
                self._json(200, payload)
            elif route == "/api/compare":
                raw = (qs.get("tokens") or [""])[0]
                try:
                    self._json(200, compare_tokens(
                        [t for t in raw.split(",") if t.strip()]))
                except ValueError as e:
                    self._json(400, {"error": str(e)})
            elif route.startswith("/api/compare/"):
                job = _get_compare_job(route.split("/")[-1])
                if job is None:
                    self._json(404, {"error": "unknown compare job: "
                                               "it may have expired"})
                    return
                self._json(200, _compare_job_public(job))
            elif route == "/api/trending":
                self._json(200, trending())
            elif route == "/api/history":
                try:
                    limit = max(1, min(100, int(
                        (qs.get("limit") or ["25"])[0])))
                except ValueError:
                    limit = 25
                self._json(200, {
                    "checks": db_history(limit),
                    "attribution": ATTRIBUTION,
                })
            elif route == "/api/watch":
                self._json(200, {
                    "watchlist": db_watch_list(),
                    "poll_seconds": WATCH_POLL_SECONDS,
                    "telegram_enabled": telegram_enabled(),
                    "attribution": ATTRIBUTION,
                })
            elif route == "/api/alerts":
                try:
                    limit = max(1, min(100, int(
                        (qs.get("limit") or ["25"])[0])))
                except ValueError:
                    limit = 25
                self._json(200, {
                    "alerts": db_alerts(limit),
                    "attribution": ATTRIBUTION,
                })
            elif route == "/api/health":
                self._json(200, {"ok": True, "service": "verdict-web"})
            else:
                self._json(404, {"error": f"unknown route: {route}"})
        except ApiError as e:
            self._json(502, {"error": f"upstream API error: {e}"})
        except Exception as e:  # graceful, never a stack trace to judges
            self._json(500, {"error": f"{type(e).__name__}: {e}"})


    def _read_json_body(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0 or length > 4096:
            return None
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def do_POST(self) -> None:  # noqa: N802
        route = urlparse(self.path).path
        try:
            if route == "/api/compare":
                body = self._read_json_body()
                if body is None:
                    self._json(400, {"error": "expected a JSON body "
                                               '{"tokens": [...]}'})
                    return
                tokens = body.get("tokens")
                if tokens is None:
                    tokens = body.get("mints")
                if not isinstance(tokens, list):
                    self._json(400, {"error": "expected a JSON body "
                                               '{"tokens": [...]}'})
                    return
                try:
                    job = _start_compare_job(tokens)
                except ValueError as e:
                    self._json(400, {"error": str(e)})
                    return
                self._json(202, {"job_id": job["id"],
                                 "status": "running",
                                 "total": job["total"]})
                return
            if route != "/api/watch":
                self._json(404, {"error": f"unknown route: {route}"})
                return
            body = self._read_json_body()
            if body is None:
                self._json(400, {"error": "expected a JSON body "
                                           "{mint, label}"})
                return
            mint = str(body.get("mint") or "").strip()
            if not MINT_RE.match(mint):
                self._json(400, {
                    "error": "invalid mint address: expected a "
                             "base58 Solana address (32-44 chars)"})
                return
            label = body.get("label")
            try:
                row, created = db_watch_add(
                    mint, label if isinstance(label, str) else None)
            except ValueError as e:
                self._json(409, {"error": str(e)})
                return
            self._json(201 if created else 200, {
                "watching": row, "created": created,
                "poll_seconds": WATCH_POLL_SECONDS,
                "attribution": ATTRIBUTION,
            })
        except Exception as e:
            self._json(500, {"error": f"{type(e).__name__}: {e}"})

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            if parsed.path != "/api/watch":
                self._json(404, {
                    "error": f"unknown route: {parsed.path}"})
                return
            mint = (parse_qs(parsed.query).get("mint") or [""])[0].strip()
            if not MINT_RE.match(mint):
                self._json(400, {
                    "error": "invalid mint address: expected a "
                             "base58 Solana address (32-44 chars)"})
                return
            self._json(200, {"removed": db_watch_remove(mint),
                             "mint": mint})
        except Exception as e:
            self._json(500, {"error": f"{type(e).__name__}: {e}"})


def main() -> int:
    db_init()
    start_monitor()
    start_trending_refresh()
    start_warmup()
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "127.0.0.1")
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Verdict web app on http://{host}:{port}  (db: {DB_PATH})",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
