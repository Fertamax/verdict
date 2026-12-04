# TailScout memo — Schröding

- **Token (mint):** `6mp64gbsc7QtZpMBqMeN7nnFsBpZHxMohuponVUC8KcS`
- **Pool:** Schröding / SOL (`3ychuhYmgTvTnYk8Zc3ptshr5eBTHmX3rKSRPQp1yy3j`)
- **Verdict:** FAIL
- **Generated:** 2026-12-04 07:49 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $17,850.21 | GeckoTerminal |
| Pool age | 0.0h | GeckoTerminal |
| Price (USD) | $0.00001911 | GeckoTerminal |
| FDV | $18,962.04 | GeckoTerminal |
| Volume 24h | $913.49 | GeckoTerminal |
| LP locked | 100.0% | RugCheck |
| Top-10 holders (ex-pool) | 92.7% | RugCheck (ex-pool) |
| Bonding curve stage | not a pump.fun token (no BondingCurve account) | Solana RPC (pump.fun BondingCurve) |
| GT score | 21.818181818181817 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | fail | top-10 ex-pool 92.7% (RugCheck owners); RugCheck raw 95.6% (>30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $17,850 | GeckoTerminal |
| pool_age | warn | pool age 0.0h (< 1h) | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.3 | GeckoTerminal |
| lp_locked | pass | LP locked 100.0% (>=90%; RugCheck) | RugCheck |

## Caveats

- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage by Solana RPC (pump.fun program)._
