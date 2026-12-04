# TailScout memo — QI

- **Token (mint):** `8TiMkgvsrat9tM2esko8zVTt99LZLpefUM4SnZaziXaQ`
- **Pool:** QI / SOL (`cb4GFRgEitfu5qtxfRMiqzsaVPwgbD3HEor4cs2jFpn`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 07:39 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $148,582.46 | GeckoTerminal |
| Pool age | 1346.9h | GeckoTerminal |
| Price (USD) | $0.00173399 | GeckoTerminal |
| FDV | $1,668,490.01 | GeckoTerminal |
| Volume 24h | $3,694,062.98 | GeckoTerminal |
| LP locked | 57.2% | RugCheck |
| Top-10 holders (ex-pool) | 16.9% | RugCheck (ex-pool) |
| GT score | 89.0909090909091 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 16.9% (RugCheck owners); GT 20.8% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $148,582 | GeckoTerminal |
| pool_age | pass | pool age 1346.9h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.2 | GeckoTerminal |
| lp_locked | warn | LP locked 57.2% (50-90%; RugCheck) | RugCheck |

## Caveats

- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck._
