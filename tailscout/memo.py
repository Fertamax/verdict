"""Due-diligence memo generator (markdown, stdlib only).

Turns one scout verdict entry (see scout.py output) into a short memo.
Every figure carries its source label (CoinGecko / GeckoTerminal /
RugCheck / Solana RPC). Missing data is printed as "unknown", never
invented.

Honest caveats baked in:
- pump.fun bonding curve: stage comes from the on-chain BondingCurve
  `complete` flag (Solana RPC, tailscout.pumpfun_client). On-curve,
  RugCheck counts curve liquidity as locked, so LP = 100% is
  uninformative pre-migration, and ex-pool top-10 can understate
  concentration while most supply sits on the curve (the curve
  account is excluded as an AMM account). When the RPC stage is
  unavailable, the old LP>=99.9% + age<48h heuristic is used and
  labeled as heuristic only.
- Any rule with status "unknown" is listed as an open gap.
- A pass means no trap-class flags found; it is not a safety guarantee.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib

from .holders_client import truncate_address
from .rules import RULE_NOTES

def proof_hash(text: str) -> str:
    """SHA-256 hex digest of a memo or brief body.

    The hash covers the document without its own hash line, so anyone
    holding the same document can recompute it. It is ready to anchor
    on Solana through the memo program, but Verdict does not send that
    transaction itself.
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


ATTRIBUTION = ("Data provided by CoinGecko / GeckoTerminal; "
               "LP-lock and holder data by RugCheck; "
               "bonding-curve stage and mint extensions by Solana RPC; "
               "creator history by pumpdata.fun / Solana RPC")

# Which scout "sources" key labels each rule's figures.
_RULE_SOURCE = {
    "mint_authority": "token_info",
    "freeze_authority": "token_info",
    "top10_holders": "top10",
    "dev_holding": "token_info",
    "liquidity": "pools",
    "pool_age": "pools",
    "buy_sell_ratio": "pools",
    "lp_locked": "lp_locked",
    "token2022_extensions": "token2022",
    "lp_lock_quality": "lp_lock_quality",
    "insider_network": "insider",
    "mutable_metadata": "metadata",
    "wash_proxy": "wash",
    "single_sided_pool": "single_sided",
    "lp_lock_permissions": "lock_permissions",
    "pool_provenance": "provenance",
    "token2022_latent_authority": "latent_authority",
    "creator_history": "creator",
    "dev_already_sold": "dev_sold",
    "bundle_still_held": "launch_bundle",
    "wash_churn": "wash_churn",
}

_SOURCE_LABEL = {
    "coingecko": "CoinGecko",
    "geckoterminal": "GeckoTerminal",
    "geckoterminal-public": "GeckoTerminal (public)",
    "rugcheck": "RugCheck",
    "rugcheck-ex-pool": "RugCheck (ex-pool)",
    "rugcheck-lockers": "RugCheck (lockers)",
    "rugcheck-markets": "RugCheck (markets)",
    "rugcheck-insiders": "RugCheck (insider networks)",
    "rugcheck-tokenmeta": "RugCheck (token metadata)",
    "solana-rpc-pumpfun": "Solana RPC (pump.fun BondingCurve)",
    "solana-rpc-mint": "Solana RPC (mint account)",
    "solana-rpc-payer": "Solana RPC (creation-tx payer)",
    "pumpdata-launch": "pumpdata.fun (launch record)",
    "pumpdata-launch+solana-rpc-balance":
        "pumpdata.fun (launch record) + Solana RPC (payer balance)",
    "pumpdata-deployer": "pumpdata.fun (deployer record)",
    "solana-rpc-payer+pumpdata-deployer":
        "Solana RPC (creation-tx payer) + pumpdata.fun (deployer record)",
    "solana-rpc-launch-window":
        "Solana RPC (launch window rebuilt from creation tx)",
    "geckoterminal-trades": "GeckoTerminal (sampled trades)",
    "rugcheck-creator": "RugCheck (creator field)",
    "solana-rpc": "Solana RPC (largest accounts)",
    "unavailable": "unavailable",
}

_STAGE_LABEL = {
    "on_curve": "on curve (complete=false)",
    "graduated": "graduated (complete=true)",
    "not_pumpfun": "not a pump.fun token (no BondingCurve account)",
    "unknown": "unknown",
}


