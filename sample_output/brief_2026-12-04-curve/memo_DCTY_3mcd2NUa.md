# TailScout memo — DCTY

- **Token (mint):** `3mcd2NUadUXGssTA9xL1zwxsShJq8EJS7MLtu4Kepump`
- **Pool:** DCTY / SOL (`8HQfPdsPTw2YrQtHk6xvfDRS9LX5DcCsJAezu1hMD4tM`)
- **Verdict:** FAIL
- **Generated:** 2026-12-04 07:49 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | unknown | GeckoTerminal |
| Pool age | 0.0h | GeckoTerminal |
| Price (USD) | $0.00000065 | GeckoTerminal |
| FDV | $3,823.60 | GeckoTerminal |
| Volume 24h | $32.76 | GeckoTerminal |
| LP locked | 100.0% | RugCheck |
| Top-10 holders (ex-pool) | 41.8% | RugCheck (ex-pool) |
| Bonding curve stage | on curve (complete=false) | Solana RPC (pump.fun BondingCurve) |
| GT score | 21.818181818181817 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | fail | top-10 ex-pool 41.8% (RugCheck owners); RugCheck raw 98.6% (>30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | unknown | reserve_in_usd missing | GeckoTerminal |
| pool_age | warn | pool age 0.0h (< 1h) | GeckoTerminal |
| buy_sell_ratio | unknown | h24 buys/sells missing or sells=0 | GeckoTerminal |
| lp_locked | pass | LP locked 100.0% (>=90%; RugCheck) | RugCheck |

## Caveats

- Token is still on the pump.fun bonding curve (BondingCurve complete=false via Solana RPC): there is no AMM pool yet, so an LP-lock figure near 100% reflects the curve itself, not locked LP — the LP figure is uninformative until migration.
- Ex-pool top-10 (41.8%) is far below the raw figure (98.6%): most supply sits in excluded pool/curve accounts, so holder concentration may be understated.
- Open gaps (unknown, not passed): liquidity, buy_sell_ratio.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage by Solana RPC (pump.fun program)._
