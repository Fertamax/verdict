# Launchpad coverage beyond pump.fun (2026-12-05)

Question (user, 2026-12-05): why do non-pump.fun tokens get UNKNOWN
on the launch rules, when Solana has many launchpads? This round
researched identification and free launch data per launchpad,
spiked live, and implemented what is feasible. Nothing fabricated:
every figure below was read live on 2026-12-05 or is labeled as
not observed.

## 1. How to identify a token's launchpad

| Source | What it gives | Verdict |
| --- | --- | --- |
| Jupiter tokens API `launchpad` field (keyless, `GET https://lite-api.jup.ag/tokens/v2/search?query={mint}`) | Launchpad slug per token: `pump.fun`, `letsbonk.fun`, `raydium-launchlab`, `stonkfun`, `met-dbc`, `jup-studio`, ... plus `graduatedPool`/`graduatedAt` | **Primary identifier.** Already fetched for other rules, zero extra calls. Observed live on 100 sampled tokens (trending + new pools + recent): pump.fun 81, none 16, met-dbc 2, letsbonk.fun 1, raydium-launchlab 1, stonkfun 1. Slug-to-pad mapping corroborated by hera.ag docs. |
| Jupiter `GET /tokens/v2/recent` | Latest launches across launchpads, same fields | Useful for finding fresh examples; dominated by pump.fun (91.4% market share per emberstats/Jupiter DatAPI). |
| DexScreener pairs (`dexId`, `labels`) | Pool type only (raydium CPMM, meteora DLMM, pumpswap, ...) | **Does not identify the launchpad.** Verified live on letsbonk/launchlab/stonkfun/pump.fun examples: labels name the AMM, never the pad. |
| Mint address suffix | pump.fun mints end `pump`, LetsBonk mints end `bonk` | Heuristic only; not used as a source (a suffix can be ground by anyone). |
| On-chain program of the creation tx | LaunchLab program `LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj` (LetsBonk and StonkFun both run on it), Meteora DBC program, pump.fun program | Reliable but requires the creation tx (the RPC scan below). Jupiter's field is the cheap path; the RPC path is launchpad-agnostic anyway. |

Launchpad notes:

- **Raydium LaunchLab** is the bonding-curve program behind
  raydium.io/launchpad **and** partner pads: LetsBonk (bonk.fun)
  and StonkFun launches are LaunchLab tokens with a platform
  account attached (solbundle.app explainer; Bitquery StonkFun
  docs). Curve sells 79.31% of 1B supply, graduates at 85 SOL
  into a Raydium CPMM pool (90% LP burned, 10% locked per
  Raydium docs summary). Jupiter slugs: `raydium-launchlab` for
  Raydium's own pad, `letsbonk.fun` / `stonkfun` for partners.
- **Meteora DBC** (`met-dbc`): Meteora's Dynamic Bonding Curve,
  the curve product used by Moonshot/Believe-style launches.
  Jupiter does not distinguish the brand (Moonshot vs Believe)
  in the slug; both are covered by the same RPC method, and the
  rule wording names `met-dbc` as reported.
- **Jupiter Studio**: slug `jup-studio` per hera.ag's mapping.
  No live example token was found in the sampled feeds
  (documented, not observed); the RPC method covers it the same
  way when Jupiter names it.
- **Direct Raydium/Orca launches** (no launchpad): Jupiter
  `launchpad` is null. No launch record exists anywhere; rules
  19-20 stay unknown with that stated.

## 2. Free creator / launch-buy data per launchpad

| Launchpad | Creator (payer) | Dev launch buy | Bundle (first-seconds buyers) |
| --- | --- | --- | --- |
| pump.fun | pumpdata `/free/launch` deployer record (payer-keyed) | pumpdata bundle record | pumpdata bundle record |
| LaunchLab family, met-dbc, jup-studio, others | **RPC creation-tx fee payer** (bounded signature scan) + pumpdata `/free/deployer` for the payer's pump.fun history; RugCheck creator field and Jupiter `dev`/`devMints` as labeled fallbacks | **RPC launch-window reconstruction** (creation tx + 10s window balance deltas) | Same reconstruction; current holding via one `getMultipleAccounts` |
| No launchpad | Jupiter `devMints` only (warn-capped) | none | none |

Platform APIs probed and rejected as launch-data sources:
pumpdata covers pump.fun only (non-pump.fun mints answer coverage
`token_only`, verified live); pump.fun's own frontend API answers
scripts with HTTP 403 (scorplabs probe, 2026-11-01); Bitquery
needs an access token (not free/keyless); SolanaTracker search
needs a key. No free per-launchpad launch-record API was found
for LaunchLab/DBC pads, which is why the RPC reconstruction
exists.

## 3. RPC launch-window reconstruction: feasibility

Method (implemented in `tailscout/launch_client.py`):

1. `getSignaturesForAddress` paginated (100/page, cap 3,000) to
   genesis. Fresh trenches tokens are usually within cap;
   established tokens are not and stay unknown.
2. Creation tx via `getTransaction` (jsonParsed): fee payer +
   per-owner token-balance deltas.
3. Window txs with blockTime within 10s of creation (cap 25):
   same delta parsing, summed per owner.
4. Curve/pool vault exclusion: the single largest creation-tx
   receiver that is not the payer and took at least 50% of
   supply (the curve receives unsold supply at creation).
