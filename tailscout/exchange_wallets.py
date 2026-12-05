"""Curated public exchange-wallet labels (WS3, 2026-12-06).

A small, source-noted list of Solana exchange hot wallets used to
label holder cohorts (holders_client) and the RugCheck top-10
cohort split (rugcheck_client), so labeled exchange custody is
excluded from the ex-infrastructure concentration figure instead
of polluting it as "unlabeled" supply.

Inclusion rule (never guess a label): every entry was verified
against the account's own Solscan page on 2026-12-05, where the
public name and the "#Exchange Wallet" tag are shown. Candidate
addresses came from public lists (a public Dune query of Solana
exchange addresses, and the SONAR coverage report's Solscan-label
methodology); candidates from one other public list were rejected
because they contained placeholder addresses. Addresses are
re-verified by hand before any addition; exchanges rotate hot
wallets, so this list is a floor, not a census: an address absent
from it is "unlabeled", never "not an exchange".

Labels from this list are presentation/cohort labels only. Rule
banding (top10_ex_pool, single_holder) is unchanged: it still
reads the RugCheck ex-pool figure, and the reason strings say
when the top wallets carry no labels.
"""

from __future__ import annotations

# address -> (exchange, Solscan public name as verified 2026-12-05)
EXCHANGE_WALLETS: dict[str, tuple[str, str]] = {
    "5tzFkiKscXHK5ZXCGbXZxdw7gTjjD1mBwuoFbhUvuAi9":
        ("Binance", "Binance 2"),
    "is6MTRHEgyFLNTfYcuV4QBWLjrZBfmhVNYR6ccgr8KV":
        ("OKX", "OKX: Hot Wallet 1"),
    "8wM44Ryv9DFCSfkgUnPEPgnsc53arT4cnmXL6LnnC4UW":
        ("OKX", "OKX Hot Wallet (8wM44)"),
    "GCRJD52pGwcCSs4oswYxTBCPatxY1P6WpxCC9R9zty6r":
        ("Coinbase", "Coinbase Hot Wallet (GCRJD)"),
    "GJRs4FwHtemZ5ZE9x3FNvJ8TMwitKTh21yxdRPqn7npE":
        ("Coinbase", "Coinbase Hot Wallet 2"),
    "6LY1JzAFVZsP2a2xKrtU6znQMQ5h4i7tocWdgrkZzkzF":
        ("Kraken", "Kraken Hot Wallet (6LY1J)"),
    "AC5RDfQFmDS1deWZos921JfqscXdByf8BKHs5ACWjtW2":
        ("Bybit", "Bybit Hot Wallet (AC5RD)"),
    "u6PJ8DtQuPFnfmwHbGFULQ4u4EgjDiyYKjVEsynXq2w":
        ("Gate", "Gate Hot Wallet (u6PJ8)"),
    "ASTyfSima4LLAdDgoFGkgqoKowG1LZFDr9fAQrg7iaJZ":
        ("MEXC", "MEXC"),
}

SOURCE_NOTE = (
    "Solscan public name + #Exchange Wallet tag, verified "
    "2026-12-05 on solscan.io/account/<address>; candidates from "
    "public exchange-address lists"
)


def exchange_label(address: str | None) -> str | None:
    """Display label for a curated exchange wallet, else None."""
    if not isinstance(address, str):
        return None
    hit = EXCHANGE_WALLETS.get(address)
    if hit is None:
        return None
    exchange, _name = hit
    return f"{exchange} hot wallet (curated public list)"


def is_exchange_wallet(address: str | None) -> bool:
    return isinstance(address, str) and address in EXCHANGE_WALLETS
