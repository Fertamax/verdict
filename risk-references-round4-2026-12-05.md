# Verdict — Risk-Rule Coverage Map, Round 4 (2026-12-05)

User direction: "Coba perluas referensi karena solana bukan jaringan
kecil" (widen the reference base; Solana is a large ecosystem).
This round maps what established Solana token-safety tools check
against Verdict's rules, spikes the gaps with free reliable
sources, and implements what verifies live. Result: 21 -> 29 rules.

Sources verified live 2026-12-05 (HTTP 200 / live API probes):
- RugCheck API: https://api.rugcheck.xyz/v1/tokens/{mint}/report
  (keyless; risk names enumerated live from 11 reports)
- GoPlus Solana token security:
  https://api.gopluslabs.io/api/v1/solana/token_security?contract_addresses={mint}
  (keyless probe returned 200 with full field set on BONK)
- Jupiter tokens API: https://lite-api.jup.ag/tokens/v2/search
  (keyless; audit, holderCount, organicScore, isVerified, stats)
- Jupiter swap quote: https://lite-api.jup.ag/swap/v1/quote
  (keyless; NO_ROUTES_FOUND verified live on an unroutable mint)
- Jupiter verification criteria:
  https://docs.jup.ag/user-docs/launch/vrfd/token-verification
  and https://verified.jup.ag/faq
- GeckoTerminal token info:
  https://api.geckoterminal.com/api/v2/networks/solana/tokens/{mint}/info
  (holders.count, websites, twitter/telegram/discord handles)
- DexScreener pairs: https://api.dexscreener.com/latest/dex/tokens/{mint}
  (pair info websites/socials, liquidity, fdv/marketCap)
- Token-2022 extension catalog:
  https://solana.com/developers/docs/tokens/extensions
- Solana RPC getAccountInfo (jsonParsed) on PYUSD + TSLAx mints
  (extension states read live)

---

## 1. RugCheck risk names (enumerated live, 11 reports)

| RugCheck risk | Level | Verdict coverage |
|---|---|---|
| Mutable metadata | warn | COVERED: mutable_metadata |
| Large Amount of LP Unlocked | danger | COVERED: lp_locked + lp_lock_quality |
| Top 10 holders high ownership | danger | COVERED: top10_holders |
| High holder concentration | warn | COVERED: top10_holders |
| High ownership | danger | COVERED: top10_holders + dev_holding |
| Single holder ownership | danger/warn | WAS PARTIAL (top-10 aggregate only) -> NEW rule 23 single_holder |
| Low Liquidity | danger | COVERED: liquidity (+ NEW 25 liquidity_ratio) |
| Low amount of LP Providers | warn | WAS MISSING -> NEW rule 26 lp_providers |
| Creator history of rugged tokens | danger | COVERED: creator_history |

RugCheck report fields Verdict did not use before this round:
totalHolders (-> NEW 24 holder_count), totalLPProviders (-> NEW
26), verification.jup_verified (context), token_extensions
(duplicates RPC mint reads; not used as source), transferFee
(duplicates mint read).

## 2. GoPlus Solana token_security fields (live probe, BONK)

Fields returned: mintable, freezable, closable (mint close
authority), balance_mutable_authority (permanent delegate),
metadata_mutable, transfer_fee + transfer_fee_upgradable,
transfer_hook + transfer_hook_upgradable,
default_account_state + default_account_state_upgradable,
non_transferable, holders[] with is_locked/locked_detail,
lp_holders, holder_count, dex[] with burn_percent per pool,
creators[] with malicious flags, trusted_token.

Coverage: mintable/freezable COVERED (rules 1-2);
balance_mutable_authority COVERED (permanent delegate, rule 9);
transfer fee/hook + upgradable COVERED (rules 9 + 17 latent);
default_account_state COVERED (rule 9); non_transferable COVERED
(rule 9); metadata_mutable COVERED (rule 12); holder_count ->
NEW 24; dex burn_percent PARTIAL (lp_lock_quality uses RugCheck
burned share; per-pool GoPlus burn not needed); closable
(mintCloseAuthority) WAS MISSING -> NEW 22
token2022_extended_controls; creators malicious flags: PARTIAL
(creator_history uses RugCheck rug flag; GoPlus creator flags
not adopted, see rejected list); trusted_token: GoPlus-internal
list, not adopted (black-box list).

