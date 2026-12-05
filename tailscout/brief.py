"""Daily brief formatter (stdlib only).

Takes scout verdict entries and produces (a) a markdown brief and
(b) a chat-ready plain-text summary: pass/warn/fail counts, top
survivors with one-line reasons, failures with reasons. Footer carries
data attribution and a UTC timestamp. Figures are never invented,
reasons come verbatim from the rule results.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .memo import ATTRIBUTION, proof_hash
from .rules import RULE_NOTES

_ORDER = {"pass": 0, "warn": 1, "fail": 2}


def _label(entry: dict) -> str:
    return entry.get("symbol") or entry.get("pool_name") or str(entry.get("token") or "?")[:8]


def _type_word(entry: dict) -> str:
    """One-word token type next to the symbol (context, not risk)."""
    tt = entry.get("token_type")
    if isinstance(tt, dict) and tt.get("short"):
        return str(tt["short"])
    return ""


def _first_reason(entry: dict, statuses: tuple[str, ...]) -> str:
    """First matching reason, in the priority order given by `statuses`.

    Keeps the short form: the plain-English note is appended only for
    warn/fail rules, where a lay reader most needs the explanation.
    """
    rules = entry.get("rules") or []
    for wanted in statuses:
        for r in rules:
            if r.get("status") == wanted:
                text = f"{r.get('rule')}: {r.get('reason')}"
                if wanted in ("warn", "fail"):
                    note = r.get("note") or RULE_NOTES.get(r.get("rule"), "")
                    if note:
                        text += f" {note}"
                return text
    return "no rule detail"


def _counts(results: list[dict]) -> dict:
    return {
        "pass": sum(1 for r in results if r.get("verdict") == "pass"),
        "warn": sum(1 for r in results if r.get("verdict") == "warn"),
        "fail": sum(1 for r in results if r.get("verdict") == "fail"),
        "total": len(results),
    }


def _sorted(results: list[dict]) -> list[dict]:
    return sorted(results, key=lambda r: _ORDER.get(r.get("verdict"), 3))


def build_brief(results: list[dict], now: datetime | None = None,
                source: str = "scout") -> tuple[str, str]:
    """Return (markdown, plain_text) briefs for a list of verdict entries."""
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    c = _counts(results)
    ordered = _sorted(results)
    survivors = [r for r in ordered if r.get("verdict") in ("pass", "warn")]
    failures = [r for r in ordered if r.get("verdict") == "fail"]

    md = [
        f"# Verdict daily brief: {now.strftime('%Y-%m-%d')}",
        "",
        f"Source: {source}, generated {stamp}",
        "",
        f"**Evaluated {c['total']}: {c['pass']} pass, {c['warn']} warn, {c['fail']} fail.**",
        "",
        "## Survivors (pass / warn)",
        "",
    ]
    if survivors:
        for r in survivors:
            tw = _type_word(r)
            md.append(f"- **{_label(r)}** [{r.get('verdict')}"
                      + (f" · {tw}" if tw else "") + "]: "
                      f"{_first_reason(r, ('warn', 'unknown', 'pass'))}")
    else:
        md.append("- none")
    md += ["", "## Dropped (fail)", ""]
    if failures:
        for r in failures:
            tw = _type_word(r)
            md.append(f"- **{_label(r)}**"
                      + (f" [{tw}]" if tw else "")
                      + f": {_first_reason(r, ('fail',))}")
    else:
        md.append("- none")
    md += ["", f"_{ATTRIBUTION}. Generated {stamp}._", ""]
    md.append(f"Proof hash (SHA-256, hash ready to anchor): `{proof_hash(chr(10).join(md))}`")
    md.append("")

    txt = [
        f"Verdict brief {now.strftime('%Y-%m-%d')} ({source})",
        f"Evaluated {c['total']}: {c['pass']} pass, {c['warn']} warn, {c['fail']} fail.",
        "",
        "Survivors:",
    ]
    if survivors:
        for r in survivors:
            tw = _type_word(r)
            txt.append(f"- {_label(r)} [{r.get('verdict')}"
                       + (f" · {tw}" if tw else "") + "]: "
                       f"{_first_reason(r, ('warn', 'unknown', 'pass'))}")
    else:
        txt.append("- none")
    txt += ["", "Dropped:"]
    if failures:
        for r in failures:
            tw = _type_word(r)
            txt.append(f"- {_label(r)}"
                       + (f" [{tw}]" if tw else "")
                       + f": {_first_reason(r, ('fail',))}")
    else:
        txt.append("- none")
    txt += ["", f"{ATTRIBUTION}. {stamp}.", ""]
    txt.append(f"Proof hash (SHA-256, hash ready to anchor): {proof_hash(chr(10).join(txt))}")
    txt.append("")
    return "\n".join(md), "\n".join(txt)


def write_brief(results: list[dict], out_dir: str | Path,
                now: datetime | None = None, source: str = "scout") -> tuple[Path, Path]:
    """Write brief.md + brief.txt into out_dir. Returns both paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    md, txt = build_brief(results, now=now, source=source)
    md_path = out / "brief.md"
    txt_path = out / "brief.txt"
    md_path.write_text(md, encoding="utf-8")
    txt_path.write_text(txt, encoding="utf-8")
    return md_path, txt_path
