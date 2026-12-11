"""Exit-liquidity simulation (readout only, stdlib only).

For the checked token, request Jupiter swap quotes selling three
fixed USD sizes into USDC and record the expected output and price
impact per tier. This is a readout, NOT a verdict rule: it never
feeds evaluate(), needs no re-calibration, and a quote failure
reads unknown instead of failing the check.

Why USDC, not SOL: the readout answers "what do I get back in
dollars", so the output leg is the USDC mint. The quote is a route
probe, not a simulated transfer: a transfer hook or freeze
authority could still block a real transaction, and the memo says
so. Slippage in the request is 100 bps, the same as the existing
sell-route probe.

max_safe_exit_usd is the largest tier whose price impact stays at
or under SAFE_IMPACT_PCT (5%, PROPOSAL). A tier with no route or
no quote reads unknown, never zero.
"""

from __future__ import annotations

USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDC_DECIMALS = 6
TIERS_USD = (500, 2_500, 10_000)
SAFE_IMPACT_PCT = 5.0
SOURCE = "jupiter-swap-quote"


def _f(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def token_amount_for_usd(usd: float, price_usd: float,
                         decimals: int) -> int | None:
    """Base units of the token worth `usd` at `price_usd`, or None."""
    if price_usd is None or price_usd <= 0:
        return None
    if not isinstance(decimals, int) or decimals < 0 or decimals > 18:
        return None
    try:
        return int(usd / price_usd * (10 ** decimals))
    except (TypeError, ValueError, OverflowError):
        return None


def compute_exit_depth(quote_fn, price_usd: float | None,
                       decimals: int | None) -> dict:
    """Build the exit-depth readout from a quote function.

    quote_fn(amount_base_units) returns a dict like
    {"routable": bool, "out_amount": str|None,
     "price_impact_pct": float|None, "error_code": str|None}
    or None on transport failure. Pure function: fully testable
    with a fake quote function, no network.
    """
    price = _f(price_usd)
    tiers = []
    max_safe = None
    if price is None or price <= 0:
        for usd in TIERS_USD:
            tiers.append({"usd": usd, "out_usd": None,
                          "price_impact_pct": None, "routable": None,
                          "status": "unknown"})
        return {
            "tiers": tiers,
            "max_safe_exit_usd": None,
            "status": "unknown",
            "note": ("Exit depth unknown: no live price for this "
                     "token, so no sell size can be quoted."),
            "source": SOURCE,
        }
    for usd in TIERS_USD:
        amount = token_amount_for_usd(usd, price, decimals or 0)
        if amount is None or amount <= 0:
            tiers.append({"usd": usd, "out_usd": None,
                          "price_impact_pct": None, "routable": None,
                          "status": "unknown"})
            continue
        try:
            quote = quote_fn(amount)
        except Exception:
            quote = None
        if not isinstance(quote, dict) or not quote.get("routable"):
            tiers.append({"usd": usd, "out_usd": None,
                          "price_impact_pct": None, "routable": False,
                          "status": "unknown"})
            continue
        out_raw = _f(quote.get("out_amount"))
        out_usd = (out_raw / (10 ** USDC_DECIMALS)
                   if out_raw is not None else None)
        impact = _f(quote.get("price_impact_pct"))
        tiers.append({"usd": usd, "out_usd": out_usd,
                      "price_impact_pct": impact, "routable": True,
                      "status": "known"})
        if impact is not None and impact <= SAFE_IMPACT_PCT:
            max_safe = usd
    if max_safe is not None:
        note = (f"Largest quoted sell size with price impact at or "
                f"under {SAFE_IMPACT_PCT:.0f}% (PROPOSAL line): "
                f"${max_safe:,}. Quotes are route probes, not "
                f"simulated transfers; a transfer hook or freeze "
                f"authority could still block a real sale.")
        status = "known"
    elif any(t["status"] == "known" for t in tiers):
        note = (f"Every quoted tier moved the price more than "
                f"{SAFE_IMPACT_PCT:.0f}% (PROPOSAL line), so no safe "
                f"exit size is published. Quotes are route probes, "
                f"not simulated transfers.")
        status = "known"
    else:
        note = ("Exit depth unknown: Jupiter returned no sell route "
                "for these sizes, or the quotes failed. A missing "
                "quote is not proof the token cannot be sold.")
        status = "unknown"
    return {"tiers": tiers, "max_safe_exit_usd": max_safe,
            "status": status, "note": note, "source": SOURCE}