GoPlus as a DATA SOURCE: rejected for now. The keyless probe
worked, but every field duplicates an RPC/RugCheck/Jupiter read
Verdict already does from primary sources, and GoPlus documents
rate limits / token auth for sustained use. Kept as reference
taxonomy only.

## 3. Jupiter verification criteria (docs.jup.ag + verified.jup.ag)

Criteria: market cap, organic score, token holders (distribution
+ count), ticker uniqueness, social support (Smart Followers on
X, project X account required), onchain liquidity (locked
liquidity considered). JupShield warnings: Not Sellable, Not
Verified, Low Liquidity, Low Organic Activity, New Listing.

Coverage: holders -> NEW 24 holder_count (+ existing top10/dev);
ticker uniqueness -> NEW 29 ticker_collision; social support ->
NEW 27 social_presence (presence only; Smart Followers score is
Jupiter-internal and undisclosed, not replicated); onchain
liquidity COVERED (liquidity, lp_locked, NEW 25 ratio); Not
Sellable -> NEW 28 sell_route (quote-based proxy, labeled);
organic score REJECTED as rule input (calculation explicitly
undisclosed to prevent gaming; Verdict rules must be published
and reproducible - same reason the RugCheck score is not a
rule). Market cap itself is not a safety property; used only as
the liquidity_ratio denominator.

## 4. DexScreener signals

DexScreener itself publishes no safety verdicts (read-only data;
Boosts and Enhanced Token Info are paid placement). Signals
guides extract from it: liquidity vs market cap (healthy
>=10-15% for early tokens), volume vs makers (unique traders),
buy/sell balance, pair age, LP burned/locked (via partners),
GoPlus honeypot flag shown on pair pages.

Coverage: liquidity vs mcap -> NEW 25 liquidity_ratio (bands
softened after live calibration, see rules.py); volume vs
makers PARTIAL (wash_proxy + wash_churn cover turnover and
per-wallet churn; unique-trader count not gated); buy/sell
balance COVERED (buy_sell_ratio); pair age COVERED (pool_age);
Enhanced Token Info links -> NEW 27 social_presence fallback.

## 5. Token-2022 extension catalog (solana.com docs + live mints)

Mint extensions: TransferFeeConfig, MintCloseAuthority,
ConfidentialTransferMint (+ ConfidentialTransferFeeConfig,
ConfidentialMintBurn), DefaultAccountState, NonTransferable,
InterestBearingConfig, PermanentDelegate, TransferHook,
MetadataPointer/TokenMetadata, GroupPointer/TokenGroup,
ScaledUiAmount, Pausable, PermissionedBurn (newer).

Coverage before round 4: transfer fee, default-frozen,
non-transferable, permanent delegate, transfer hook, pausable
(rule 9) + latent hook/fee authorities (rule 17).
WAS MISSING: confidential transfers, scaled UI amount,
interest-bearing, mint close authority -> NEW 22
token2022_extended_controls (all WARN; PYUSD carries
confidential + mint close authority, TSLAx carries scaled UI +
confidential, verified live via RPC 2026-12-05).
Bug found and fixed: jsonParsed extension name is
"pausableConfig", not "pausable" - the parser missed it (TSLAx).
GroupPointer/TokenGroup: NFT-collection grouping, not a fungible
token safety signal - documented, not implemented.
PermissionedBurn: not observed in any probed mint; parser
extension-name table covers it via TLV fallback name only.

## 6. Holder analytics

- Top-10 ex-LP: COVERED (rule 3, RugCheck owners ex-pool).
- Single largest holder: NEW 23.
- Holder count: NEW 24.
- Fresh-wallet holder share: NO free reliable source. Needs
  per-holder wallet-age (signature history per holder wallet -
  unbounded RPC cost on public endpoints). Documented, not
  implemented.
- Sniper/bundle patterns: COVERED for pump.fun launches
  (bundle_still_held, dev_already_sold); non-pump.fun launch
  records do not exist free (unchanged honest gap).
