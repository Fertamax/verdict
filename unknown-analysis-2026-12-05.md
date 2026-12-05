# UNKNOWN analysis and reduction round (2026-12-05)

User concern: "kenapa masih banyak yang unknown" (why are there still
so many UNKNOWNs), with emphasis: do not rely on BONK as the only
sample, actively search other data sources for each UNKNOWN rule,
and try Jupiter, Meteora, Orca, and Raydium as alternative sources.

Method: live checks through the full local pipeline (same code path
as web/server.py evaluate_pool) on 9 tokens across types, before
and after the fixes below. Every alternative source was probed live
before being implemented or rejected. Nothing was fabricated: where
no reliable free source publishes the field, UNKNOWN stays.

## Sample and UNKNOWN counts (before -> after)

| Token | Type | Before | After |
|---|---|---|---|
| BONK | old major | 4 | 3 |
| WIF | old major | 4 | 3 |
| PYUSD | Token-2022 stablecoin | 10 | 7 |
| QI | pump.fun Token-2022 | 2 | 2 |
| Pois | pump.fun | 1 | 2* |
| Jesus | pump.fun | check crashed | 2 |
| BB84 | Raydium-dex trending | n/a (new) | 2 |
| STONK | Meteora-dex trending | n/a (new) | 4 |
| FIONA | fresh pump.fun | n/a (new) | 2 |

*Pois regressed by one in the after-run for a transient reason:
the payer-balance RPC call failed that run (public RPC 429 /
dropped connection), so dev_already_sold reported UNKNOWN instead
of the FAIL it produced in the before-run. That is the honest
behavior; the before-run proves the rule resolves when RPC answers.

## Per-rule UNKNOWN causes

Cause classes: (a) source genuinely lacks the field, (b) rule not
applicable to this token type, (c) fallback existed but was not
implemented, (d) timeout / rate-limit / transient failure.

### lp_lock_permissions — (a), remains UNKNOWN by design
RugCheck locker entries carry only programID, tokenAccount, owner,
uri, unlockDate, usdcLocked, type (verified live on BONK lockers:
jupiter_locker, raydium_locker, streamflow). No cancel or
recipient-change permission field exists in any probed source.
Alternatives probed: Jupiter tokens API (no locker data), Meteora
DLMM API (all endpoints 404, see below), Raydium api-v3 (pool info
only, no lock permissions), Orca API (whirlpool account only).
Locker-program account reads (per-program binary layouts for
Jupiter Locker / Streamflow / Raydium locker) remain the only path
and were not built: high complexity, fragile parsing, and a wrong
parse would fabricate. Wording now says "checked RugCheck lockers:
cancel/recipient-change permissions are not published by the
source, so this cannot be verified from public data" instead of a
bare "unverifiable".

### dev_already_sold / bundle_still_held on non-pump.fun tokens — (b)
pumpdata has no launch record for non-pump.fun mints (coverage
"token_only", verified on BONK/WIF/PYUSD/BB84/STONK). No other free
source publishes first-10-seconds bundle records. These two rules
are pump.fun-launch-specific by construction. Wording now starts
"not applicable: this token has no pump.fun launch record, and
launch-bundle checks only apply to pump.fun launches" so judges
read it as scope, not a gap.

### dev_already_sold on pump.fun tokens, payer not top buyer — (a)
QI, Jesus, FIONA: pumpdata bundle_at_creation publishes only
buyers_first_10s, supply_share, top_buyer, top_buyer_share (raw
payload verified on QI). There is no per-wallet list in the free
payload, so when the payer is not the top buyer the dev's launch
buy is genuinely unidentifiable from this source. RPC alternatives
(payer signature history around create_slot) were considered and
rejected as unreliable for attribution: the payer's first token
inflow cannot be separated from later buys without full history
replay. Remains UNKNOWN with the existing explicit reason.

### creator_history on non-pump.fun tokens — (c), FIXED via Jupiter
Before: UNKNOWN for BONK/WIF/PYUSD (pumpdata token_only; RugCheck
creatorTokens null on every probed token; RPC payer fallback capped
at 3,000 signatures, unreachable for old mints).
Alternatives probed live:
- pumpdata /free/deployer/{wallet} for the Jupiter/RugCheck dev
  wallets: BONK dev 0 launches, WIF dev 2, PYUSD dev 0. Real but
  near-empty signal, and 0 is reported unknown by design.