def _f(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fmt_usd(value) -> str:
    v = _f(value)
    if v is None:
        return "unknown"
    if 0 < abs(v) < 0.01:  # memecoin prices: keep significant digits
        return f"${v:.8f}".rstrip("0")
    return f"${v:,.2f}"


def _fmt_pct(value) -> str:
    v = _f(value)
    return "unknown" if v is None else f"{v:.1f}%"


def _source_label(sources: dict, key: str) -> str:
    raw = (sources or {}).get(key)
    if raw is None:
        return "unknown"
    return _SOURCE_LABEL.get(str(raw), str(raw))


def _pool_age_h(entry: dict, now: datetime) -> float | None:
    raw = entry.get("pool_created_at")
    if not raw:
        return None
    try:
        created = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (now - created).total_seconds() / 3600


def _caveats(entry: dict, now: datetime) -> list[str]:
    out: list[str] = []
    rc = entry.get("rugcheck") or {}
    lp = _f(rc.get("lp_locked_pct"))
    age_h = _pool_age_h(entry, now)
    # pump.fun bonding curve: ground truth from the BondingCurve
    # `complete` flag when the RPC stage is known; LP>=99.9% + age<48h
    # heuristic only as a labeled fallback.
    stage = entry.get("curve_stage")
    if stage == "on_curve":
        out.append(
            "Token is still on the pump.fun bonding curve (BondingCurve "
            "complete=false via Solana RPC): there is no AMM pool yet, "
            "so an LP-lock figure near 100% reflects the curve itself, "
            "not locked LP. The LP figure is uninformative until "
            "migration.")
    elif stage in (None, "unknown"):
        if lp is not None and lp >= 99.9 and age_h is not None and age_h < 48:
            out.append(
                "Heuristic only (bonding-curve stage unverified, Solana "
                "RPC unavailable or not checked): LP locked reads 100% "
                "on a pool younger than 48h, consistent with a pump.fun "
                "bonding curve, which RugCheck counts as locked. The LP "
                "figure is uninformative until migration.")
    ex = _f(rc.get("top10_ex_pool_pct"))
    raw = _f(rc.get("top10_raw_pct"))
    if ex is not None and raw is not None and raw - ex > 30:
        out.append(
            f"Ex-pool top-10 ({ex:.1f}%) is far below the raw figure "
            f"({raw:.1f}%): most supply sits in excluded pool/curve "
            "accounts, so holder concentration may be understated.")
    unknowns = [r["rule"] for r in entry.get("rules") or []
                if r.get("status") == "unknown"]
    if unknowns:
        out.append("Open gaps (unknown, not passed): " + ", ".join(unknowns) + ".")
    if entry.get("rugcheck_error"):
        out.append(f"RugCheck fetch failed: {entry['rugcheck_error']}.")
    if entry.get("pumpfun_error"):
        out.append(f"BondingCurve RPC fetch failed: {entry['pumpfun_error']}.")
    if entry.get("mint_error"):
        out.append(f"Mint-account RPC fetch failed: {entry['mint_error']}.")
    if entry.get("creator_error"):
        out.append(f"Creator-history fetch failed: {entry['creator_error']}.")
    if entry.get("launch_error"):
        out.append(f"Launch-bundle fetch failed: {entry['launch_error']}.")
    if entry.get("trades_error"):
        out.append(f"Sampled-trades fetch failed: {entry['trades_error']}.")
    out.append(
        "Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, "
        "90-day lock line, insider 10/30% bands, 25% soon-unlock "
        "materiality, 0.1% near-single-sided line, 50% lock-cliff line, "
        "dev-exit 90/50% lines, bundle 10% line, sampled-churn 35/65% "
        "lines) are Verdict proposals, not sourced constants.")
    if entry.get("info_error"):
        out.append(f"Token info fetch failed: {entry['info_error']}.")
    out.append(
        "A pass means no trap-class flags were found within the "
        "published budget (at most 2 soft fails, 4 warnings, 3 "
        "counted unknowns; PROPOSAL). It is not a safety "
        "guarantee and not financial advice.")
    return out


def _holders_lines(entry: dict, sources: dict) -> list[str]:
    """Top-holders summary section (top 5 + concentration line)."""
    lines = ["## Top holders", ""]
    data = entry.get("holders") or {}
    holders = data.get("holders") or []
    src = _source_label(sources, "holders")
    if not holders:
        lines += [
            "Holder list unavailable (no source returned holder data).",
            "",
        ]
        return lines
    lines += [
        "Who holds this token. Big holders can move the price. "
        "Addresses are truncated; the full addresses are public "
        "on-chain data. Labels come from the source's own tags; "
        "unlabeled holders are not identified.",
        "",
        "| Rank | Holder | Share | Label |",
        "|---|---|---|---|",
    ]
    for h in holders[:5]:
        who = truncate_address(h.get("owner") or h.get("address"))
        label = h.get("label") or ""
        if h.get("insider") is True:
            label = (label + " · " if label else "") + "Insider (RugCheck)"
        lines.append(
            f"| {h.get('rank', '?')} | `{who}` | "
            f"{_fmt_pct(h.get('pct'))} | {label} |")
    top5 = _f(data.get("top5_pct"))
    conc = ("unknown" if top5 is None else
            f"Top 5 listed holders control {top5:.1f}% of supply "
            "(includes pool/LP accounts where labeled)")
    rc = entry.get("rugcheck") or {}
    ex10 = _f(rc.get("top10_ex_pool_pct"))
    if ex10 is not None:
        conc += f"; top-10 ex-pool {ex10:.1f}%"
    total = data.get("total_holders")
    if isinstance(total, (int, float)) and total:
        conc += f"; {int(total):,} holders in total"
    lines += ["", f"{conc}. Source: {src}.", ""]
    cohorts = data.get("top10_cohorts")
    if isinstance(cohorts, dict) and cohorts:
        names = {"pool_lp": "pool/LP", "locker": "locker",
                 "burn": "burn", "exchange": "exchange-tagged",
                 "creator": "creator", "other_labeled": "other labeled",
                 "unlabeled": "unlabeled"}
        parts = [f"{names.get(k, k)} {v:.1f}%"
                 for k, v in sorted(cohorts.items(),
                                    key=lambda kv: -kv[1])]
        ex = _f(data.get("top10_ex_infra_pct"))
        ex_txt = (f" Top-10 share outside labeled infrastructure "
                  f"(pool/locker/burn/exchange): {ex:.1f}%."
                  if ex is not None else "")
        if set(cohorts) == {"unlabeled"}:
            ex_txt += (" All top-10 wallets are unlabeled in free "
                       "data, which cannot separate exchange "
                       "custody from individual holders; the "
                       "top-10 rule is soft for this reason.")
        lines += [
            "Top-10 split by labeled cohort (labels from RugCheck "
            "knownAccounts only; unlabeled holders are not "
            "identified): " + ", ".join(parts) + "." + ex_txt,
            "",
        ]
    return lines


def _token_type_lines(entry: dict) -> list[str]:
    """Token-type context section (never feeds the verdict)."""
    lines = ["## Token type", ""]
    tt = entry.get("token_type")
    if isinstance(tt, dict) and tt.get("status") == "loading":
        lines += [
            "Token type loads after the verdict in the web app. "
            "It is context only and never part of the verdict.",
            "",
        ]
        return lines
    if not isinstance(tt, dict) or not tt.get("label"):
        lines += [
            "Token type unavailable (not computed for this check).",
            "",
        ]
        return lines
    lines += [
        f"**{tt.get('label')}**",
        "",
        str(tt.get("reason") or ""),
        "",
    ]
    signals = tt.get("signals") or []
    if signals:
        lines.append("Signals (transparent points, PROPOSAL weights):")
        lines.append("")
        for s in signals:
            pts = s.get("points")
            pts_txt = f" (+{pts})" if isinstance(pts, int) and pts else ""
            lines.append(
                f"- {s.get('signal', '')}{pts_txt} "
                f"[{s.get('source', 'unknown source')}]")
        lines.append("")
    else:
        lines += ["No type signals fired from the fetched sources.", ""]
    lines += [
        str(tt.get("note") or "Token type is not a safety signal."),
        str(tt.get("explainer") or ""),
        "",
    ]
    return lines


def _exit_depth_lines(entry: dict) -> list[str]:
    """Exit-depth readout section (display only, never a rule)."""
    lines = ["## Exit depth", ""]
    ed = entry.get("exit_depth")
    if isinstance(ed, dict) and ed.get("status") == "loading":
        lines += [
            "Exit depth loads after the verdict in the web app. "
            "It is a readout only and never feeds the verdict.",
            "",
        ]
        return lines
    if not isinstance(ed, dict) or not ed.get("tiers"):
        lines += [
            "Exit depth unavailable (not computed for this check).",
            "",
        ]
        return lines
    lines += [
        "What a Jupiter sell quote returns for three fixed sizes "
        "into USDC. A quote is a route probe, not a simulated "
        "transfer: a transfer hook or freeze authority could "
        "still block a real sale. This readout never feeds the "
        "verdict.",
        "",
        "| Sell size | Expected back | Price impact |",
        "|---|---|---|",
    ]
    for t in ed["tiers"]:
        out = _fmt_usd(t.get("out_usd"))
        impact = _fmt_pct(t.get("price_impact_pct"))
        usd_txt = (f"${t.get('usd'):,}"
                   if isinstance(t.get("usd"), (int, float))
                   else "unknown")
        lines.append(
            f"| {usd_txt} | {out} | {impact} |")
    safe = ed.get("max_safe_exit_usd")
    lines += [
        "",
        ("Largest quoted sell with price impact at or under 5% "
         f"(PROPOSAL line): ${safe:,.0f}." if isinstance(safe, (int, float))
         else "No quoted tier stayed at or under 5% price impact "
              "(PROPOSAL line), or no quote returned."),
        "",
        str(ed.get("note") or ""),
        "",
        "Source: Jupiter (swap quote).",
        "",
    ]
    return lines


def render_memo(entry: dict, now: datetime | None = None) -> str:
    """Markdown memo for one scout verdict entry."""
    now = now or datetime.now(timezone.utc)
    sources = entry.get("sources") or {}
    rc = entry.get("rugcheck") or {}
    symbol = entry.get("symbol") or entry.get("pool_name") or "?"
    age_h = _pool_age_h(entry, now)
    age_txt = "unknown" if age_h is None else f"{age_h:.1f}h"

    mint = entry.get("mint") or {}
    program = mint.get("program")
    exts = mint.get("extensions") or []
    program_txt = ("unknown" if not program else
                   program + (f" ({', '.join(exts)})" if exts else ""))
    mutable = rc.get("metadata_mutable")
    mutable_txt = ("unknown" if not isinstance(mutable, bool)
                   else ("mutable" if mutable else "immutable"))

    creator = entry.get("creator") or {}
    prior = creator.get("prior_launches")
    payer = creator.get("payer_wallet")
    payer_short = (f"{payer[:4]}…{payer[-4:]}"
                   if isinstance(payer, str) and len(payer) > 9 else payer)
    if isinstance(prior, (int, float)) and not isinstance(prior, bool):
        creator_txt = f"{int(prior)} prior launches (payer {payer_short or 'unknown'})"
    else:
        creator_txt = "unknown"
    if creator.get("prior_rug") is True:
        creator_txt += "; prior rug flagged (RugCheck creator history)"

    launch = entry.get("launch") or {}
    dev_initial = _f(launch.get("dev_initial_share_pct"))
    dev_current = _f(launch.get("dev_current_pct"))
    # RPC-reconstructed windows measure net received (buy or
    # retained allocation), not a recorded buy.
    if launch.get("launch_record_kind") == "rpc-window":
        dev_got_txt = (f"received {dev_initial:.1f}% in the launch "
                       f"window" if dev_initial is not None else "")
    else:
        dev_got_txt = (f"bought {dev_initial:.1f}% at launch"
                       if dev_initial is not None else "")
    if dev_initial is not None and dev_current is not None:
        dev_sold_txt = (f"{dev_got_txt}, "
                        f"holds {dev_current:.2f}% now")
    elif dev_initial is not None:
        dev_sold_txt = f"{dev_got_txt}, current unknown"
    else:
        dev_sold_txt = "unknown"
    hold_now = _f(launch.get("launching_hold_now_pct"))
    at_creation = _f(launch.get("bundle_supply_share_pct"))
    if hold_now is not None:
        bundle_txt = f"{hold_now:.1f}% still held"
        if at_creation is not None:
            bundle_txt += f" (took {at_creation:.1f}% at creation)"
    else:
        bundle_txt = "unknown"

    vol_raw = entry.get("volume_usd")
    vol_h24 = _f(vol_raw.get("h24")) if isinstance(vol_raw, dict) else _f(vol_raw)
    reserve_v = _f(entry.get("reserve_in_usd"))
    if vol_h24 is not None and reserve_v is not None and reserve_v > 0:
        turnover_txt = f"{vol_h24 / reserve_v:.1f}x"
    else:
        turnover_txt = "unknown"

    trades_entry = entry.get("trades") or {}
    rapid_pct = _f(trades_entry.get("rapid_share_pct"))
    if rapid_pct is not None:
        churn_txt = f"{rapid_pct:.1f}% rapid round trips (sampled)"
    else:
        churn_txt = "unknown"

    verdict_word = str(entry.get('verdict') or 'unknown').lower()
    crit = entry.get("critical_fails") or []
    if verdict_word == "pass":
        verdict_suffix = " (no trap-class flags found; not a safety guarantee)"
    elif verdict_word == "fail" and crit:
        names = ", ".join(str(c) for c in crit)
        verdict_suffix = f" (trap-class: {names})"
        if any(c in ("mint_authority", "freeze_authority") for c in crit):
            verdict_suffix = (
                " (trap-class: active mint/freeze authority; "
                "regulated issuers keep this by design, on an "
                "unknown token it is a classic rug pattern)")
    elif verdict_word == "warn" and entry.get("dev_exit_demoted"):
        verdict_suffix = (" (dev fully exited, token distributed "
                          "since; capped at warn)")
    else:
        verdict_suffix = ""

    lines = [
        f"# Verdict memo: {symbol}",
        "",
        f"- **Token (mint):** `{entry.get('token') or 'unknown'}`",
        f"- **Pool:** {entry.get('pool_name') or 'unknown'} "
        f"(`{entry.get('pool_address') or 'unknown'}`)",
        f"- **Verdict:** {verdict_word.upper()}" + verdict_suffix,
        f"- **Generated:** {now.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Key figures",
        "",
        "| Figure | Value | Source |",
        "|---|---|---|",
        f"| Liquidity (reserve) | {_fmt_usd(entry.get('reserve_in_usd'))} | {_source_label(sources, 'pools')} |",
        f"| Pool age | {age_txt} | {_source_label(sources, 'pools')} |",
        f"| Price (USD) | {_fmt_usd(entry.get('price_usd'))} | {_source_label(sources, 'pools')} |",
        f"| FDV | {_fmt_usd(entry.get('fdv_usd'))} | {_source_label(sources, 'pools')} |",
        f"| Volume 24h | {_fmt_usd((entry.get('volume_usd') or {}).get('h24') if isinstance(entry.get('volume_usd'), dict) else entry.get('volume_usd'))} | {_source_label(sources, 'pools')} |",
        f"| Volume/liquidity 24h | {turnover_txt} | {_source_label(sources, 'wash')} |",
        f"| Sampled wash churn | {churn_txt} | {_source_label(sources, 'wash_churn')} |",
        f"| LP locked | {_fmt_pct(rc.get('lp_locked_pct'))} | {_source_label(sources, 'lp_locked')} |",
        f"| LP burned | {_fmt_pct(rc.get('burned_pct'))} | {_source_label(sources, 'lp_lock_quality')} |",
        f"| Lock cliff share | {_fmt_pct(rc.get('cliff_share_pct'))} | {_source_label(sources, 'lock_permissions')} |",
        f"| Top-10 holders (ex-pool) | {_fmt_pct(rc.get('top10_ex_pool_pct'))} | {_source_label(sources, 'top10')} |",
        f"| Insider networks | {_fmt_pct(rc.get('insider_total_pct'))} | {_source_label(sources, 'insider')} |",
        f"| Token program | {program_txt} | {_source_label(sources, 'token2022')} |",
        f"| Metadata | {mutable_txt} | {_source_label(sources, 'metadata')} |",
        f"| Bonding curve stage | {_STAGE_LABEL.get(str(entry.get('curve_stage') or 'unknown'), 'unknown')} | {_source_label(sources, 'curve_stage')} |",
        f"| Creator prior launches | {creator_txt} | {_source_label(sources, 'creator')} |",
        f"| Dev launch buy vs now | {dev_sold_txt} | {_source_label(sources, 'dev_sold')} |",
        f"| Launch bundle still held | {bundle_txt} | {_source_label(sources, 'launch_bundle')} |",
        f"| GT score | {entry.get('gt_score') if entry.get('gt_score') is not None else 'unknown'} | {_source_label(sources, 'token_info')} |",
        "",
    ]
    lines += _holders_lines(entry, sources)
    lines += _token_type_lines(entry)
    lines += _exit_depth_lines(entry)
    lines += [
        "## Rule results",
        "",
        "| Rule | Status | Detail (figure + threshold) | What this means | Source |",
        "|---|---|---|---|---|",
    ]
    for r in entry.get("rules") or []:
        rule = r.get("rule", "?")
        src = _source_label(sources, _RULE_SOURCE.get(rule, ""))
        note = r.get("note") or RULE_NOTES.get(rule, "")
        lines.append(
            f"| {rule} | {r.get('status', 'unknown')} | {r.get('reason', '')} | {note} | {src} |")
    lines += ["", "## Caveats", ""]
    lines += [f"- {c}" for c in _caveats(entry, now)]
    lines += ["", f"_{ATTRIBUTION}._", ""]
    body = "\n".join(lines)
    lines.append(f"Proof hash (SHA-256, hash ready to anchor): `{proof_hash(body)}`")
    lines.append("")
    return "\n".join(lines)


def memo_filename(entry: dict) -> str:
    symbol = (entry.get("symbol") or "token").strip() or "token"
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in symbol)
    mint = str(entry.get("token") or "")[:8]
    return f"memo_{safe}_{mint}.md" if mint else f"memo_{safe}.md"
