# Verdict memo: BB84

- **Token (mint):** `BB843oCDKgqZyQXiGfF5RAHF1ZYsEBQx8oxGq5dPZqHq`
- **Pool:** BB84 / SOL (`JDr2NLW1FArFFxUGpz39xiz7mfWiVqZd8zgxWD4gHEry`)
- **Verdict:** FAIL
- **Generated:** 2026-12-04 10:43 UTC

## Key figures

| Figure | Value | Source |
|---|---|---|
| Liquidity (reserve) | $37,022.86 | GeckoTerminal |
| Pool age | 642.7h | GeckoTerminal |
| Price (USD) | $0.00018671 | GeckoTerminal |
| FDV | $158,705.96 | GeckoTerminal |
| Volume 24h | $65,083.17 | GeckoTerminal |
| Volume/liquidity 24h | 1.8x | GeckoTerminal |
| LP locked | 98.9% | RugCheck |
| LP burned | 100.0% | RugCheck (lockers) |
| Lock cliff share | 99.8% | RugCheck (lockers) |
| Top-10 holders (ex-pool) | 18.9% | RugCheck (ex-pool) |
| Insider networks | 105.8% | RugCheck (insider networks) |
| Token program | spl-token | Solana RPC (mint account) |
| Metadata | immutable | RugCheck (token metadata) |
| Bonding curve stage | not a pump.fun token (no BondingCurve account) | Solana RPC (pump.fun BondingCurve) |
| Creator prior launches | unknown | pumpdata.fun (launch record) |
| Dev launch buy vs now | unknown | pumpdata.fun (launch record) |
| Launch bundle still held | unknown | pumpdata.fun (launch record) |
| GT score | 36.38514285714285 | GeckoTerminal |

## Rule results

| Rule | Status | Detail (figure + threshold) | Source |
|---|---|---|---|
| mint_authority | pass | mint authority revoked | GeckoTerminal |
| freeze_authority | pass | freeze authority revoked | GeckoTerminal |
| top10_holders | warn | top-10 ex-pool 18.9% (RugCheck owners); GT 72.9% incl. pools (upper bound) (15-30%) | RugCheck (ex-pool) |
| dev_holding | unknown | developer holding missing | GeckoTerminal |
| liquidity | pass | liquidity $37,023 | GeckoTerminal |
| pool_age | pass | pool age 642.7h | GeckoTerminal |
| buy_sell_ratio | pass | buy/sell ratio 2.8 | GeckoTerminal |
| lp_locked | pass | LP locked 98.9% (>=90%; RugCheck) | RugCheck |
| token2022_extensions | pass | classic SPL Token mint (no Token-2022 extensions; Solana RPC) | Solana RPC (mint account) |
| lp_lock_quality | pass | LP burned 100.0% of supply vs locked 98.9% (burned = permanent; RugCheck) | RugCheck (lockers) |
| insider_network | fail | insider networks hold 105.8% of supply (>100%: RugCheck network accounting overlaps, read as heavy clustering, not a literal share) (>30% PROPOSAL line; RugCheck) | RugCheck (insider networks) |
| mutable_metadata | pass | metadata immutable (RugCheck) | RugCheck (token metadata) |
| wash_proxy | pass | 24h volume/liquidity 1.8x (<=50x; GeckoTerminal) | GeckoTerminal |
| single_sided_pool | pass | both pool sides hold reserves (RugCheck markets) | RugCheck (markets) |
| lp_lock_permissions | pass | LP burned 100.0%, no lock permissions apply (RugCheck) | RugCheck (lockers) |
| pool_provenance | pass | LP burned 100.0% (graduation-equivalent; RugCheck) | Solana RPC (pump.fun BondingCurve) |
| token2022_latent_authority | pass | classic SPL Token mint (no Token-2022 extensions; Solana RPC) | Solana RPC (mint account) |
| creator_history | unknown | creator history unavailable (payer unknown payer; pumpdata-launch; not a pump.fun launch (pumpdata coverage 'token_only'), no deployer record) | pumpdata.fun (launch record) |
| dev_already_sold | unknown | no pump.fun launch record for this mint (pumpdata-launch; not a pump.fun launch (pumpdata coverage 'token_only'), no launch record) | pumpdata.fun (launch record) |
| bundle_still_held | unknown | no pump.fun launch record for this mint (pumpdata-launch; not a pump.fun launch (pumpdata coverage 'token_only'), no launch record) | pumpdata.fun (launch record) |

## Caveats

- Ex-pool top-10 (18.9%) is far below the raw figure (73.2%): most supply sits in excluded pool/curve accounts, so holder concentration may be understated.
- Open gaps (unknown, not passed): dev_holding, creator_history, dev_already_sold, bundle_still_held.
- Thresholds marked PROPOSAL in rule reasons (transfer-fee 10%, 90-day lock line, insider 10/30% bands, 25% soon-unlock materiality, 0.1% near-single-sided line, 50% lock-cliff line, dev-exit 90/50% lines, bundle 10% line) are Verdict proposals, not sourced constants.
- A pass filters common traps only. It is not a safety guarantee and not financial advice.

_Data provided by CoinGecko / GeckoTerminal; LP-lock and holder data by RugCheck; bonding-curve stage and mint extensions by Solana RPC; creator history by pumpdata.fun / Solana RPC._