- Jupiter tokens audit `devMints`: BONK 10, WIF 15, PYUSD 1.
  Implemented as a labeled fallback: "dev wallet has minted N
  tokens (Jupiter audit devMints; not a pump.fun launch count,
  bands are a PROPOSAL extrapolation)". Same 0-5 / 6-19 / 20+
  bands. BONK and WIF now WARN, PYUSD PASSes this rule.

### dev_holding missing (PYUSD) — (c), FIXED via RugCheck + Jupiter
GT token info publishes developer_holding_percentage = null and
developer_address = null for PYUSD. Alternatives probed:
- RugCheck `creatorBalance` / `token.supply`: PYUSD creatorBalance
  0 -> 0.0%. Cross-verified on BONK against Jupiter audit
  devBalancePercentage: exact match (1.66e-7 %). Implemented in
  rugcheck_client as creator_balance_pct, used when GT is null.
- Jupiter audit `devBalancePercentage`: present for BONK/WIF,
  absent for PYUSD. Implemented as second fallback.
PYUSD dev_holding now PASSes (0.0%, RugCheck creator balance).

### single_sided_pool pool not in RugCheck markets — (c), FIXED via DexScreener
PYUSD: RugCheck markets = 0 (its main pool is an Orca Whirlpool;
RugCheck publishes no markets, no topHolders, insiderNetworks
null for this token). DexScreener /latest/dex/tokens/{mint} is
keyless and pair addresses match GT pool addresses exactly
(verified PYUSD/Orca and QI/PumpSwap). New dexscreener_client
computes per-side USD (base amount x priceUsd; quote = total -
base). Only an exactly-zero side FAILs from this source (CLMM
pools can sit near-zero by design; near-zero test stays
RugCheck-only). PYUSD now PASSes this rule.
STONK remains UNKNOWN here honestly: its GT top pool is a
"stonkfun" launchpad curve that DexScreener does not list under
the same address (DS lists the graduated AMM pools instead), and
the client refuses to substitute a different pool.

### lp_locked / lp_lock_quality / insider_network (PYUSD) — (a), remain
RugCheck publishes no markets, no holders, no insider networks
for PYUSD (raw payload verified). GT has no LP-lock field.
Alternatives probed: DexScreener (liquidity amounts only, no lock
%), Jupiter (liquidity total only), Orca API (raw whirlpool
account: liquidity u128 and vaults, no lock concept for CLMM LP
NFT positions), Raydium api-v3 (burnPercent exists but PYUSD's
main pool is Orca, and Raydium burnPercent covers Raydium pools
only), Meteora API (404s). No reliable free LP-lock % exists for
CLMM-heavy tokens. lp_locked wording now distinguishes "RugCheck
lists no markets for this token" from a fetch failure.

### pool_provenance (PYUSD) — (a), remains; Jupiter path added for launchpads
PYUSD has no launchpad record in Jupiter and no LP data, so
provenance stays unverifiable. New Jupiter fallback: launchpad +
graduatedPool in the Jupiter token record -> PASS labeled
"launchpad graduation ({launchpad}; Jupiter token record)".
This covers non-pump.fun launchpads Jupiter indexes; it does not
fire for PYUSD (no launchpad field), correctly.

### mint/freeze authority, top10 — (c) latent, fallbacks added
No sample token hit these UNKNOWNs (GT publishes the fields), but
the fallbacks were cheap and verified: Jupiter audit
mintAuthorityDisabled / freezeAuthorityDisabled booleans (BONK/WIF
true; PYUSD active authority addresses present instead) and
audit.topHoldersPercentage (BONK 30.6, WIF 33.5, PYUSD 86.0,
consistent with GT incl-pool figures). Implemented as labeled
fallbacks only when GT/RugCheck publish nothing.

### Whole-check crash on Jesus token — (d), FIXED (bug)
Before: the Jesus check died with http.client.RemoteDisconnected
and produced no verdict at all. Root cause: the public Solana RPC
drops connections under load, and RemoteDisconnected
(ConnectionResetError, an OSError) was not in the except tuples of
coingecko/creator/launch/mint/pumpfun/rugcheck clients (only
URLError/TimeoutError/ValueError). Reproduced live against
api.mainnet-beta.solana.com. Fix: OSError added to every client's
HTTP except tuple (chart_client already had it). Jesus now
completes with 2 honest UNKNOWNs. The Pois after-run UNKNOWN is
the same class (d) surfacing correctly as UNKNOWN instead of a
crash or a guessed zero.

