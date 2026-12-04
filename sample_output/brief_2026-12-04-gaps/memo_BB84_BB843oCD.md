# TailScout memo — BB84

- **Token (mint):** `BB843oCDKgqZyQXiGfF5RAHF1ZYsEBQx8oxGq5dPZqHq`
- **Pool:** BB84 / SOL (`JDr2NLW1FArFFxUGpz39xiz7mfWiVqZd8zgxWD4gHEry`)
- **Verdict:** FAIL
- **Generated:** 2026-12-04 08:25 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $43,796.26 | GeckoTerminal |
| Pool age | 640.4h | GeckoTerminal |
| Price (USD) | $0.00026679 | GeckoTerminal |
| FDV | $226,773.21 | GeckoTerminal |
| Volume 24h | $89,431.23 | GeckoTerminal |
| LP locked | 98.9% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 19.2% | RugCheck (ex-pool) |
| Insider networks | 105.8% | RugCheck (insider networks) |
| Token program | spl-token | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | not a pump.fun token (no BondingCurve account) | Solana RPC (pump.fun BondingCurve) |
| GT score | 36.38514285714285 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 19.2% (RugCheck owners); GT 70.8% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | unknown | developer holding missing | GeckoTerminal |
| liquidity | pass | liquidity $43,796 | GeckoTerminal |
| pool_age | pass | pool age 640.4h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 2.8 | GeckoTerminal |
| lp_locked | pass | LP locked 98.9% (>=90%; RugCheck) | RugCheck |
| token2022_extensions | pass | classic SPL Token mint (no Token-2022 extensions; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | pass | LP burned 100.0% of supply vs locked 98.9% (burned = permanent; RugCheck) | RugCheck (lockers) |
| insider_network | fail | insider networks hold 105.8% of supply (>30% PROPOSAL line; RugCheck) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |

## Caveats

- Ex-pool top-10 (19.2%) is far below the raw figure (74.6%): most supply sits in excluded pool/curve accounts, so holder concentration may be understated.
- Open gaps (unknown, not passed): dev_holding.
- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality) are TailScout proposals, not sourced constants.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC._