- Insider clusters: COVERED (insider_network, RugCheck).

## 7. LP safety practices

Burn vs lock, lock duration, cancel permissions, cliff
concentration: COVERED (lp_locked, lp_lock_quality,
lp_lock_permissions). LP holder concentration (how many wallets
provide LP): NEW 26 lp_providers. Per-pool burn % (GoPlus
dex[].burn_percent): PARTIAL - lp_lock_quality already uses the
liquidity-weighted burned share from RugCheck.

## 8. Social / metadata

Metadata mutability: COVERED (rule 12). Website/social presence:
NEW 27. Name/ticker impersonation: NEW 29 ticker_collision
(Jupiter-verified namesake). Logo/image impersonation (perceptual
hash vs earlier tokens): NO free reliable source (needs an
image corpus + hashing pipeline); documented, not implemented.
Metadata URI hosting (IPFS/Arweave vs mutable web host): PARTIAL
- URI is visible in RugCheck tokenMeta but host permanence is
not gated; a mutable URI host is a weaker signal than the
update-authority flag already covered.

## 9. Honeypot / sell simulation

Honeypot.is does not offer a Solana checker (EVM-focused).
Free reliable route found: Jupiter swap quote (token -> SOL).
NEW 28 sell_route uses it as a labeled proxy: a returned route
proves routability, NOT that a real transfer succeeds (transfer
hooks / freeze states are covered by rules 2/9/17). True
simulateTransaction sell tests would need a funded test wallet
or account simulation with fabricated balances - not reliable
free; documented, not implemented.

## 10. New rules implemented (22-29)

| # | Rule | Source | Bands (all PROPOSAL) |
|---|---|---|---|
| 22 | token2022_extended_controls | Solana RPC mint | WARN on confidential / scaled-UI+authority / interest+authority / mint-close authority |
| 23 | single_holder | RugCheck topHolders ex-pool | PASS <=10% / WARN 10-25% / FAIL >25% |
| 24 | holder_count | GT / Jupiter / RugCheck | FAIL <25 / WARN <200 / PASS >=200 |
| 25 | liquidity_ratio | Jupiter total liquidity (fallback pool reserve) / mcap or FDV | FAIL <1% / WARN 1-5% / PASS >=5% |
| 26 | lp_providers | RugCheck totalLPProviders | FAIL ==1 / WARN 2-4 / PASS >=5; 0 = UNKNOWN |
| 27 | social_presence | GT token info / DexScreener info | PASS present / WARN absent (never FAIL) |
| 28 | sell_route | Jupiter swap quote | PASS routable / WARN no route with >=$1k reserve, not on curve |
| 29 | ticker_collision | Jupiter token search | WARN when a different mint with same symbol is Jupiter-verified |

Live examples (2026-12-05, local pipeline):
- BONK: single_holder WARN 10.4%, holder_count PASS 1,015,140,
  liquidity_ratio WARN (total-liquidity basis), lp_providers
  PASS 94, social PASS, sell_route PASS, ticker PASS (verified).
- PYUSD: extended_controls WARN (confidential + mint close
  authority), holder_count PASS 59,275 (GT), lp_providers
  UNKNOWN (RugCheck publishes no markets).
- TSLAx: extended_controls WARN (scaled UI + confidential),
  single_holder FAIL 36.9%, lp_providers UNKNOWN (RugCheck 0).
- Fresh pump.fun token (NITDON): single_holder FAIL 97.7%,
  holder_count WARN 39, social WARN (no links).

## 11. Still uncovered (honest)

- Fresh-wallet holder share (no free reliable source).
- Logo/image impersonation (no free corpus/pipeline).
- True sell simulation (quote proxy only; see section 9).
- Bundle/dev-sold for non-pump.fun launches (unchanged).
- Lock permissions for locker programs beyond Jupiter Lock /
  Streamflow / Raydium (unchanged).
- Jupiter organic score / RugCheck score as inputs (rejected by
  design: undisclosed black-box scores).
- Price-drop rules (rejected: volatility is not a safety
  property; would flag healthy volatile tokens).
