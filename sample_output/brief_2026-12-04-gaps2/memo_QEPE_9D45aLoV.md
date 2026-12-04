# TailScout memo — QEPE

- **Token (mint):** `9D45aLoVt6eVoRq7119kKp28Msg7AQh8E7T7VRZJpump`
- **Pool:** QEPE / SOL (`HcnmUwDt3bFLAQSyBbkaw7rN72KGH1pd6UnjxYjGiqjN`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 08:47 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $125,730.91 | GeckoTerminal |
| Pool age | 12.6h | GeckoTerminal |
| Price (USD) | $0.00294773 | GeckoTerminal |
| FDV | $2,934,653.01 | GeckoTerminal |
| Volume 24h | $2,316,959.04 | GeckoTerminal |
| Volume/liquidity 24h | 18.4x | GeckoTerminal |
| LP locked | 100.0% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Lock cliff share | unknown | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 21.7% | RugCheck (ex-pool) |
| Insider networks | unknown | RugCheck (insider networks) |
| Token program | token-2022 (metadataPointer, tokenMetadata) | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | graduated (complete=true) | Solana RPC (pump.fun BondingCurve) |
| GT score | 80.4025974025974 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 21.7% (RugCheck owners); GT 22.0% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $125,731 | GeckoTerminal |
| pool_age | pass | pool age 12.6h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 3.0 | GeckoTerminal |
| lp_locked | pass | LP locked 100.0% (>=90%; RugCheck) | RugCheck |
| token2022_extensions | pass | Token-2022 mint, no dangerous extensions (extensions: metadataPointer, tokenMetadata; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | pass | LP burned 100.0% of supply vs locked 100.0% (burned = permanent; RugCheck) | RugCheck (lockers) |
| insider_network | unknown | insider network data unavailable (RugCheck field absent) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |
| wash_proxy | pass | 24h volume/liquidity 18.4x (<=50x; GeckoTerminal) | GeckoTerminal |
| single_sided_pool | pass | both pool sides hold reserves (RugCheck markets) | RugCheck (markets) |
| lp_lock_permissions | pass | LP burned 100.0% — no lock permissions apply (RugCheck) | RugCheck (lockers) |
| pool_provenance | pass | pump.fun graduation (BondingCurve complete=true; migration burns LP; Solana RPC) | Solana RPC (pump.fun BondingCurve) |
| token2022_latent_authority | pass | no latent (benign-state) Token-2022 authorities (Solana RPC) | Solana RPC (mint account) |

## Caveats

- Open gaps (unknown, not passed): insider_network.
- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality, 0.1% near-single-sided line, 50% lock-cliff line) are TailScout proposals, not sourced constants.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC._
