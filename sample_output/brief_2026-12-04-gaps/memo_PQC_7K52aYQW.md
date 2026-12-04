# TailScout memo — PQC

- **Token (mint):** `7K52aYQW9rWGjwZmQ7o2d1P6E7bji6hSMsqaLy5EcxLh`
- **Pool:** PQC / SOL (`6qUUCwD9fyRafora8XVmdApQBxCkbUiZTMkcYD47rWsS`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 08:25 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $73,442.16 | GeckoTerminal |
| Pool age | 1373.7h | GeckoTerminal |
| Price (USD) | $0.00040277 | GeckoTerminal |
| FDV | $389,939.28 | GeckoTerminal |
| Volume 24h | $2,011,173.10 | GeckoTerminal |
| LP locked | 76.8% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 20.8% | RugCheck (ex-pool) |
| Insider networks | 15.3% | RugCheck (insider networks) |
| Token program | token-2022 (metadataPointer, tokenMetadata) | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | graduated (complete=true) | Solana RPC (pump.fun BondingCurve) |
| GT score | 78.7012987012987 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 20.8% (RugCheck owners); GT 28.9% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $73,442 | GeckoTerminal |
| pool_age | pass | pool age 1373.7h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.3 | GeckoTerminal |
| lp_locked | warn | LP locked 76.8% (50-90%; RugCheck) | RugCheck |
| token2022_extensions | pass | Token-2022 mint, no dangerous extensions (extensions: metadataPointer, tokenMetadata; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | warn | LP locked 76.8% but lock mechanism unverified (no burn evidence, no future unlock recorded; RugCheck) | RugCheck (lockers) |
| insider_network | warn | insider networks hold 15.3% of supply (10-30% PROPOSAL band; RugCheck) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |

## Caveats

- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality) are TailScout proposals, not sourced constants.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC._
