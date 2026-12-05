"""Token-type classification (context panel, never a risk input).

Answers "what does this token look like" next to the verdict:
project signals, meme, community token, stablecoin, too new, or
unclear. Design: token-type-research-2026-12-05.md (live-tested
on a labeled sample). HARD RULE: the classification is computed
after rules.evaluate() and is never passed into it; a token type
must not move a PASS/WARN/FAIL in either direction. A test pins
this (tests/test_token_type.py).

Method (transparent points, PROPOSAL weights from the research
doc): vendor judgments carry the weight (Jupiter tags, CoinGecko
categories, +3), creator-written description keywords and
on-chain priors are weak (+1, community phrases +2), a website
scores zero (the QRL impostor copied one verbatim). A label
needs at least 2 points and a margin of 2 over the runner-up,
otherwise "Unclear". Every point is listed with its source.

Wording discipline: "looks like" / "signals found", never "is a
real project" and never "is legitimate". Standing line on every
surface: "Token type is not a safety signal."
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

# Labels (exact strings shown in web, memo, and API).
PROJECT = "Project signals found"
MEME = "Looks like a meme token"
COMMUNITY = "Community token signals"
STABLECOIN = "Stablecoin"
TOO_NEW = "Too new to classify"
UNCLEAR = "Unclear"

SHORT = {
    PROJECT: "project",
    MEME: "meme",
    COMMUNITY: "community",
    STABLECOIN: "stablecoin",
    TOO_NEW: "new",
    UNCLEAR: "unclear",
}

STANDING_LINE = "Token type is not a safety signal."
EXPLAINER = (
    "Token type describes what a token looks like, not whether "
    "it is safe. A meme can be honest and a project token can "
    "still trap you. The 29 rules decide the verdict; the type "
    "is context only and never changes it.")

# CoinGecko category substrings (lowercase) that count as project
# categories. Published list from the research doc (DEX, DeFi,
# Oracle, Infrastructure, Gaming, AI) plus direct synonyms.
_PROJECT_CATEGORY_WORDS = (
    "decentralized exchange", "decentralized finance", "defi",
    "oracle", "infrastructure", "gaming", "artificial intelligence",
    "automated market maker", "perpetuals", "lending",
    "liquid staking", "restaking", "yield farming",
    "exchange-based tokens", "layer 1", "layer 2",
    "data availability", "privacy", "payment",
)

# Description keyword lists (creator-written text, weak signal).
_MEME_WORDS = ("memecoin", "meme coin", "meme token", "meme-driven",
               "meme", "dog-themed", "cat-themed")
_PROJECT_WORDS = ("protocol", "exchange", "oracle", "platform",
                  "market maker", "liquidity provider",
                  "infrastructure", "payments network")
_COMMUNITY_WORDS = ("community takeover", "community-owned",
                    "community owned", "community-driven",
                    "community driven", "community-run",
                    "community run", "cto")

# PROPOSAL thresholds for the "too new" gate (research doc:
# "default for launchpad tokens under a proposed age and holder
# threshold"). A token with no vendor type signal at all and
# under either line is too new to classify, whatever its copied
# description claims.
TOO_NEW_AGE_HOURS = 24.0
TOO_NEW_HOLDERS = 100
OLD_POOL_DAYS = 180.0
MIN_POINTS = 2
MIN_MARGIN = 2


def pool_age_hours(pool_created_at, now: datetime | None = None
                   ) -> float | None:
    """Hours since pool creation from an ISO timestamp, or None."""
    if not isinstance(pool_created_at, str) or not pool_created_at:
        return None
    try:
        created = datetime.fromisoformat(
            pool_created_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return max(0.0, (now - created).total_seconds() / 3600.0)


def _count_words(text: str, words: tuple[str, ...]) -> list[str]:
    """Published keywords found in text (word-boundary, lowercase)."""
    found = []
    for w in words:
        if re.search(r"\b" + re.escape(w) + r"\b", text):
            found.append(w)
    return found


def classify(*, jupiter_tags=None, cg_categories=None, description=None,
             launchpad=None, pool_age_h=None, holder_count=None,
             has_website=None) -> dict:
    """Classify one token from already-fetched data (pure).

    Inputs are the raw signals; anything missing stays absent
    (never invented). Returns a JSON-ready dict: label, short
    word, per-side scores, the signal list (each with points and
    source), a one-line reason, and the standing line. This
    function has no access to the risk verdict by design.
    """
    tags = [str(t).lower() for t in jupiter_tags
            if isinstance(t, str) and t] if isinstance(
                jupiter_tags, (list, tuple)) else []
    cats = [str(c) for c in cg_categories
            if isinstance(c, str) and c] if isinstance(
                cg_categories, (list, tuple)) else []
    desc = description.lower() if isinstance(description, str) else ""

    signals: list[dict] = []

    def add(signal: str, side: str, points: int, source: str) -> None:
        signals.append({"signal": signal, "side": side,
                        "points": points, "source": source})

    scores = {"project": 0, "meme": 0, "community": 0}

    # --- vendor tags (Jupiter's judgment, republished as such) --
    stable = False
    if "stable" in tags:
        stable = True
        add("Jupiter tag: stable", "stablecoin", 0, "Jupiter tag")
    if "meme" in tags:
        scores["meme"] += 3
        add("Jupiter tag: meme", "meme", 3, "Jupiter tag")
    if "defi" in tags:
        scores["project"] += 3
        add("Jupiter tag: defi", "project", 3, "Jupiter tag")
    if "community" in tags:
        scores["community"] += 1
        add("Jupiter tag: community (weak; appears on most "
            "established tokens)", "community", 1, "Jupiter tag")

    # --- CoinGecko listing categories ---------------------------
    cat_lower = [c.lower() for c in cats]
    meme_cats = [c for c, cl in zip(cats, cat_lower) if "meme" in cl]
    if meme_cats:
        scores["meme"] += 3
        add("CoinGecko category: " + ", ".join(meme_cats[:3]),
            "meme", 3, "CoinGecko category")
    proj_cats = [c for c, cl in zip(cats, cat_lower)
                 if any(w in cl for w in _PROJECT_CATEGORY_WORDS)]
    if proj_cats:
        scores["project"] += 3
        add("CoinGecko category: " + ", ".join(proj_cats[:3]),
            "project", 3, "CoinGecko category")
    stable_cats = [c for c, cl in zip(cats, cat_lower)
                   if "stablecoin" in cl]
    if stable_cats:
        stable = True
        add("CoinGecko category: " + ", ".join(stable_cats[:2]),
            "stablecoin", 0, "CoinGecko category")

    # --- description keywords (creator-written, weak) -----------
    if desc:
        meme_hits = _count_words(desc, _MEME_WORDS)
        proj_hits = _count_words(desc, _PROJECT_WORDS)
        comm_hits = _count_words(desc, _COMMUNITY_WORDS)
        if len(meme_hits) > len(proj_hits):
            scores["meme"] += 1
            add("Description wording: " + ", ".join(meme_hits[:3])
                + " (creator-written text)", "meme", 1,
                "GeckoTerminal description")
        elif len(proj_hits) > len(meme_hits):
            scores["project"] += 1
            add("Description wording: " + ", ".join(proj_hits[:3])
                + " (creator-written text)", "project", 1,
                "GeckoTerminal description")
        if comm_hits:
            scores["community"] += 2
            add("Description claims community control: "
                + ", ".join(comm_hits[:2])
                + " (creator-written text)", "community", 2,
                "GeckoTerminal description")

    # --- on-chain priors -----------------------------------------
    if isinstance(launchpad, str) and launchpad:
        scores["meme"] += 1
        add(f"Born on launchpad {launchpad} (meme prior, not "
            "proof)", "meme", 1, "Jupiter launchpad field")
    if isinstance(pool_age_h, (int, float)) \
            and not isinstance(pool_age_h, bool) \
            and pool_age_h >= OLD_POOL_DAYS * 24:
        scores["project"] += 1
        add(f"Pool older than {int(OLD_POOL_DAYS)} days "
            "(project prior, not proof)", "project", 1, "pool age")

    # --- website: recorded, never scored --------------------------
    if has_website is True:
        add("Website listed (recorded, scores zero: a website "
            "can be copied or bought)", "none", 0,
            "GeckoTerminal token info")

    vendor_signal = ("meme" in tags or "defi" in tags or "stable" in tags
                     or bool(meme_cats) or bool(proj_cats)
                     or bool(stable_cats))
    young = (pool_age_h is None
             or (isinstance(pool_age_h, (int, float))
                 and pool_age_h < TOO_NEW_AGE_HOURS))
    few_holders = (holder_count is None
                   or (isinstance(holder_count, (int, float))
                       and holder_count < TOO_NEW_HOLDERS))

    if stable:
        label = STABLECOIN
        reason = ("A source tags this token as a stablecoin. "
                  "That describes its peg claim, not its safety.")
    elif not vendor_signal and young and few_holders:
        label = TOO_NEW
        reason = ("No source has categorized this token yet and "
                  "it is still very young or thinly held, so any "
                  "type label would be a guess.")
    else:
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        top_side, top_pts = ranked[0]
        runner_pts = ranked[1][1]
        if top_pts >= MIN_POINTS and top_pts - runner_pts >= MIN_MARGIN:
            label = {"project": PROJECT, "meme": MEME,
                     "community": COMMUNITY}[top_side]
            reason = (f"{label}: {top_pts} points of sourced "
                      f"signals vs {runner_pts} for the runner-up "
                      "(transparent points, PROPOSAL weights).")
        else:
            label = UNCLEAR
            reason = ("The sourced signals do not separate this "
                      "token into a type (needs 2+ points and a "
                      "2-point margin; PROPOSAL weights).")

    return {
        "label": label,
        "short": SHORT[label],
        "scores": scores,
        "signals": signals,
        "reason": reason,
        "note": STANDING_LINE,
        "explainer": EXPLAINER,
    }


def classify_entry_inputs(*, info: dict | None, jupiter=None,
                          cg_categories=None, pool_created_at=None,
                          now: datetime | None = None) -> dict:
    """Build classify() inputs from fetched objects (wiring helper).

    `info` = GeckoTerminal token-info attributes; `jupiter` =
    JupiterToken or dict with tags/launchpad/holder_count.
    Holder count prefers the token-info holders count, then
    Jupiter's. Missing stays missing.
    """
    info = info or {}
    if isinstance(jupiter, dict):
        tags = jupiter.get("tags")
        launchpad = jupiter.get("launchpad")
        jup_holders = jupiter.get("holder_count")
    else:
        tags = getattr(jupiter, "tags", None)
        launchpad = getattr(jupiter, "launchpad", None)
        jup_holders = getattr(jupiter, "holder_count", None)
    holders = None
    holders_block = info.get("holders")
    if isinstance(holders_block, dict):
        count = holders_block.get("count")
        if isinstance(count, (int, float)) and not isinstance(count, bool):
            holders = int(count)
    if holders is None and isinstance(jup_holders, (int, float)) \
            and not isinstance(jup_holders, bool):
        holders = int(jup_holders)
    websites = info.get("websites")
    has_website = (isinstance(websites, list) and len(websites) > 0)
    return classify(
        jupiter_tags=tags,
        cg_categories=cg_categories,
        description=info.get("description"),
        launchpad=launchpad,
        pool_age_h=pool_age_hours(pool_created_at, now),
        holder_count=holders,
        has_website=has_website)
