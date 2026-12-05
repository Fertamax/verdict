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
