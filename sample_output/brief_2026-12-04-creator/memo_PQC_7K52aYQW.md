# TailScout memo — PQC

- **Token (mint):** `7K52aYQW9rWGjwZmQ7o2d1P6E7bji6hSMsqaLy5EcxLh`
- **Pool:** PQC / SOL (`6qUUCwD9fyRafora8XVmdApQBxCkbUiZTMkcYD47rWsS`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 09:02 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $70,501.44 | GeckoTerminal |
| Pool age | 1374.3h | GeckoTerminal |
| Price (USD) | $0.00037311 | GeckoTerminal |
| FDV | $351,690.14 | GeckoTerminal |
| Volume 24h | $1,932,085.34 | GeckoTerminal |
| Volume/liquidity 24h | 27.4x | GeckoTerminal |
| LP locked | 76.6% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Lock cliff share | unknown | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 20.8% | RugCheck (ex-pool) |
| Insider networks | 15.3% | RugCheck (insider networks) |
| Token program | token-2022 (metadataPointer, tokenMetadata) | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | graduated (complete=true) | Solana RPC (pump.fun BondingCurve) |
| Creator prior launches | 1 prior launches (payer GVsb…xQFr) | pumpdata.fun (launch record) |
| GT score | 78.7012987012987 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 20.8% (RugCheck owners); GT 29.4% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $70,501 | GeckoTerminal |
| pool_age | pass | pool age 1374.3h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.2 | GeckoTerminal |
| lp_locked | warn | LP locked 76.6% (50-90%; RugCheck) | RugCheck |
| token2022_extensions | pass | Token-2022 mint, no dangerous extensions (extensions: metadataPointer, tokenMetadata; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | warn | LP locked 76.6% but lock mechanism unverified (no burn evidence, no future unlock recorded; RugCheck) | RugCheck (lockers) |
| insider_network | warn | insider networks hold 15.3% of supply (10-30% PROPOSAL band; RugCheck) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |
| wash_proxy | pass | 24h volume/liquidity 27.4x (<=50x; GeckoTerminal) | GeckoTerminal |
| single_sided_pool | pass | both pool sides hold reserves (RugCheck markets) | RugCheck (markets) |
| lp_lock_permissions | unknown | no locker data — lock permissions unverifiable | RugCheck (lockers) |
| pool_provenance | pass | pump.fun graduation (BondingCurve complete=true; migration burns LP; Solana RPC) | Solana RPC (pump.fun BondingCurve) |
| token2022_latent_authority | pass | no latent (benign-state) Token-2022 authorities (Solana RPC) | Solana RPC (mint account) |
| creator_history | pass | payer GVsb…xQFr: 1 prior pump.fun launches, 0 graduated (0-5; pumpdata-launch) | pumpdata.fun (launch record) |

## Caveats

- Open gaps (unknown, not passed): lp_lock_permissions.
- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality, 0.1% near-single-sided line, 50% lock-cliff line) are TailScout proposals, not sourced constants.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC; creator history by pumpdata.fun / Solana RPC._
