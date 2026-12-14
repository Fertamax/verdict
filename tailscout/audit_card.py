"""Compact audit card for one check result.

The card is a readout only. It never feeds the verdict and it
invents nothing: every figure comes from the same entry the
31 rules judged, and a figure the check could not read shows
unknown wording with the reason in plain words.

Sniped share is the launch-window bundle share from the
existing launch reconstruction (pumpdata launch record for
pump.fun, RPC window rebuild for other launchpads). When no
launch record exists, or the record is still settling, the
card says so instead of guessing a number.

PASS wording stays "no trap class flags found". It is never
called safe. Copy text uses simple punctuation only, so it
pastes cleanly into Telegram.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .citations import source_links

LIVE_URL = "https://verdict-watch.pages.dev"

_LINK_ORDER = (
    ("dexscreener", "DexScreener"),
    ("geckoterminal", "GeckoTerminal"),
    ("rugcheck", "RugCheck"),
    ("solscan", "Solscan"),
    ("jupiter", "Jupiter"),
)


def _num(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and abs(out) != float("inf") else None


def _fmt_usd(value) -> str:
    n = _num(value)
    if n is None:
        return "unknown"
    if n != 0 and abs(n) < 0.01:
        return "$" + f"{n:.8f}".rstrip("0").rstrip(".")
    if abs(n) >= 1_000_000:
        return f"${n / 1_000_000:.2f}M"
    if abs(n) >= 10_000:
        return f"${n / 1_000:.1f}K"
    return "$" + f"{n:,.2f}"


def _fmt_pct(value) -> str:
    n = _num(value)
    return "unknown" if n is None else f"{n:.1f}%"


def _fmt_count(value) -> str:
    n = _num(value)
    return "unknown" if n is None else f"{int(n):,}"


def _fmt_age(pool_created_at, now: datetime | None) -> str:
    """Pool age in plain words. The pool record is what the
    check actually read, so the label says pool, not token."""
    if not isinstance(pool_created_at, str) or not pool_created_at:
        return "unknown"
    try:
        created = datetime.fromisoformat(
            pool_created_at.replace("Z", "+00:00"))
    except ValueError:
        return "unknown"
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    ref = now or datetime.now(timezone.utc)
    seconds = (ref - created).total_seconds()
    if seconds < 0:
        return "unknown"
    minutes = seconds / 60
    if minutes < 60:
        return f"{max(1, int(minutes))} min"
    hours = minutes / 60
    if hours < 24:
        return f"{hours:.1f} hours"
    days = hours / 24
    if days < 365:
        whole = int(round(days))
        return f"{whole} day" if whole == 1 else f"{whole} days"
    return f"{days / 365:.1f} years"


def _trunc(addr) -> str:
    if isinstance(addr, str) and len(addr) > 9:
        return addr[:4] + "..." + addr[-4:]
    return addr if isinstance(addr, str) and addr else "unknown"


def _sniped(launch: dict) -> tuple[str, str | None]:
    """Sniped share at launch, or honest unknown wording."""
    if launch.get("settling"):
        return ("unknown",
                "launch record still settling, figure not final")
    share = _num(launch.get("bundle_supply_share_pct"))
    if share is None:
        return ("unknown", "no launch window record for this token")
    buyers = launch.get("bundle_buyers_first_10s")
    note = None
    if isinstance(buyers, (int, float)) and not isinstance(buyers, bool):
        note = f"{int(buyers)} buyers in the first 10 seconds"
    return (f"{share:.1f}%", note)


def _dev_balance(launch: dict) -> tuple[str, str | None]:
    pct = _num(launch.get("dev_current_pct"))
    if pct is None:
        return ("unknown", "dev wallet balance could not be read")
    return (f"{pct:.2f}%", None)


def _top_warnings(entry: dict, limit: int = 3) -> list[str]:
    """At most three plain warnings, worst first.

    Critical fails lead, then softer fails, then warnings.
    Each line is the rule name in plain words plus the first
    sentence of its reason, so nothing new is claimed.
    """
    crit = set(entry.get("critical_fails") or [])
    ranked = []
    for r in entry.get("rules") or []:
        status = str(r.get("status") or "")
        rule = str(r.get("rule") or "")
        if status == "fail" and rule in crit:
            rank = 0
        elif status == "fail":
            rank = 1
        elif status == "warn":
            rank = 2
        else:
            continue
        ranked.append((rank, r))
    ranked.sort(key=lambda item: item[0])
    out = []
    for _, r in ranked[:limit]:
        name = str(r.get("rule") or "rule").replace("_", " ")
        reason = str(r.get("reason") or "").strip()
        first = reason.split(". ")[0].strip()
        if first and not first.endswith("."):
            first += "."
        line = f"{name}: {first}" if first else name
        if len(line) > 180:
            line = line[:177].rstrip() + "..."
        out.append(line)
    return out


def audit_card(entry: dict, counts: dict | None = None,
               now: datetime | None = None) -> dict:
    """Compact card data plus Telegram-ready copy text."""
    entry = entry or {}
    counts = counts or {}
    rc = entry.get("rugcheck") or {}
    holders = entry.get("holders") or {}
    jupiter = entry.get("jupiter") or {}
    launch = entry.get("launch") or {}
    verdict = str(entry.get("verdict") or "unknown").lower()
    symbol = (entry.get("symbol") or entry.get("pool_name")
              or "Token")
    mint = entry.get("token")
    volume = entry.get("volume_usd")
    volume_h24 = volume.get("h24") if isinstance(volume, dict) \
        else volume
    holder_total = (holders.get("total_holders")
                    or rc.get("total_holders")
                    or jupiter.get("holder_count"))
    sniped_value, sniped_note = _sniped(launch)
    dev_value, dev_note = _dev_balance(launch)

    figures = [
        {"label": "Liquidity",
         "value": _fmt_usd(entry.get("reserve_in_usd"))},
        {"label": "Volume 24h", "value": _fmt_usd(volume_h24)},
        {"label": "Holders", "value": _fmt_count(holder_total)},
        {"label": "Pool age",
         "value": _fmt_age(entry.get("pool_created_at"), now)},
        {"label": "Top-10 holders (ex-pool)",
         "value": _fmt_pct(rc.get("top10_ex_pool_pct"))},
        {"label": "Dev balance", "value": dev_value,
         "note": dev_note},
        {"label": "LP locked",
         "value": _fmt_pct(rc.get("lp_locked_pct"))},
        {"label": "Sniped at launch", "value": sniped_value,
         "note": sniped_note},
    ]
    warnings = _top_warnings(entry)
    pages = source_links(entry)
    links = [{"label": label, "url": pages[key]["url"]}
             for key, label in _LINK_ORDER if key in pages]

    if verdict == "pass":
        verdict_line = ("No trap class flags found. That is not "
                        "a safety guarantee.")
    elif verdict == "fail":
        verdict_line = ("At least one trap class rule failed. "
                        "Do not buy this token.")
    elif verdict == "warn":
        verdict_line = ("No trap class rule failed, but warnings "
                        "were raised. Read the findings first.")
    else:
        verdict_line = ("Not enough data for a clear verdict. "
                        "Treat this token as high risk.")

    counts_line = None
    if all(isinstance(counts.get(k), int)
           for k in ("pass", "warn", "fail", "unknown", "total")):
        counts_line = (
            f"{counts['pass']} pass, {counts['warn']} warn, "
            f"{counts['fail']} fail, {counts['unknown']} unknown "
            f"of {counts['total']} rules.")

    lines = [
        f"{symbol} verdict: {verdict.upper()}",
        f"Mint: {mint or 'unknown'}",
        f"Price: {_fmt_usd(entry.get('price_usd'))}",
    ]
    for i in range(0, len(figures), 2):
        pair = figures[i:i + 2]
        lines.append(" | ".join(
            f"{f['label']}: {f['value']}" for f in pair))
    if warnings:
        lines.append("Top warnings:")
        lines.extend(f"- {w}" for w in warnings)
    lines.append(verdict_line)
    if counts_line:
        lines.append(counts_line)
    lines.append(f"Checked with Verdict: {LIVE_URL}")
    lines.append("Data provided by CoinGecko")

    return {
        "symbol": symbol,
        "mint": mint,
        "mint_short": _trunc(mint),
        "verdict": verdict,
        "price": _fmt_usd(entry.get("price_usd")),
        "figures": figures,
        "warnings": warnings,
        "verdict_line": verdict_line,
        "counts_line": counts_line,
        "links": links,
        "copy_text": "\n".join(lines),
    }
