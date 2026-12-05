"""Verdict CLI: fetch Solana pools, apply vetting rules, print shortlist JSON.

Usage:
    python3 -m tailscout.scout --source new --limit 10
    python3 -m tailscout.scout --source trending --limit 10 --min-reserve 1000

Read-only GETs only. No trading, no wallet, no funds.
Data provided by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck;
bonding-curve stage and mint-account extensions by Solana RPC;
creator history by pumpdata.fun / Solana RPC
(attribution printed in output, per-figure sources in each entry).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .brief import write_brief
from .coingecko_client import ApiError, TailScoutClient
from .creator_client import CreatorClient
from .dexscreener_client import DexScreenerClient
from .holders_client import HoldersClient
from .jupiter_client import JupiterClient
from .launch_client import LaunchClient
from .locker_client import LockerClient
from .memo import memo_filename, render_memo
from .mint_client import MintClient
from .pumpfun_client import PumpFunClient
from .rugcheck_client import RugCheckClient
from .rules import evaluate
from .token_type import classify_entry_inputs
from .trades_client import TradesClient
from .wallet_cluster_client import WalletClusterClient


def _base_token_address(pool: dict) -> str | None:
    rel = (pool.get("relationships") or {}).get("base_token") or {}
    data = rel.get("data") or {}
    raw = data.get("id") or ""
    # IDs look like "solana_<address>"
    return raw.split("_", 1)[1] if "_" in raw else (raw or None)


def _dex_id(pool: dict) -> str | None:
    rel = (pool.get("relationships") or {}).get("dex") or {}
    data = rel.get("data") or {}
    return data.get("id") or None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verdict Solana pool scout")
    ap.add_argument("--source", choices=["new", "trending"], default="new")
    ap.add_argument("--network", default="solana")
    ap.add_argument("--limit", type=int, default=10,
                    help="max pools to evaluate (each needs 1 info call)")
    ap.add_argument("--min-reserve", type=float, default=0.0,
                    help="skip pools below this reserve_in_usd before info calls")
    ap.add_argument("--no-rugcheck", action="store_true",
                    help="skip RugCheck LP-lock / ex-pool holder data")
    ap.add_argument("--rugcheck-delay", type=float, default=1.0,
                    help="min seconds between RugCheck calls (rate limits)")
    ap.add_argument("--no-pumpfun", action="store_true",
                    help="skip pump.fun BondingCurve stage via Solana RPC")
    ap.add_argument("--pumpfun-delay", type=float, default=1.0,
                    help="min seconds between Solana RPC calls (rate limits)")
    ap.add_argument("--no-rpc", action="store_true",
                    help="skip mint-account Token-2022 extension check via Solana RPC")
    ap.add_argument("--rpc-delay", type=float, default=None,
                    help="min seconds between mint RPC calls "
                         "(default: same as --pumpfun-delay)")
    ap.add_argument("--no-creator", action="store_true",
                    help="skip creator-history (payer prior launches) check")
    ap.add_argument("--creator-delay", type=float, default=1.0,
                    help="min seconds between pumpdata/RPC creator calls")
    ap.add_argument("--creator-cache", default=None,
                    help="JSON cache file for creator history "
                         "(saves pumpdata free-tier calls)")
    ap.add_argument("--no-launch", action="store_true",
                    help="skip launch-bundle / dev-sold checks "
                         "(pumpdata launch record + payer balance RPC)")
    ap.add_argument("--no-dexscreener", action="store_true",
                    help="skip DexScreener per-side reserve fallback "
                         "(single_sided_pool)")
    ap.add_argument("--no-jupiter", action="store_true",
                    help="skip Jupiter tokens audit fallbacks "
                         "(authority / dev holding / dev mints / "
                         "launchpad provenance)")
    ap.add_argument("--no-trades", action="store_true",
                    help="skip sampled pool-trades wash-churn check "
                         "(GeckoTerminal last-300 trades, 1 call)")
    ap.add_argument("--no-lockers", action="store_true",
                    help="skip on-chain lock-permission reads "
                         "(Jupiter/Streamflow lock accounts via RPC)")
    ap.add_argument("--no-token-type", action="store_true",
                    help="skip token-type classification panel "
                         "(Jupiter tags + CoinGecko categories; "
                         "context only, never feeds the verdict)")
    ap.add_argument("--no-cluster", action="store_true",
                    help="skip bounded wallet-cluster sample "
                         "(holder wallet ages + first funders "
                         "via Solana RPC; rules 30-31)")
    ap.add_argument("--locker-delay", type=float, default=1.0,
                    help="min seconds between locker RPC calls")
    ap.add_argument("--memo-dir", default=None,
                    help="write one markdown memo per evaluated token here")
    ap.add_argument("--brief", action="store_true",
                    help="also write daily brief (brief.md + brief.txt)")
    ap.add_argument("--brief-dir", default=None,
                    help="brief output dir (default: --memo-dir or .)")
    args = ap.parse_args(argv)

    client = TailScoutClient()
    rugcheck = None if args.no_rugcheck else RugCheckClient(
        min_interval=args.rugcheck_delay)
    pumpfun = None if args.no_pumpfun else PumpFunClient(
        min_interval=args.pumpfun_delay)
    mint_client = None if args.no_rpc else MintClient(
        min_interval=(args.rpc_delay if args.rpc_delay is not None
                      else args.pumpfun_delay))
    creator_client = None if args.no_creator else CreatorClient(
        min_interval=args.creator_delay,
        rpc_min_interval=args.creator_delay,
        cache_file=args.creator_cache)
    launch_client = None if args.no_launch else LaunchClient(
        min_interval=args.creator_delay,
        rpc_min_interval=args.creator_delay)
    dexscreener_client = None if args.no_dexscreener else DexScreenerClient()
    jupiter_client = None if args.no_jupiter else JupiterClient()
    trades_client = None if args.no_trades else TradesClient()
    locker_client = None if args.no_lockers else LockerClient(
        min_interval=args.locker_delay)
    holders_client = HoldersClient(min_interval=args.rpc_delay
                                   if args.rpc_delay is not None else 1.0)
    cluster_client = None if args.no_cluster else WalletClusterClient(
        min_interval=args.rpc_delay if args.rpc_delay is not None else 1.0)
    fetch = client.new_pools if args.source == "new" else client.trending_pools
    try:
        pools = fetch(network=args.network)
    except ApiError as e:
        print(json.dumps({"error": str(e), "source": args.source}))
        return 1

    results = []
    evaluated = 0
    for pool in pools:
        if evaluated >= args.limit:
            break
        attrs = pool.get("attributes") or {}
        try:
            reserve = float(attrs.get("reserve_in_usd") or 0)
        except (TypeError, ValueError):
            reserve = 0.0
        if reserve < args.min_reserve:
            continue
        addr = _base_token_address(pool)
        if not addr:
            continue
        try:
            info = client.token_info(addr, network=args.network)
        except ApiError as e:
            info = {}
            info_error = str(e)
        else:
            info_error = None
        rc_data = rugcheck.get(addr) if rugcheck is not None else None
        curve_data = pumpfun.get(addr) if pumpfun is not None else None
        mint_data = mint_client.get(addr) if mint_client is not None else None
        # Jupiter first: its launchpad slug tells the creator and
        # launch clients whether non-pump.fun coverage applies.
        jup_data = (jupiter_client.get(addr)
                    if jupiter_client is not None else None)
        launchpad_slug = jup_data.launchpad if jup_data is not None else None
        creator_data = (creator_client.get(addr, rugcheck=rc_data,
                                           launchpad=launchpad_slug)
                        if creator_client is not None else None)
        launch_data = None
        if launch_client is not None:
            payload = (creator_client.launch_payload(addr)
                       if creator_client is not None else None)
            launch_data = launch_client.get(addr, payload=payload,
                                            launchpad=launchpad_slug)
        dex_id = _dex_id(pool)
        ds_data = (dexscreener_client.get(addr, attrs.get("address"))
                   if dexscreener_client is not None else None)
        sell_quote = None
        ticker_matches = None
        if jupiter_client is not None:
            decimals = info.get("decimals")
            amount = (10 ** int(decimals)
                      if isinstance(decimals, (int, float))
                      and not isinstance(decimals, bool)
                      and 0 <= int(decimals) <= 18 else 1_000_000)
            sell_quote = jupiter_client.quote_sell(addr, amount)
            if info.get("symbol"):
                ticker_matches = jupiter_client.search_symbol(
                    str(info["symbol"]))
        trades_data = (trades_client.get(attrs.get("address"))
                       if trades_client is not None else None)
        locker_data = (locker_client.get(rc_data.lockers)
                       if locker_client is not None and rc_data is not None
                       and rc_data.lockers else None)
        holders_data = holders_client.get(addr, rugcheck=rc_data)
        cluster_data = (cluster_client.get(addr, holders=holders_data)
                        if cluster_client is not None else None)
        verdict = evaluate(
            attrs, info, rugcheck=rc_data, mint=mint_data,
            curve_stage=(curve_data.stage if curve_data is not None else None),
            dex_id=dex_id, creator=creator_data, launch=launch_data,
            dexscreener=ds_data, jupiter=jup_data, trades=trades_data,
            locker=locker_data, sell_quote=sell_quote,
            ticker_matches=ticker_matches, cluster=cluster_data)
        entry = verdict.to_dict()
        # Token-type classification runs AFTER the verdict and
        # never feeds it (hard rule,
        # token-type-research-2026-12-05.md).
        if not args.no_token_type:
            entry["token_type"] = classify_entry_inputs(
                info=info, jupiter=jup_data,
                cg_categories=client.coin_categories(addr),
                pool_created_at=attrs.get("pool_created_at"))
        backend = "coingecko" if client.use_coingecko else "geckoterminal"
        entry.update({
            "pool_name": attrs.get("name"),
            "pool_address": attrs.get("address"),
            "dex_id": dex_id,
            "reserve_in_usd": attrs.get("reserve_in_usd"),
            "pool_created_at": attrs.get("pool_created_at"),
            "price_usd": attrs.get("base_token_price_usd"),
            "fdv_usd": attrs.get("fdv_usd"),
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
                                  if launch_data is not None
                                  else "unavailable"),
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
                               if not args.no_token_type
                               and jup_data is not None
                               else "unavailable"),
            },
        })
        if curve_data is not None:
            entry["pumpfun"] = curve_data.to_dict()
        elif pumpfun is not None and pumpfun.last_error:
            entry["pumpfun_error"] = pumpfun.last_error
        if mint_data is not None:
            entry["mint"] = mint_data.to_dict()
        elif mint_client is not None and mint_client.last_error:
            entry["mint_error"] = mint_client.last_error
        if rc_data is not None:
            entry["rugcheck"] = rc_data.to_dict()
        elif rugcheck is not None and rugcheck.last_error:
            entry["rugcheck_error"] = rugcheck.last_error
        if creator_data is not None:
            entry["creator"] = creator_data.to_dict()
        elif creator_client is not None and creator_client.last_error:
            entry["creator_error"] = creator_client.last_error
        if launch_data is not None:
            entry["launch"] = launch_data.to_dict()
        elif launch_client is not None and launch_client.last_error:
            entry["launch_error"] = launch_client.last_error
        if ds_data is not None:
            entry["dexscreener"] = ds_data.to_dict()
        elif dexscreener_client is not None and dexscreener_client.last_error:
            entry["dexscreener_error"] = dexscreener_client.last_error
        if jup_data is not None:
            entry["jupiter"] = jup_data.to_dict()
        elif jupiter_client is not None and jupiter_client.last_error:
            entry["jupiter_error"] = jupiter_client.last_error
        if trades_data is not None:
            entry["trades"] = trades_data.to_dict()
        elif trades_client is not None and trades_client.last_error:
            entry["trades_error"] = trades_client.last_error
        if locker_data is not None:
            entry["lockers"] = locker_data.to_dict()
        elif locker_client is not None and locker_client.last_error:
            entry["lockers_error"] = locker_client.last_error
        if holders_data is not None:
            entry["holders"] = holders_data.to_dict()
        elif holders_client.last_error:
            entry["holders_error"] = holders_client.last_error
        if cluster_data is not None:
            entry["cluster"] = cluster_data.to_dict()
        elif cluster_client is not None and cluster_client.last_error:
            entry["cluster_error"] = cluster_client.last_error
        if info_error:
            entry["info_error"] = info_error
        results.append(entry)
        evaluated += 1

    summary = {
        "attribution": "Data provided by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage, mint extensions and lock permissions by Solana RPC; creator history by pumpdata.fun / Solana RPC",
        "source": args.source,
        "network": args.network,
        "backend": "coingecko" if client.use_coingecko else "geckoterminal-public",
        "pools_fetched": len(pools),
        "pools_evaluated": evaluated,
        "pumpdata_calls_used": (creator_client.pumpdata_calls
                                if creator_client is not None else 0),
        "pumpdata_rate_remaining": (creator_client.pumpdata_remaining
                                    if creator_client is not None else None),
        "pass": sum(1 for r in results if r["verdict"] == "pass"),
        "warn": sum(1 for r in results if r["verdict"] == "warn"),
        "fail": sum(1 for r in results if r["verdict"] == "fail"),
        "results": results,
    }
    if args.memo_dir:
        memo_dir = Path(args.memo_dir)
        memo_dir.mkdir(parents=True, exist_ok=True)
        written = []
        for entry in results:
            path = memo_dir / memo_filename(entry)
            path.write_text(render_memo(entry), encoding="utf-8")
            written.append(str(path))
        summary["memos_written"] = written
    if args.brief or args.brief_dir:
        brief_dir = args.brief_dir or args.memo_dir or "."
        md_path, txt_path = write_brief(
            results, brief_dir,
            source=f"{args.source} pools on {args.network}")
        summary["brief_written"] = [str(md_path), str(txt_path)]
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
