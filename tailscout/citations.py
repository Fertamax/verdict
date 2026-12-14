"""Clickable per-figure citations and the pre-trade guard.

Every link here points at a public page for the exact mint or pool
the figure came from. A link is only emitted when the address it
needs is present in the entry, so nothing is invented. Sources
without a public per-token page (raw RPC reads, pumpdata records)
link to the closest public record of the same account on Solscan,
and the label says so plainly.

The pre-trade guard is a warning panel tied to the latest verdict.
It never executes a transaction and never connects a wallet. The
swap link sits below the warning, and PASS is never called safe.
"""

from __future__ import annotations

import re

_BASE58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def _addr(value) -> str | None:
    if isinstance(value, str) and _BASE58.match(value.strip()):
        return value.strip()
    return None


def source_links(entry: dict) -> dict:
    """Public source pages for one check entry, keyed by source id.

    Keys mirror the entry["sources"] values the web UI already
    labels, plus plain page keys (dexscreener, geckoterminal,
    rugcheck, solscan, jupiter). Missing addresses drop the link.
    """
    mint = _addr(entry.get("token"))
    pool = _addr(entry.get("pool_address"))
    links: dict[str, dict] = {}
    if pool:
        links["geckoterminal"] = {
            "label": "GeckoTerminal pool",
            "url": f"https://www.geckoterminal.com/solana/pools/{pool}",
        }
        links["dexscreener"] = {
            "label": "DexScreener pair",
            "url": f"https://dexscreener.com/solana/{pool}",
        }
    elif mint:
        links["dexscreener"] = {
            "label": "DexScreener token",
            "url": f"https://dexscreener.com/solana/{mint}",
        }
    if mint:
        links["rugcheck"] = {
            "label": "RugCheck report",
            "url": f"https://rugcheck.xyz/tokens/{mint}",
        }
        links["solscan"] = {
            "label": "Solscan token",
            "url": f"https://solscan.io/token/{mint}",
        }
        links["jupiter"] = {
            "label": "Jupiter token",
            "url": f"https://jup.ag/tokens/{mint}",
        }
    creator = entry.get("creator") or {}
    payer = _addr(creator.get("payer_wallet"))
    if payer:
        links["creator_wallet"] = {
            "label": "Creator wallet on Solscan",
            "url": f"https://solscan.io/account/{payer}",
        }
    return links


# Which public page backs each entry["sources"] key. The first
# available page wins. RPC-backed figures link to the mint account
# on Solscan, which is the same public record the RPC read.
_SOURCE_PAGE = {
    "pools": ("geckoterminal", "dexscreener"),
    "token_info": ("geckoterminal", "dexscreener", "solscan"),
    "lp_locked": ("rugcheck",),
    "top10": ("rugcheck", "solscan"),
    "curve_stage": ("solscan",),
    "token2022": ("solscan",),
    "lp_lock_quality": ("rugcheck",),
    "insider": ("rugcheck",),
    "metadata": ("rugcheck", "solscan"),
    "wash": ("geckoterminal", "dexscreener"),
    "single_sided": ("dexscreener", "rugcheck"),
    "lock_permissions": ("rugcheck",),
    "provenance": ("solscan",),
    "latent_authority": ("solscan",),
    "creator": ("creator_wallet", "rugcheck", "solscan"),
    "launch_bundle": ("solscan",),
    "dev_sold": ("solscan",),
    "wash_churn": ("geckoterminal", "dexscreener"),
    "holders": ("rugcheck", "solscan"),
    "wallet_cluster": ("solscan",),
    "token_type": ("jupiter",),
    "exit_depth": ("jupiter",),
}


def citations_for(entry: dict) -> dict:
    """Per-source citation links for the figures and rule rows.

    Returns {source_key: {label, url}} for every source key in
    entry["sources"] that has a public page. A source marked
    unavailable gets no link, because there is no figure to cite.
    """
    pages = source_links(entry)
    out: dict[str, dict] = {}
    for key, raw in (entry.get("sources") or {}).items():
        if not raw or str(raw) == "unavailable":
            continue
        for page in _SOURCE_PAGE.get(key, ()):
            if page in pages:
                out[key] = pages[page]
                break
    return out


def pre_trade_guard(entry: dict, counts: dict | None = None) -> dict:
    """Warning panel data for the latest verdict on one token.

    Plain wording, no ambiguity. FAIL says do not buy. WARN says
    read the findings first. PASS says no trap-class flags were
    found and that this is not a safety guarantee. The swap link
    is a plain Jupiter link for the mint. Verdict never executes
    a transaction and never connects a wallet.
    """
    verdict = str(entry.get("verdict") or "unknown").lower()
    counts = counts or {}
    fails = counts.get("fail")
    warns = counts.get("warn")
    unknowns = counts.get("unknown")
    detail = ""
    if isinstance(fails, int) and isinstance(warns, int) \
            and isinstance(unknowns, int):
        detail = (f" Latest check: {fails} failed, {warns} warnings, "
                  f"{unknowns} could not be checked.")
    if verdict == "fail":
        level = "fail"
        headline = "Pre-trade guard: high risk. Do not buy this token."
        body = ("The latest Verdict check failed at least one "
                "trap-class rule." + detail +
                " Read the failed rules below before doing anything.")
    elif verdict == "warn":
        level = "warn"
        headline = "Pre-trade guard: be careful."
        body = ("No trap-class rule failed, but the latest check "
                "raised warnings or could not check everything."
                + detail +
                " Read the findings below before you swap.")
    elif verdict == "pass":
        level = "pass"
        headline = "Pre-trade guard: no trap-class flags found."
        body = ("The latest check found no trap-class flags." + detail +
                " A pass is not a safety guarantee and not financial "
                "advice. The price can still fall to zero.")
    else:
        level = "unknown"
        headline = "Pre-trade guard: not enough data."
        body = ("Verdict could not check enough rules to judge this "
                "token." + detail +
                " Treat an unknown token as high risk.")
    mint = _addr(entry.get("token"))
    return {
        "level": level,
        "headline": headline,
        "body": body,
        "swap_url": (f"https://jup.ag/swap/SOL-{mint}" if mint else None),
        "swap_label": "Open Jupiter swap",
        "note": ("Verdict does not execute transactions and never "
                 "connects your wallet. The link only opens Jupiter."),
    }