5. Dev figure = payer net received in the window (buy or
   retained allocation; wording says "received in the launch
   window", never "bought", on this path).
6. Current holdings: payer via `getTokenAccountsByOwner`;
   buyers via one `getMultipleAccounts` on the token accounts
   seen in the window (cap 25 accounts; closed accounts read 0).

Live spike evidence (2026-12-05, public RPC):

- met-dbc `bro` (3NfwnfZZ...): 15 signatures, creation tx clean
  (full supply to curve account), window reconstruction in the
  shipped code: dev received 3.6%, holds 6.9% (PASS); 5 buyers,
  3.6% to 6.9% (PASS). RPC payer matched the RugCheck creator
  field exactly.
- met-dbc `FREEZE` (8DAbHE6S...): 908 signatures, creation tx
  shows payer retaining 20.0% of supply; shipped code in the
  first live run: dev received 20.0%, now holds 0.12% (FAIL,
  99% gone). Creator payer resolved via RPC, pumpdata deployer
  total 0, so creator_history fell through to Jupiter devMints
  (2, PASS) exactly as designed.
- letsbonk `moon` (MwzZZYSx...bonk) and LaunchLab `FLOAT`
  (Bv1a7cEj...): signature history beyond the cap and/or
  truncated RPC responses; both report unknown with the
  launchpad named ("launchpad letsbonk.fun is not covered by a
  launch data source for this token ... RPC launch-window
  reconstruction was unavailable"). Creator payer likewise
  unresolved; devMints fallback spoke (75 capped WARN; 1 PASS).

Reliability caveat, stated plainly: public RPC responses through
this network truncate intermittently (`IncompleteRead` on
roughly 22 KB signature pages; curl succeeds where urllib
truncates, 3/3 vs 0/3 in a same-minute probe). The client
retries with `Connection: close` and reports unknown on failure.
Reconstruction is therefore best-effort: proven correct when RPC
cooperates, honest unknown when it does not. A different egress
(the hosted deployment) may behave better; not verifiable from
here.

## 4. What changed in code

- `tailscout/pumpfun_client.py`: launchpad slug helpers
  (`is_pumpfun_slug`, `is_other_launchpad`).
- `tailscout/launch_client.py`: RPC launch-window reconstruction
  (`parse_tx_token_deltas`, `aggregate_launch_window`,
  `parse_multiple_accounts`, `_rpc_launch_window`), new
  LaunchData fields (`launchpad`, `launch_record_kind`,
  `window_txs_scanned`, `curve_account_excluded`), IncompleteRead
  -safe RPC, `Connection: close`, retries 3.
- `tailscout/creator_client.py`: RPC payer fallthrough now also
  runs for Jupiter-named non-pump.fun launchpads (previously the
  pumpdata `token_only` answer short-circuited it);
  `parse_pumpdata_deployer(count_this_token=False)` counts the
  payer's full pump.fun history for other-launchpad tokens.
- `tailscout/rules.py`: pool_provenance names the launchpad when
  Jupiter identifies one (never PASSes on the name alone);
  launch gate accepts `rpc-window` records; unknown wording
  names the launchpad and the reason ("launchpad X is not
  covered by a launch data source for this token ...") instead
  of a blanket "not applicable"; dev wording distinguishes
  "bought at launch" (pumpdata) from "received in the launch
  window" (RPC); RULE_NOTES updated for rules 16/18/19/20.
- `tailscout/scout.py`, `web/server.py`: Jupiter fetched before
  creator/launch so the launchpad slug can gate the new paths.
- Tests: 359 passing (22 new). README: launchpad-by-rule
  coverage table; honest-limits bullet rewritten.

## 5. Sources (all fetched/verified live 2026-12-05)

- Jupiter tokens API (keyless): `https://lite-api.jup.ag/tokens/v2/search?query={mint}`, `https://lite-api.jup.ag/tokens/v2/recent` (used live for every sample above)
- hera.ag Jupiter launchpad slug mapping: https://docs.hera.ag/product/tokens
- SolanaTracker market vs launchpad filters: https://docs.solanatracker.io/guides/search-filter-options
- scorplabs Jupiter Token API v2 probe (fields, /recent, rate limits, pump.fun API 403): https://trader.scorplabs.online/blog/pump-fun-api-dead-jupiter-tokens-v2-keyless
- Bitquery StonkFun/LaunchLab docs (program IDs, LaunchLab mechanics): https://docs.bitquery.io/docs/blockchain/Solana/stonkfun-api/
- solbundle.app LaunchLab explainer (LetsBonk on LaunchLab, bonk suffix, 79.31% curve): https://solbundle.app/blog/raydium-launchlab-explained
- LaunchLab guide (85 SOL graduation, LP burn/lock at migration): https://alphamemeradar.com/how-to-launch-a-memecoin-on-raydium-launchlab
- emberstats launchpad market share (Jupiter DatAPI): https://www.emberstats.fyi/
- Mobula launchpad factory ids: https://docs.mobula.io/api-reference/graphql/types/LaunchpadTokenProtocol
- DexScreener token pairs API: `https://api.dexscreener.com/latest/dex/tokens/{mint}` (used live; labels are pool types)
- pumpdata free API: `https://pumpdata.fun/free/launch/{mint}`, `https://pumpdata.fun/free/deployer/{address}` (used live; token_only for non-pump.fun)
- Solana public RPC: `https://api.mainnet-beta.solana.com` (used live for all reconstruction spikes)
