# TailScout memo — Jellykit

- **Token (mint):** `As3rxG4S3zAfWiKfxdJmZNP2YERkif94yio9MZ7Jpump`
- **Pool:** Jellykit / SOL (`uGJxymSRLaYrFMk2PKM4x9Q2oCFmYt3cKaQDvtcjwBU`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 08:25 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $37,687.38 | GeckoTerminal |
| Pool age | 48.7h | GeckoTerminal |
| Price (USD) | $0.00018742 | GeckoTerminal |
| FDV | $179,504.35 | GeckoTerminal |
| Volume 24h | $428,470.90 | GeckoTerminal |
| LP locked | 83.9% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 15.4% | RugCheck (ex-pool) |
| Insider networks | 2.5% | RugCheck (insider networks) |
| Token program | token-2022 (metadataPointer, tokenMetadata) | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | graduated (complete=true) | Solana RPC (pump.fun BondingCurve) |
| GT score | 71.42857142857143 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 15.4% (RugCheck owners); GT 26.6% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $37,687 | GeckoTerminal |
| pool_age | pass | pool age 48.7h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.1 | GeckoTerminal |
| lp_locked | warn | LP locked 83.9% (50-90%; RugCheck) | RugCheck |
| token2022_extensions | pass | Token-2022 mint, no dangerous extensions (extensions: metadataPointer, tokenMetadata; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | warn | LP locked 83.9% but lock mechanism unverified (no burn evidence, no future unlock recorded; RugCheck) | RugCheck (lockers) |
| insider_network | pass | insider networks hold 2.5% of supply (<=10% PROPOSAL line; RugCheck) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |

## Caveats

- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality) are TailScout proposals, not sourced constants.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC._