## Sources probed (per source: endpoint, auth, fields, verdict)

- Jupiter tokens API: GET lite-api.jup.ag/tokens/v2/search?query=
  {mint}. Keyless, 200. Fields: dev, mintAuthority,
  freezeAuthority, audit{mintAuthorityDisabled,
  freezeAuthorityDisabled, topHoldersPercentage,
  devBalancePercentage, devMints, devMigrations}, launchpad,
  graduatedPool, firstPool, holderCount, liquidity, totalSupply.
  IMPLEMENTED (jupiter_client.py) as labeled fallbacks for
  mint/freeze authority, dev_holding, top10, creator_history
  (devMints), pool_provenance (launchpad graduation).
- Jupiter price API: GET lite-api.jup.ag/price/v3?ids=... Keyless,
  200. Fields: usdPrice, liquidity, priceChange24h. Not mapped:
  liquidity total duplicates GT reserve; no rule needs it.
- DexScreener: GET api.dexscreener.com/latest/dex/tokens/{mint}.
  Keyless, 200, 30 pairs for PYUSD. Fields: pairAddress, dexId,
  liquidity{base, quote, usd}, priceUsd. IMPLEMENTED
  (dexscreener_client.py) for single_sided_pool. Rejected for
  lp_locked (no lock data) and provenance (no origin data).
