# TailScout memo — q/acc

- **Token (mint):** `HZaqG2tQp82rWueMWVAAvsVdHZh1GUXzbKFqBAdLpump`
- **Pool:** q/acc / SOL (`2EMkvytHzY1ixK3A2WFqzpQQjPVz9CV8EwbpixoYADiW`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 07:39 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $15,280.99 | GeckoTerminal |
| Pool age | 24.0h | GeckoTerminal |
| Price (USD) | $0.00004446 | GeckoTerminal |
| FDV | $40,869.23 | GeckoTerminal |
| Volume 24h | $1,898,858.29 | GeckoTerminal |
| LP locked | 99.4% | RugCheck |
| Top-10 holders (ex-pool) | 19.3% | RugCheck (ex-pool) |
| GT score | 70.64935064935065 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 19.3% (RugCheck owners); GT 37.1% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $15,281 | GeckoTerminal |
| pool_age | pass | pool age 24.0h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.3 | GeckoTerminal |
| lp_locked | pass | LP locked 99.4% (>=90%; RugCheck) | RugCheck |

## Caveats

- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck._
