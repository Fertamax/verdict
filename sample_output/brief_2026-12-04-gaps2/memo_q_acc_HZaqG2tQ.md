# TailScout memo — q/acc

- **Token (mint):** `HZaqG2tQp82rWueMWVAAvsVdHZh1GUXzbKFqBAdLpump`
- **Pool:** q/acc / SOL (`2EMkvytHzY1ixK3A2WFqzpQQjPVz9CV8EwbpixoYADiW`)
- **Verdict:** WARN
- **Generated:** 2026-12-04 08:47 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $17,582.23 | GeckoTerminal |
| Pool age | 25.1h | GeckoTerminal |
| Price (USD) | $0.00005579 | GeckoTerminal |
| FDV | $57,189.19 | GeckoTerminal |
| Volume 24h | $1,389,591.84 | GeckoTerminal |
| Volume/liquidity 24h | 79.0x | GeckoTerminal |
| LP locked | 99.5% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Lock cliff share | unknown | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 20.3% | RugCheck (ex-pool) |
| Insider networks | 6.4% | RugCheck (insider networks) |
| Token program | token-2022 (metadataPointer, tokenMetadata) | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | graduated (complete=true) | Solana RPC (pump.fun BondingCurve) |
| GT score | 70.64935064935065 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 20.3% (RugCheck owners); GT 36.5% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $17,582 | GeckoTerminal |
| pool_age | pass | pool age 25.1h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.3 | GeckoTerminal |
| lp_locked | pass | LP locked 99.5% (>=90%; RugCheck) | RugCheck |
| token2022_extensions | pass | Token-2022 mint, no dangerous extensions (extensions: metadataPointer, tokenMetadata; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | pass | LP burned 100.0% of supply vs locked 99.5% (burned = permanent; RugCheck) | RugCheck (lockers) |
| insider_network | pass | insider networks hold 6.4% of supply (<=10% PROPOSAL line; RugCheck) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |
| wash_proxy | warn | 24h volume/liquidity 79x (>50x flag line; possible wash turnover; GeckoTerminal) | GeckoTerminal |
| single_sided_pool | pass | both pool sides hold reserves (RugCheck markets) | RugCheck (markets) |
| lp_lock_permissions | pass | LP burned 100.0% — no lock permissions apply (RugCheck) | RugCheck (lockers) |
| pool_provenance | pass | pump.fun graduation (BondingCurve complete=true; migration burns LP; Solana RPC) | Solana RPC (pump.fun BondingCurve) |
| token2022_latent_authority | pass | no latent (benign-state) Token-2022 authorities (Solana RPC) | Solana RPC (mint account) |

## Caveats

- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality, 0.1% near-single-sided line, 50% lock-cliff line) are TailScout proposals, not sourced constants.
- A pass filters common traps only — it is not a safety guarantee and not financial advice.

_Data by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC._