- Meteora DLMM API: dlmm-api.meteora.ag/pair/{addr}, /pair/all,
  /pair/all_by_groups, /info/protocol_metrics and
  api.meteora.ag variants all returned 404 live 2026-12-05
  (including for BONK's GT meteora pool). REJECTED: no working
  keyless endpoint found; nothing implemented.
- Orca API: GET api.orca.so/v2/solana/pools/{addr}. Keyless, 200.
  Raw whirlpool account (liquidity u128, vaults, tick data). Not
  mapped: CLMM single-sided is a design feature, so per-side
  amounts from vault balances would mislabel healthy pools;
  DexScreener covers the zero-side test better.
- Raydium api-v3: GET api-v3.raydium.io/pools/info/mint?mint1=...
  Keyless, 200. Fields: burnPercent, mintAmountA/B, tvl, openTime,
  launchMigratePool, lpMint. Probed and documented; NOT
  implemented this round because DexScreener already covers the
  single-sided test across dexes and Jupiter launchpad covers
  LaunchLab provenance. burnPercent remains a candidate fallback
  for lp_lock_quality on Raydium pools if RugCheck gaps appear
  there (none in this sample: WIF/BB84 resolved via RugCheck).
- RugCheck raw report: creatorBalance + token.supply (new use),
  creatorTokens (still null everywhere), markets (0 for PYUSD).
  creatorBalance IMPLEMENTED for dev_holding.
- pumpdata raw /free/launch: bundle_at_creation has no wallets
  list (free tier), holders null, curve_bought_at_launch present.
  No new mapping; confirms dev_already_sold payer-not-top-buyer
  UNKNOWN is a source limit, not a code gap.
- Solana RPC: getTokenAccountsByOwner / getTokenSupply already in
  use; public endpoint drops connections (RemoteDisconnected)
  and 429s under load. Handled as UNKNOWN after the OSError fix,
  never guessed.

## What changed in code

- tailscout/jupiter_client.py (new): Jupiter tokens client +
  pure parser.
- tailscout/dexscreener_client.py (new): DexScreener pair client
  + pure parser (exact pool-address match only).
- tailscout/rugcheck_client.py: creator_balance_pct +
  markets_count parsed and serialized.
- tailscout/rules.py: evaluate() gains dexscreener/jupiter
  params; labeled fallbacks for authority, top10, dev_holding,
  single_sided_pool, pool_provenance, creator_history; wording
  split ("not applicable" vs "checked, source does not publish").
- tailscout/scout.py + web/server.py: fetch and pass both new
  sources; sources map and entry payloads updated.
- All HTTP clients: OSError added to except tuples
  (RemoteDisconnected bug fix).
- tests/test_fallbacks.py (new, 17 tests); two wording assertions
  updated in tests/test_gap2_rules.py. Suite: 202 tests pass.

## What honestly remains UNKNOWN

- lp_lock_permissions (all tokens with locks): permissions not
  published by any probed free source.
- Launch rules on non-pump.fun tokens: not applicable by design.
- dev_already_sold when payer is not the top buyer: free pumpdata
  payload has no per-wallet bundle list.
- PYUSD lp_locked / lp_lock_quality / insider_network /
  pool_provenance: RugCheck publishes no markets/holders/insiders
  for this token and no alternative free source covers CLMM LP
  lock percentages.
- STONK single_sided_pool: GT top pool is a launchpad curve
  DexScreener does not index under that address.
- Transient RPC failures surface as UNKNOWN (Pois after-run),
  never as guessed values.

## Gap-deepening round (2026-12-05, second pass)

User direction: "Kita harus perbaiki celah datanya" (we must fix
the data gaps). Three remaining gaps were spiked live; only what
verified live was implemented. Suite: 271 tests pass.

### GAP 1 — LP lock cancel/recipient permissions: IMPLEMENTED for Jupiter Lock + Streamflow

RugCheck's `lockers` dict key IS the lock account for Jupiter and
Streamflow, so `getMultipleAccounts` + public layouts work.
Parsed values matched RugCheck `unlockDate` as ground truth on
every sample (live 2026-12-05):

- Jupiter Lock (`LocpQgucEQHbqNABEYvBvwoxCPsSbG91A1QaQhQQqjn`,
  Anchor VestingEscrow, 296 bytes): `cliff_time@144` == RugCheck
  unlockDate exactly on both BONK escrows. Byte order
  `bump@136, update_recipient_mode@137, cancel_mode@138` proven
  two ways (documented 0/0 escrows parse 0/0; across 262 escrows
  every cancelled one has byte138 != 0). Modes: 0 nobody,
  1 creator, 2 recipient, 3 either.
- Streamflow (`strmRqUCoQUgGUan5YhzUZa6KqdzwX5L6FpUxfmKg5m`,
  1104-byte metadata): `end@33` == unlockDate, `escrow_tokens@209`
  == RugCheck tokenAccount. Flags at 457-462
  (cancelable_by_sender/recipient, transferable, can_topup).
- Raydium: RugCheck `raydium_locker` entries are per-market
  aggregates keyed by the LP mint (82-byte SPL mint account,
  zero tokenAccount, usdcLocked == lpLockedUSD). No lock account
  exists to parse. Raydium Burn & Earn
  (`LockrWmn6K5twhz3y9w1dQERbmgSaRkfnTeTKbpofwE`) has no
  unlock/cancel instruction in its IDL: permanent by design.

Layout sources: Jupiter IDL (github.com/jup-ag/jup-lock-starter),
docs.jup.ag lock permissions semantics, Streamflow js-sdk
layout.ts/types.ts, Raydium program addresses + anchor IDL docs.

Rule behavior now: burned-cover PASS unchanged; creator- or
recipient-cancelable active lock -> WARN (labeled PROPOSAL
weak-lock line); cliff >50% WARN; all verified non-cancelable ->
PASS; partial / all-cancelled / aggregate-only -> UNKNOWN with
precise wording. Live: BONK `lp_lock_permissions: pass` (was
UNKNOWN; 1 active hard lock to 2027, 2 cancelled + 1 expired
excluded). WIF stays UNKNOWN honestly (8 Raydium aggregates
only, no lock account). Streamflow aligned (price-based) 320-byte
proxy accounts are rejected by the length guard -> unverifiable,
by design. Other locker programs RugCheck may emit stay
unverifiable until spike-verified the same way.

Code: tailscout/locker_client.py (new, guarded parsers),
rugcheck_client retains raw lockers, rules/scout/server wiring
(`--no-lockers`), tests/test_lockers.py (33 tests).

### GAP 2 — Per-wallet wash churn: IMPLEMENTED as rule 21 `wash_churn` (sampled)

Full spike report: wash-churn-spike-2026-12-05.md.

- GeckoTerminal trades endpoint
  (`/networks/solana/pools/{pool}/trades`): 200 keyless, 300
  trades in ONE call (0.60-1.52s), `tx_from_address` on 300/300
  (cross-checked vs RPC getTransaction: equals fee payer),
  `kind` consistent 300/300. CoinGecko Onchain equivalent is 401
  keyless, so the client always uses GT public.
- DexScreener: no trades endpoint (404s). Solana RPC: ~51 calls
  for 50 trades, 429-prone — rejected on cost/reliability.
- Calibration: plain matched share is 43-68% even on healthy
  majors (one bot wallet was 72% of WIF sampled volume), so it is
  reported but never gated on. Gating metric = rapid round-trip
  share (same fee-payer wallet buys+sells within 5 min,
  volume-matched): BONK 23.9%, WIF 2.6%, BB84 1.9%.
- Rule 21 `wash_churn`: PASS <=35% / WARN 35-65% / FAIL >65%
  rapid share (PROPOSAL, extreme-only). Min-sample gate (>=30
  trades, >=5 wallets, >=$50 sampled volume) else UNKNOWN.
  Reason always says "sampled", wallet = tx fee payer. Cost
  bound: exactly 1 GT public GET per check. `wash_proxy`
  unchanged. Sybil wash (many wallets) is invisible to this
  signal; stated in README honest limits.

Code: tailscout/trades_client.py (new), rules/scout/server/memo
wiring (`--no-trades`), tests/test_wash_churn.py (22 tests).

### GAP 3 — Per-creator rug flags: IMPLEMENTED narrowly via RugCheck risks

One reliable free signal exists: RugCheck report risks entry
"Creator history of rugged tokens" (danger). Wired into the
dormant `prior_rug` branch (zero extra API calls; rides the
report already fetched). Absence stays None, never False. Rule
FAILs with attributed wording including caveats (creator-field
keyed; RugCheck does not publish its classification cut-offs).

Rejected with evidence:
- pumpdata outcomes: no `rugged` field; "graduated + collapsed
  96-99.5% in 24h" (QEPE priors) is graduation-dump, not proof
  of dev extraction; dead_share means no priced trade, not rug.
- RugCheck per-token `rugged`: False on all 24 reports probed,
  including LIBRA. Useless as evidence.
- GT reserve-near-zero: dead and rugged both end at ~$1-2k dust;
  does not separate.
- RugCheck creatorTokens entries carry only mint/marketCap/
  createdAt (populated on 5/24 reports).

Honest risks: opaque RugCheck classifier (cannot audit which
priors triggered it); creator-field keyed, so field rotation
evades it (q/acc and QI payers rotate); coverage spotty (flag
appears only once creatorTokens populates); soft-rugs may never
classify. Live E2E: QEPE creator_history FAIL via the flag;
q/acc serial FAIL without flag; BONK UNKNOWN, no flag.

Code: rugcheck_client `has_creator_rug_history`, creator_client
merge + `prior_rug_source`, rules/memo wording, +13 tests.

### UNKNOWN counts after gap-deepening (21 rules now)

| Token | Before (20 rules) | After (21 rules) |
|---|---|---|
| BONK | 3 | 2 |
| WIF | 3 | 3 |
| PYUSD | 7 | 7 |
| QI | 2 | 2 |
| Pois | 2 | 1 |
| Jesus | 2 | 2 |
| BB84 | 2 | 2 |
| STONK | 4 | 5 |
| FIONA | 2 | 2 |

STONK +1 is honest: new rule wash_churn reports UNKNOWN there
(sample below the min-sample gate) on top of its existing
single_sided_pool UNKNOWN. Remaining UNKNOWNs are now dominated
by launch rules on non-pump.fun tokens (not applicable by
design), Raydium-aggregate lock permissions (no lock account
exists), PYUSD's unpublished RugCheck fields, and
dev_already_sold when the payer is not the top buyer (free
pumpdata payload has no per-wallet list).

## Round-4 addendum (2026-12-05, risk-references-round4)

Rules 22-29 added (token2022_extended_controls, single_holder,
holder_count, liquidity_ratio, lp_providers, social_presence,
sell_route, ticker_collision). UNKNOWN profile changes:
- holder_count resolves the old "no holder figure" unknowns via
  GT holders.count / Jupiter holderCount (RugCheck 0 = unindexed,
  still treated as unpublished).
- lp_providers is UNKNOWN whenever RugCheck reports 0 providers
  (unindexed/CLMM tokens, e.g. TSLAx) - 0 is never read as "none".
- sell_route is UNKNOWN on the bonding curve by design (Jupiter
  does not route curve sells) and on quote-API failure.
- ticker_collision / social_presence go UNKNOWN only when their
  fetches fail; both were verified keyless live 2026-12-05.
Live smoke (2026-12-05): BONK 2 unknown (unchanged, launch rules
not applicable), PYUSD 9 unknown of 29 (single_holder and
lp_providers join the RugCheck-unpublished set), fresh pump.fun
token 3 unknown of 29.
