# TailScout memo — STONK

- **Token (mint):** `6GmAFSYs4gk3FDao5FzzySQpPZaWsa4rUJHacpMpUNgx`
- **Pool:** STONK / SOL (`zxTpi4BtaWX3mgdAPoezkMD1hxx8CdeCfrqXMWvSCLX`)
- **Verdict:** FAIL
- **Generated:** 2026-12-04 07:39 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $597,529.39 | GeckoTerminal |
| Pool age | 2732.8h | GeckoTerminal |
| Price (USD) | $0.05 | GeckoTerminal |
| FDV | $40,613,310.94 | GeckoTerminal |
| Volume 24h | $4,485,478.72 | GeckoTerminal |
| LP locked | 0.0% | RugCheck |
| Top-10 holders (ex-pool) | 19.0% | RugCheck (ex-pool) |
| GT score | 72.02357142857142 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 19.0% (RugCheck owners); GT 20.8% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $597,529 | GeckoTerminal |
| pool_age | pass | pool age 2732.8h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.1 | GeckoTerminal |
| lp_locked | fail | LP locked 0.0% (<50%; RugCheck) | RugCheck |

## Caveats

- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck._
