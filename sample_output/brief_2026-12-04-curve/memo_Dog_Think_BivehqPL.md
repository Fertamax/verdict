# TailScout memo — Dog Think

- **Token (mint):** `BivehqPLUPUPiPhSUrnMJmXiv9RUbQdzqN93AFhdpump`
- **Pool:** Dog Think / SOL (`A48skV1FWVmpjMETtnDjYwwJ1ME8TcBo3p35eYYjuXxY`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 07:49 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | unknown | GeckoTerminal |
| Pool age | 0.0h | GeckoTerminal |
| Price (USD) | $0.00000164 | GeckoTerminal |
| FDV | $3,785.81 | GeckoTerminal |
| Volume 24h | $0.63 | GeckoTerminal |
| LP locked | 100.0% | RugCheck |
| Top-10 holders (ex-pool) | 0.0% | RugCheck (ex-pool) |
| Bonding curve stage | on curve (complete=false) | Solana RPC (pump.fun BondingCurve) |
| GT score | 19.74025974025974 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | pass | top-10 ex-pool 0.0% (RugCheck owners); RugCheck raw 49.6% (<=15%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | unknown | reserve_in_usd missing | GeckoTerminal |
| pool_age | warn | pool age 0.0h (< 1h) | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 0.0 | GeckoTerminal |
| lp_locked | pass | LP locked 100.0% (>=90%; RugCheck) | RugCheck |

## Caveats

- Token is still on the pump.fun bonding curve (BondingCurve complete=false via Solana RPC): there is no AMM pool yet, so an LP-lock figure near 100% reflects the curve itself, not locked LP — the LP figure is uninformative until migration.
- Ex-pool top-10 (0.0%) is far below the raw figure (49.6%): most supply sits in excluded pool/curve accounts, so holder concentration may be understated.
- Open gaps (unknown, not passed): liquidity.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage by Solana RPC (pump.fun program)._
