# TailScout memo — PQC

- **Token (mint):** `7K52aYQW9rWGjwZmQ7o2d1P6E7bji6hSMsqaLy5EcxLh`
- **Pool:** PQC / SOL (`6qUUCwD9fyRafora8XVmdApQBxCkbUiZTMkcYD47rWsS`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 07:39 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $74,813.66 | GeckoTerminal |
| Pool age | 1372.9h | GeckoTerminal |
| Price (USD) | $0.00041638 | GeckoTerminal |
| FDV | $392,455.76 | GeckoTerminal |
| Volume 24h | $2,188,634.83 | GeckoTerminal |
| LP locked | 76.8% | RugCheck |
| Top-10 holders (ex-pool) | 20.8% | RugCheck (ex-pool) |
| GT score | 78.0225 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 20.8% (RugCheck owners); GT 28.8% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $74,814 | GeckoTerminal |
| pool_age | pass | pool age 1372.9h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.3 | GeckoTerminal |
| lp_locked | warn | LP locked 76.8% (50-90%; RugCheck) | RugCheck |

## Caveats

- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck._
