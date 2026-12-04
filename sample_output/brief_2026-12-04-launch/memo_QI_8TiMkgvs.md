# Verdict memo: QI

- **Token (mint):** `8TiMkgvsrat9tM2esko8zVTt99LZLpefUM4SnZaziXaQ`
- **Pool:** QI / SOL (`cb4GFRgEitfu5qtxfRMiqzsaVPwgbD3HEor4cs2jFpn`)
- **Verdict:** FAIL
- **Generated:** 2026-12-04 10:43 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $142,472.92 | GeckoTerminal |
| Pool age | 1349.9h | GeckoTerminal |
| Price (USD) | $0.00160698 | GeckoTerminal |
| FDV | $1,530,042.51 | GeckoTerminal |
| Volume 24h | $3,112,711.95 | GeckoTerminal |
| Volume/liquidity 24h | 21.8x | GeckoTerminal |
| LP locked | 57.9% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Lock cliff share | unknown | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 16.9% | RugCheck (ex-pool) |
| Insider networks | 12.8% | RugCheck (insider networks) |
| Token program | token-2022 (metadataPointer, tokenMetadata) | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | graduated (complete=true) | Solana RPC (pump.fun BondingCurve) |
| Creator prior launches | 37 prior launches (payer 2sRs…wdR8) | pumpdata.fun (launch record) |
| Dev launch buy vs now | unknown | pumpdata.fun (launch record) + Solana RPC (payer balance) |
| Launch bundle still held | 0.0% still held (took 36.4% at creation) | pumpdata.fun (launch record) + Solana RPC (payer balance) |
| GT score | 89.0909090909091 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 16.9% (RugCheck owners); GT 21.0% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | pass | dev holds 0.0% (<=3%) | GeckoTerminal |
| liquidity | pass | liquidity $142,473 | GeckoTerminal |
| pool_age | pass | pool age 1349.9h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 1.2 | GeckoTerminal |
| lp_locked | warn | LP locked 57.9% (50-90%; RugCheck) | RugCheck |
| token2022_extensions | pass | Token-2022 mint, no dangerous extensions (extensions: metadataPointer, tokenMetadata; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | warn | LP locked 57.9% but lock mechanism unverified (no burn evidence, no future unlock recorded; RugCheck) | RugCheck (lockers) |
| insider_network | warn | insider networks hold 12.8% of supply (10-30% PROPOSAL band; RugCheck) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |
| wash_proxy | pass | 24h volume/liquidity 21.8x (<=50x; GeckoTerminal) | GeckoTerminal |
| single_sided_pool | pass | both pool sides hold reserves (RugCheck markets) | RugCheck (markets) |
| lp_lock_permissions | unknown | no locker data, lock permissions unverifiable | RugCheck (lockers) |
| pool_provenance | pass | pump.fun graduation (BondingCurve complete=true; migration burns LP; Solana RPC) | Solana RPC (pump.fun BondingCurve) |
| token2022_latent_authority | pass | no latent (benign-state) Token-2022 authorities (Solana RPC) | Solana RPC (mint account) |
| creator_history | fail | payer 2sRs…wdR8: 37 prior pump.fun launches, 0 graduated (>=20 serial-launcher line; pumpdata-launch) | pumpdata.fun (launch record) |
| dev_already_sold | unknown | dev launch buy not identifiable (payer not the top buyer / not in bundle wallet list; pumpdata-launch+solana-rpc-balance) | pumpdata.fun (launch record) + Solana RPC (payer balance) |
| bundle_still_held | pass | launch-window buyers (42 buyers in first 10s, took 36.4% at creation) still hold 0.0% of supply (<10%; pumpdata-launch+solana-rpc-balance) | pumpdata.fun (launch record) + Solana RPC (payer balance) |

## Caveats

- Open gaps (unknown, not passed): lp_lock_permissions, dev_already_sold.
- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality, 0.1% near-single-sided line, 50% lock-cliff line, dev-exit 90/50% lines, bundle 10% line) are Verdict proposals, not sourced constants.
- A pass filters common traps only. It is not a safety guarantee and not financial advice.

_Data provided by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC; creator history by pumpdata.fun / Solana RPC._
