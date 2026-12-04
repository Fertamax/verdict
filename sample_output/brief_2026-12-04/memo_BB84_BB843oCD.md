# TailScout memo — BB84

- **Token (mint):** `BB843oCDKgqZyQXiGfF5RAHF1ZYsEBQx8oxGq5dPZqHq`
- **Pool:** BB84 / SOL (`JDr2NLW1FArFFxUGpz39xiz7mfWiVqZd8zgxWD4gHEry`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 07:39 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $44,727.97 | GeckoTerminal |
| Pool age | 639.7h | GeckoTerminal |
| Price (USD) | $0.00027814 | GeckoTerminal |
| FDV | $236,418.09 | GeckoTerminal |
| Volume 24h | $92,169.39 | GeckoTerminal |
| LP locked | 98.9% | RugCheck |
| Top-10 holders (ex-pool) | 19.2% | RugCheck (ex-pool) |
| GT score | 36.38514285714285 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 19.2% (RugCheck owners); GT 71.0% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | unknown | developer holding missing | GeckoTerminal |
| liquidity | pass | liquidity $44,728 | GeckoTerminal |
| pool_age | pass | pool age 639.7h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 2.8 | GeckoTerminal |
| lp_locked | pass | LP locked 98.9% (>=90%; RugCheck) | RugCheck |

## Caveats

- Ex-pool top-10 (19.2%) is far below the raw figure (74.6%): most supply sits in excluded pool/curve accounts, so holder concentration may be understated.
- Open gaps (unknown, not passed): dev_holding.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck._
