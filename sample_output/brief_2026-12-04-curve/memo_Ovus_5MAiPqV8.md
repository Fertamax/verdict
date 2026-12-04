# TailScout memo — Ovus

- **Token (mint):** `5MAiPqV8V8g9gktsBzTXei6ZaTQP4therWtyink2GLho`
- **Pool:** Ovus / SOL (`FfkUvLruLJPuGHTA2hLrTHbqYa6iR68sD7EBRa4ncbfM`)
- **Verdict:** FAIL
- **Generated:** 2026-12-04 07:49 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | unknown | GeckoTerminal |
| Pool age | 0.0h | GeckoTerminal |
| Price (USD) | $0.00000338 | GeckoTerminal |
| FDV | $3,381.14 | GeckoTerminal |
| Volume 24h | $0.07 | GeckoTerminal |
| LP locked | 100.0% | RugCheck |
| Top-10 holders (ex-pool) | 64.6% | RugCheck (ex-pool) |
| Bonding curve stage | not a pump.fun token (no BondingCurve account) | Solana RPC (pump.fun BondingCurve) |
| GT score | 20.77922077922078 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | fail | top-10 ex-pool 64.6% (RugCheck owners); GT 100.0% incl. pools (upper bound) (>30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | unknown | reserve_in_usd missing | GeckoTerminal |
| pool_age | warn | pool age 0.0h (< 1h) | GeckoTerminal |
| buy_sell_ratio | unknown | h24 buys/sells missing or sells=0 | GeckoTerminal |
| lp_locked | pass | LP locked 100.0% (>=90%; RugCheck) | RugCheck |

## Caveats

- Open gaps (unknown, not passed): liquidity, buy_sell_ratio.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage by Solana RPC (pump.fun program)._
