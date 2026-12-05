# Verdict: Solana Token Due-Diligence and New-Pool Scout Agent

![Verdict logo](assets/logo.webp)

**Every token gets a verdict.**

Verdict (working name during research: TailScout) screens new and
trending Solana liquidity pools against fixed, published risk rules
and writes a short due-diligence memo per surviving token. Every
figure in a memo is linked to the data behind it. Verdict does not
trade and does not move funds.

Status: working end to end. CLI scout, per-token memos, daily
brief, and a web app all run on the same 29-rule engine, with 359
tests passing. Built for the Superteam Earn "Long Tail: AI Agents
with CoinGecko Data" track (deadline 2026-12-15). Not submitted yet.

## Screenshots

Captured 2026-12-05 from the current build (29 rules, A2 verdict
calibration, holders panel, detailed unknown explanations). The
full desktop and mobile set is in
`sample_output/readme_screenshots_v2_2026-12-05/`.

A passing check. RAY passes with no trap-class flags found, and
every figure carries its source.

![Check panel showing a PASS verdict for RAY](docs/screenshots/check-pass-ray.png)

A failing check with reasons. QI fails because the creator
bought 79.3% at launch and now holds 0%, with the rule result
and a plain language note on screen.

![Rule results showing a FAIL for QI with reasons](docs/screenshots/check-fail-qi-rules.png)

Trending pools screened through the same 29 rules.

![Trending panel with screened pools](docs/screenshots/trending.png)

The About panel states the method and the honest limits.

![About panel with methodology and honest limits](docs/screenshots/about.png)

## How it works

1. Fetch Solana new pools and trending pools (CoinGecko Onchain API;
   GeckoTerminal public API as the no-key fallback).
2. For each pool's base token, fetch token info (authorities, holder
   distribution, developer holding, GT score), the RugCheck report
   (LP-lock percentage, owner-based top holders, known-account
   labels, lockers, insider networks, metadata mutability), the
   pump.fun BondingCurve stage via Solana RPC, the mint account
   via Solana RPC (Token-2022 extension check), and the paying
   wallet's prior-launch record via pumpdata.fun / Solana RPC
   (creator-history check).
3. Apply the vetting rules in `tailscout/rules.py`, pass / warn / fail
   with a reason per rule. One fail = token dropped.
4. Print a ranked shortlist as JSON (CLI), and optionally write a
   due-diligence memo per token plus a daily brief (see below).

## Memo & brief

- `tailscout/memo.py` renders one markdown memo per verdict entry:
  key figures (liquidity, pool age, price, FDV, 24h volume, LP locked,
  ex-pool top-10, bonding-curve stage, GT score), every rule result,
  and honest caveats, including the pump.fun bonding-curve caveat,
  now triggered by the on-chain `complete` flag rather than a
  heuristic (LP 100% pre-migration is uninformative; ex-pool top-10
  can understate concentration while supply sits on the curve). The
  old LP≥99.9% + age<48h heuristic remains only as a labeled fallback
  when the RPC stage is unavailable. Every figure carries its source
  label (CoinGecko / GeckoTerminal / RugCheck / Solana RPC); missing
  data stays "unknown", never invented.
- `tailscout/brief.py` formats the daily brief from scout verdicts:
  pass/warn/fail counts, survivors with one-line reasons, failures
  with reasons, as `brief.md` (markdown) and `brief.txt`
  (chat-ready plain text), with attribution + UTC timestamp footer.

```bash
python3 -m tailscout.scout --source trending --limit 5 \
  --memo-dir sample_output/brief_2026-12-04 --brief
```

Sample output (2026-12-04 live runs): `sample_output/brief_2026-12-04/`
(pre-curve-flag), `sample_output/brief_2026-12-04-curve/` (with
BondingCurve stage + `known_tokens_curve_2026-12-04.json`),
`sample_output/brief_2026-12-04-gaps/` (12 rules +
`known_tokens_gaps_2026-12-04.json` for BONK/WIF/PYUSD),
`sample_output/brief_2026-12-04-gaps2/` (17 rules +
`known_tokens_gaps2_2026-12-04.json` for BONK/WIF), and
`sample_output/brief_2026-12-04-creator/` (18 rules +
`known_tokens_creator_2026-12-04.json` for BONK/WIF), `brief.md`,
`brief.txt`, scout JSON, and one `memo_<SYMBOL>_<mint>.md` per
evaluated token.

## How CoinGecko API is used

- Base URLs: Demo `https://api.coingecko.com/api/v3` (header
  `x-cg-demo-api-key`), Pro/Analyst `https://pro-api.coingecko.com/api/v3`
  (header `x-cg-pro-api-key`).
- Endpoints: `/onchain/networks/{network}/new_pools`,
  `/onchain/networks/{network}/trending_pools`,
  `/onchain/networks/{network}/tokens/{address}`,
  `/onchain/networks/{network}/tokens/{address}/info`,
  `/onchain/networks/{network}/tokens/{address}/top_holders` (Pro),
  `/onchain/pools/megafilter` (Analyst and above).
- Spike result (2026-12-04, keyless): new/trending pools return 200
  without a key; token, token info, and top holders return 401 without
  a key; megafilter returns 401 `10002 API Key Missing` on pro-api.
  The same pool/token/info data is available keyless via the
  GeckoTerminal public API (`https://api.geckoterminal.com/api/v2`),
  which this scaffold uses until an API key is configured.
- Verified with the hackathon Analyst key (2026-12-04): `/ping`,
  `/onchain/pools/megafilter`, and `/tokens/{address}/top_holders` all
  answer HTTP 200 on pro-api. When a key is configured, the client
  switches from GeckoTerminal public to CoinGecko automatically.
- Attribution: "Data provided by CoinGecko" is printed on every
  output, with GeckoTerminal named where the public fallback served
  the data. No API keys are committed; see `.env.example`.

### Supplying the key

Copy `.env.example` to `.env` and fill in your own key:

```bash
cp .env.example .env
# edit .env: COINGECKO_API_KEY=<your key>   COINGECKO_PLAN=pro
```

`.env` is listed in `.gitignore` and must never be committed. The
client also reads `COINGECKO_API_KEY` and `COINGECKO_PLAN` from the
real environment, which always takes precedence over `.env`. With no
key set, Verdict falls back to the GeckoTerminal public API.

On Railway (or any host), set the same two names in the service
dashboard under Variables: `COINGECKO_API_KEY` (your key) and
`COINGECKO_PLAN` (`pro` for Pro or Analyst keys, `demo` otherwise).
Paste the key into the host dashboard only, never into chat, code,
or this repo. The hosted service runs keyless until those
variables are set.

The key value is never printed, logged, or written into any output
file. Keep it in `.env` or the environment only.

### Optional Helius RPC (hybrid)

Solana RPC reads (launch-window reconstruction, creator payer
resolution, holders fallback) run on a hybrid transport: when
`HELIUS_API_KEY` is set in `.env` or the environment, Helius is the
primary endpoint and the public mainnet-beta RPC is the automatic
per-call fallback on failure, timeout, or rate limit; with no key,
the public RPC serves everything (the hosted Railway service runs
keyless this way). The retry budget is shared and bounded, the
signature-scan cap is 10,000 on the Helius path and 3,000 on the
public path, and result sources name the endpoint that served them
("via solana-rpc-helius" / "via solana-rpc-public"). A Helius key
kept in an external vault (for example Muse's Secure Vault)
cannot be read by this code; local Helius use requires your own
key in `.env`. The key is never printed, logged, or committed.

## How RugCheck is used

- Endpoint: `GET https://api.rugcheck.xyz/v1/tokens/{mint}/report`
  (public, keyless; verified live 2026-12-04). Client:
  `tailscout/rugcheck_client.py` (stdlib only, cached, throttled,
  returns None on failure, figures are never fabricated).
- LP-lock rule (now live): the token figure is the liquidity-weighted
  average of per-market `lp.lpLockedPct` (weight = `baseUSD + quoteUSD`).
  Bands: ≥90% pass, 50-90% warn, <50% fail. If RugCheck is unavailable
  the rule reports `unknown`, never a silent pass.
- Ex-pool top-10: RugCheck `topHolders` (owners) minus accounts labeled
  AMM/LOCKER/BURN in `knownAccounts` and market accounts. Verdicts use
  the ex-pool figure when available and report the GeckoTerminal
  figure alongside as an upper bound.
- Attribution: "LP-lock and holder data by RugCheck" is printed on
  every output, with per-figure sources in each JSON entry. RugCheck
  is a third-party indexer; its figures are never presented as
  CoinGecko data.
- LP lock quality (gap rule, `lp_lock_quality`): distinguishes burned
  LP (per-market `lpTotalSupply` vs `lpCurrentSupply`, liquidity-
  weighted like the lock figure) from time-locked LP (the report's
  `lockers` map with `unlockDate`/`usdcLocked`). PASS only if burned
  or earliest unlock > 90 days (90-day line is a PROPOSAL, sources
  say "meaningful duration"/"3+ months minimum"); FAIL if locked
  < 50% or > 25% of locked USD (PROPOSAL materiality) already
  expired / unlocking within 7 days. Caveat: RugCheck's supply-field
  semantics are partially opaque (BONK reads 100% burned against
  22% locked), so a burned PASS also requires locked ≥ 90%.
- Insider networks (gap rule, `insider_network`): `insiderNetworks`
  `currentHolding` summed as % of `token.supply`. Bands ≤10% pass /
  10-30% warn / >30% fail are PROPOSAL thresholds. RugCheck network
  accounting can exceed 100% of supply (WIF reads 400.8%), read
  >100% as heavy clustering, not a literal share; memos say so.
- Mutable metadata (gap rule, `mutable_metadata`): `tokenMeta.mutable`
  → WARN when the update authority is live (warn-level per RugCheck;
  BONK is the counterexample against FAIL).
- Single-sided pool (round-2 gap rule, `single_sided_pool`): GT pool
  attributes carry no per-side reserves, so the evaluated pool's
  side reserves come from RugCheck `markets[].lp` `baseUSD`/`quoteUSD`
  matched by pool pubkey. FAIL when one side is 0 (LIBRA pattern) or
  <0.1% of combined USD (PROPOSAL near-zero line); UNKNOWN when the
  evaluated pool is not in RugCheck markets.
- LP lock permissions (round-2 gap rule, `lp_lock_permissions`):
  RugCheck locker entries expose only {programID, tokenAccount,
  owner, uri, unlockDate, usdcLocked, type} (verified live
  2026-12-04), cancel/recipient-change permissions are NOT in the
  report and are never fabricated. The rule reports UNKNOWN for
  permissions and surfaces what is exposed: locker types + cliff
  concentration (largest share of locker USD unlocking on a single
  date; >50% WARN, PROPOSAL line). Burned LP PASSes (no lock
  permissions apply).

## Round-2 rules from pool data (wash proxy, provenance, latent authorities)

- Wash proxy (`wash_proxy`): 24h volume / liquidity from GT pool
  attributes already fetched. WARN >50× (Birdeye flag line;
  MemeSonar penalty line), FAIL >200× (MemeSonar hard-warn line) , 
  sourced thresholds. Catches turnover inflation; per-wallet churn
  is covered separately by the sampled `wash_churn` rule (rule 21,
  last-300 pool trades via the keyless GeckoTerminal trades
  endpoint; see `wash-churn-spike-2026-12-05.md`).
- Pool provenance (`pool_provenance`): pump.fun graduation
  (BondingCurve `complete=true`) or burned LP PASSes; a
  non-graduated pool with LP locked <90% WARNs (Dexsnipe: 68% of
  hand-opened pools fully withdrawn, median 23 min; manual PumpSwap
  pools are the wash-to-rug vehicle). Non-pump.fun tokens with LP
  ≥90% but no burn evidence stay UNKNOWN, origin is not verifiable
  from curve stage alone.
- Token-2022 latent authorities (`token2022_latent_authority`):
  extensions in a benign current state with a live set-authority , 
  transfer hook with null programId, transfer fee 0 bps with fee
  authority, WARN (the dangerous state can be switched on later;
  live-verified pattern on PYUSD). Active dangerous states are
  assessed by `token2022_extensions`. DefaultAccountState needs no
  latent check: its update authority is the mint freeze authority,
  already covered by `freeze_authority`.

## How the mint account is read (Token-2022 extensions)

- Gap rule `token2022_extensions` (risk-references R5/R1): the mint
  account is fetched via Solana RPC `getAccountInfo` (`jsonParsed`
  first; base64 + direct extension-TLV parsing as fallback) by
  `tailscout/mint_client.py`. Classic SPL Token mints pass outright.
  Token-2022 mints FAIL on: permanent delegate, transfer hook
  program, pausable, non-transferable, default account state frozen;
  transfer fee > 0 bps WARNs, > 1000 bps (10%) FAILs, the 10% line
  is a PROPOSAL (sources say "near-total"/"very high" without a
  number). The reported fee is the max of the older/newer scheduled
  fees (current epoch not fetched). Verified live 2026-12-04: PYUSD
  (Token-2022, permanent delegate) FAILs; BONK/WIF (classic SPL)
  pass. Skip with `--no-rpc`; tune with `--rpc-delay` (defaults to
  `--pumpfun-delay`). Attribution: "mint extensions by Solana RPC".

## How the pump.fun bonding-curve stage is read

- Ground truth replaces the old LP≥99.9% + age<48h heuristic. The
  BondingCurve account is a PDA with seeds `["bonding-curve", mint]`
  under the pump.fun program `6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`;
  its `complete` flag (byte offset 48 after the 8-byte Anchor
  discriminator; layout from pump-public-docs `idl/pump.json`) is set
  when `real_token_reserves == 0` and never reverts. Client:
  `tailscout/pumpfun_client.py`, pure-Python PDA derivation
  (base58 + sha256 + ed25519 off-curve check, stdlib only), verified
  live 2026-12-04 against on-chain accounts (fresh token
  `82acEAEM…Wpump` → curve `FSudWqWR…rEUJ`, pump-owned, complete=false;
  a PumpSwap token reads complete=true; BONK/WIF read `not_pumpfun`).
- Stages in verdict JSON (`curve_stage`, source "Solana RPC (pump.fun
  BondingCurve)"): `on_curve`, `graduated`, `not_pumpfun` (no curve
  account, or the PDA is not pump-owned, BONK/WIF PDAs hold dust
  under the System Program), `unknown` (RPC failure or layout sanity
  check failed). Layout sanity = Anchor discriminator
  `sha256("account:BondingCurve")[:8]` plus the documented constant
  `token_total_supply` of 1,000,000,000,000,000; if either mismatches,
  the flag is not trusted and the stage is `unknown`. Live accounts
  are 206 bytes (fields appended after `creator` in later program
  versions); reserve magnitudes vary by creation params, so sanity
  keys on discriminator + supply only.
- RPC: `getAccountInfo` (base64, confirmed) on the public
  `api.mainnet-beta.solana.com`, throttled to 1 call/sec with 429
  backoff and per-mint caching. Observed 2026-12-04: ~15 calls across
  verification + live runs, zero 429s or errors. `getAccountInfo` is
  non-indexed and reliable on free endpoints, unlike
  `getTokenLargestAccounts` (403/429 on free tiers). Skip with
  `--no-pumpfun`; tune with `--pumpfun-delay`.
- Attribution: "bonding-curve stage by Solana RPC (pump.fun program)"
  is printed on every output. On-curve, the memo states plainly that
  there is no AMM pool yet and the LP-lock figure reflects the curve,
  not locked LP.

## How creator history is read (paying-wallet keyed)

- Gap rule `creator_history` (risk-references-round2 §2): prior
  pump.fun launches of the wallet that signed/paid for the create , 
  NOT the creator field written into the coin. The two differed on
  14.5% of launches in pumpdata.fun's measured day, and 99% of
  launches paid by wallets with 100+ prior launches named a
  never-traded creator, so creator-field checkers are blind to
  serial deployers. Bands: 0-5 prior PASS, 6-19 WARN, 20+ FAIL
  (MemeSonar: 2x-rate 16.8% first token → 1.4% at 20+ prior;
  MantuaMetrics: 83% rug behavior for serial deployers), or any
  prior confirmed rug FAIL (MemeAssist blacklist practice).
- Data paths (client `tailscout/creator_client.py`, all verified
  live 2026-12-04): (a) RugCheck `creator`/`creatorTokens` , 
  `creatorTokens` was null on BONK/WIF but populated on a live
  trending token (QEPE: 28 prior); used when present, labeled
  rotation-blind. (b) pumpdata.fun free API (no key; 30 calls /
  5 min, 300 / day per IP): `GET /free/launch/{mint}` gives the
  paying wallet's point-in-time record (`deployer.launches` =
  launches before this one). Non-pump.fun mints answer coverage
  "token_only" with no deployer record → UNKNOWN, never zero.
  (c) Solana RPC fallback when pumpdata has not seen the mint yet:
  `getSignaturesForAddress` (paginated, capped at 3,000) to the
  oldest signature, `getTransaction` (`jsonParsed`,
  `maxSupportedTransactionVersion=1`), fee payer =
  `accountKeys[0]`; then `GET /free/deployer/{payer}` for the
  count. Verified live: the RPC payer for a fresh pump.fun mint
  matched pumpdata's deployer exactly. Mints whose signature
  history exceeds the cap stay unresolved (UNKNOWN).
  (d) Non-pump.fun launchpads (2026-12-05): when Jupiter's token
  record names a launchpad other than pump.fun (letsbonk.fun,
  raydium-launchlab, stonkfun, met-dbc, jup-studio, ...), path (c)
  also runs after pumpdata's token_only answer. The count is then
  the payer's pump.fun launch history (this token is not one of
  them, so no minus one), labeled `solana-rpc-payer+pumpdata-
  deployer`; a payer with zero recorded pump.fun launches stays
  unknown so the Jupiter devMints fallback still speaks. Rules
  19-20 get the same treatment: with no pumpdata record, the
  launch window is reconstructed from RPC (creation transaction
  plus transactions within 10 seconds, bounded at 3,000
  signatures and 25 window transactions, curve/pool vault
  excluded by share, current balances via one getMultipleAccounts
  call), labeled `solana-rpc-launch-window`. The dev figure there
  is net received in the window (buy or retained allocation), and
  the rule wording says so. See
  `launchpad-coverage-2026-12-05.md` for the launchpad-by-rule
  matrix and live evidence.
- Live evidence (2026-12-04 trending run): QI's payer (37 prior)
  and q/acc's payer (3,422 prior, 137 graduated) both differ from
  their RugCheck creator fields, creator-field rotation caught in
  the wild. BONK/WIF read UNKNOWN (not pump.fun launches).
- Limits: pumpdata free-tier exhaustion (429/402) stops further
  calls and reports UNKNOWN; `--creator-cache <file>` persists
  results across runs. No source probed exposes a per-creator
  confirmed-rug flag (RugCheck `creatorTokens` carries no
  outcomes), so the prior-rug FAIL branch is dormant until a
  source provides it, never fabricated. Skip with `--no-creator`;
  tune with `--creator-delay`. Attribution: "creator history by
  pumpdata.fun / Solana RPC".

## How Solana is used

All screening targets Solana pools and tokens (`network = solana`)
using Solana onchain data from CoinGecko/GeckoTerminal: pool reserves
(`reserve_in_usd`), pool age (`pool_created_at`), transactions,
token mint/freeze authority status, holder distribution, and developer
holding percentage, plus direct Solana RPC reads of the pump.fun
BondingCurve account for curve stage and of each mint account for
Token-2022 extensions (above). This satisfies the
track's Solana requirement through the onchain-data branch. No wallet
signing anywhere.

## Proof hash (ready to anchor)

Every memo and every daily brief ends with a SHA-256 proof hash of its
own text. The hash covers the document without its hash line, so anyone
holding the same document can recompute it and check that nothing was
changed after the fact. The web app shows the same hash on the Check
panel, with a copy button, and a short form in History.

The hash is ready to anchor on Solana through the SPL Memo program
(`MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr`): send a transaction
whose memo instruction carries the hash, and the hash becomes a public
timestamped record that the memo existed at that slot. Verdict does
not send that transaction itself. Anchoring needs a funded wallet and
costs a small network fee, so it stays a manual step for whoever
publishes a brief. Until someone anchors a hash, nothing in Verdict
is claimed to be on-chain.

## What is new here (vs prior work)

The author's prior screening work runs on EVM chains. Verdict reuses
the methodology, strict all-criteria pass/fail filters, tiered
shortlists, source-linked figures, but the Solana data pipeline,
CoinGecko integration, Solana-specific rules (mint/freeze authority,
LP lock, holder concentration ex-pools), memo generator, brief
output, and web app are built new in the 1-15 Dec 2026 window.

## Setup

Python 3.10+, standard library only. No install step.

```bash
git clone <repo-url> verdict
cd verdict
cp .env.example .env   # optional: add COINGECKO_API_KEY (see "Supplying the key" above)

# CLI: screen new pools, or trending pools with memos and a brief
python3 -m tailscout.scout --source new --limit 20
python3 -m tailscout.scout --source trending --limit 5 --memo-dir out --brief

# Web app
python3 web/server.py   # then open http://127.0.0.1:8765

# Tests
python3 -m unittest discover tests   # or: python3 -m pytest tests/ -q
```

With no key in `.env`, everything still runs on the GeckoTerminal
public API. A CoinGecko key (Demo, Pro, or Analyst) switches the
client to CoinGecko automatically.

## Web app

A judge-runnable web UI wraps the same 29-rule engine. Python
stdlib only (`http.server` + SQLite); no install step, no build.

```bash
python3 web/server.py        # or: ./web/run.sh
# open http://127.0.0.1:8765  (PORT=9000 python3 web/server.py for another port)
```

- `web/server.py` endpoints: `GET /` (the page),
  `GET /api/check?mint=<address>` (full evaluation for one token:
  verdict JSON, per-rule results with source labels, and the
  markdown memo), `GET /api/trending` (scout trending pools,
  limit 5, cached 5 minutes), `GET /api/history` (recent checks),
  `GET /api/health`.
- `web/verdict.db` (SQLite) stores every check: mint, symbol,
  verdict, rule-count summary, memo markdown, full entry JSON,
  source (`check` or `trending`), and UTC timestamp. A repeat check
  of the same mint within 15 minutes returns the stored result,
  labeled cached.
- `web/index.html` is a single file: sticky navbar with slide-style
  panel navigation (Swiper panels, GSAP transitions, Motion spring
  micro-interactions, hash links, stacked-scroll fallback when the
  CDN is unreachable) and an animated background (slow aurora drift
  plus a mint-green particle field on black, behind the panels,
  pointer-events none, `prefers-reduced-motion` respected).
  Panels: Check (paste a mint, get the verdict card, key figures,
  rule table, and full memo), Trending (live scout cards), Rules
  (the 29 published rules), History (SQLite-backed recent checks),
  About (methodology, attribution, honest limits).
- Live app: https://verdict-production-7525f284.up.railway.app
  (Railway, deployed from this repo; the same server serves the
  web UI at `/` and the JSON API under `/api/*`). Checks run
  live against public data in keyless mode; set
  `COINGECKO_API_KEY` and `COINGECKO_PLAN=pro` in the host
  environment to use the keyed CoinGecko endpoints. The Railway
  trial keeps the service always on through the judging window;
  on the free plan after the trial the service may sleep after
  5 to 10 idle minutes and wake on the next request, and the
  Check panel says so when the first request is slow. The short
  link https://verdict-watch.pages.dev redirects to the live
  app.
- History on ephemeral hosts: ephemeral storage wipes
  `verdict.db` on redeploy, so on boot an empty checks table is seeded
  from the saved 2026-12-04 live-run history in
  `sample_output/web_2026-12-04/history.json`. Seeded rows are
  labeled `seed` in the source column; checks made after boot are
  stored normally for the rest of the session.
- Sample API output from the 2026-12-04 live test (BONK check,
  fresh pump.fun check, trending, history) is saved under
  `sample_output/web_2026-12-04/`. Screenshots from the current
  build are in the Screenshots section above, with the full
  desktop and mobile set in
  `sample_output/readme_screenshots_v2_2026-12-05/`.

## Vetting rules (29 rules)

Full table with sources lives in `tailscout/rules.py`. Thresholds
marked PROPOSAL are Verdict proposals, not sourced constants.

### How the verdict is decided (Option A2, PROPOSAL)

The verdict FAILs only when a trap-class (critical) rule fails:
mint or freeze authority still active, a dangerous Token-2022
extension, a single-sided pool, no sell route despite real
reserve, liquidity under the $1,000 floor, one non-pool wallet
over 25% of supply, fewer than 25 holders on a pool at least 24h
old, or a creator who bought at least 10% at launch and sold or
moved at least 90% of it. Every other fail is a soft fail.

PASS requires no critical fail and stays inside a published
budget: at most 2 soft fails, 4 warnings, and 3 counted
unknowns. Unknowns whose reason says "not applicable" (launch
rules on non-pump.fun tokens, sell route on the bonding curve)
never count against the budget. The two LP rules
(`lp_locked`, `lp_lock_quality`) describe one fact and count
once. Anything else is WARN. Every one of the 29 rule results
stays visible in the memo and the web panel whatever the
verdict, and PASS is worded "no trap-class flags found", never
"safe".

Why: the previous aggregation (any fail = FAIL; PASS = 29 of 29
with zero unknowns) failed 70 of 70 sampled tokens and did not
separate 10 known rugs from 12 survivors in the 2026-12-05
backtest (`backtest-2026-12-05.md`). The A2 critical list was
chosen from the rules that discriminated in that backtest, so
its separation is partly in-sample; it is re-validated on fresh
tokens and stays labeled PROPOSAL. The design follows published
precedents gathered in `calibration-references-2026-12-05.md`:
critical-vs-soft split (RugCheck weights, GoPlus 100-point
criticals), age conditioning (Jupiter holistic model),
cohort-split holder concentration (Nansen Token God Mode; the
holders panel splits the top 10 into pool/LP, locker, burn,
exchange-tagged, creator, other labeled, and unlabeled shares
from RugCheck tags only), and unknown-adds-nothing beyond the
budget (RateKite). Fresh-wallet holder share (Bubblemaps) is
not implemented: no wallet-age field exists in the data
already fetched, and it is not fabricated.

| # | Rule | Pass | Warn | Fail | Source |
|---|---|---|---|---|---|
| 1 | mint_authority | revoked |, | active | GeckoTerminal |
| 2 | freeze_authority | revoked |, | active | GeckoTerminal |
| 3 | top10_holders | ≤15% ex-pool | 15-30% | >30% | RugCheck ex-pool |
| 4 | dev_holding | ≤3% | 3-10% | >10% | GeckoTerminal |
| 5 | liquidity | ≥$10,000 | $1,000-10,000 | <$1,000 | GeckoTerminal |
| 6 | pool_age | ≥1h | <1h |, | GeckoTerminal |
| 7 | buy_sell_ratio | ≤8 | >8 |, | GeckoTerminal |
| 8 | lp_locked | ≥90% | 50-90% | <50% | RugCheck |
| 9 | token2022_extensions | classic SPL, or Token-2022 clean | transfer fee >0 bps | permanent delegate / hook / pausable / non-transferable / default-frozen / fee >10% (PROPOSAL) | Solana RPC (mint account) |
| 10 | lp_lock_quality | burned, or unlock >90d (PROPOSAL) | unlock ≤90d, expired locks, mechanism unverified | locked <50%, or >25% of locked USD expiring ≤7d (PROPOSAL) | RugCheck (lockers) |
| 11 | insider_network | ≤10% (PROPOSAL) | 10-30%, or >100% overlap accounting (PROPOSAL) | >30% and ≤100% (PROPOSAL) | RugCheck (insider networks) |
| 12 | mutable_metadata | immutable | mutable |, | RugCheck (token metadata) |
| 13 | wash_proxy | ≤50× | 50-200× | >200× | GeckoTerminal |
| 14 | single_sided_pool | both sides hold reserves |, | one side 0, or <0.1% (PROPOSAL) | RugCheck (markets) |
| 15 | lp_lock_permissions | burned (no permissions apply) | cliff >50% of locker USD on one date (PROPOSAL) |, (permissions not exposed → unknown) | RugCheck (lockers) |
| 16 | pool_provenance | graduated, or LP burned | no graduation + LP locked <90% (launchpad named when Jupiter identifies one) |, | Solana RPC (pump.fun BondingCurve) / Jupiter (launchpad record) |
| 17 | token2022_latent_authority | classic SPL, or no live set-authority on benign extensions | hook null programId / fee 0 bps with live authority |, | Solana RPC (mint account) |
| 18 | creator_history | payer 0-5 prior launches | payer 6-19 prior; Jupiter devMints fallback caps at warn (PROPOSAL) | payer 20+ prior on the launch-record path, or prior confirmed rug | pumpdata.fun (launch record) / Solana RPC (payer from creation tx; non-pump.fun launchpads count the payer's pump.fun history) |
| 19 | dev_already_sold | dev holds most of launch buy | >=50% of launch buy sold or moved; near-full exit of a <10% initial share caps at warn (PROPOSAL) | >=90% gone of an initial share >=10% (PROPOSAL size gate) | pumpdata.fun (launch record) + Solana RPC (payer balance); other launchpads: Solana RPC launch-window reconstruction |
| 20 | bundle_still_held | launch buyers hold <10% | launch buyers hold >=10%; dispersed bundles (>=10 buyers) warn at any share (PROPOSAL) | >=25% held AND concentrated (<=5 buyers or dev exited) (PROPOSAL) | pumpdata.fun (launch record); other launchpads: Solana RPC launch-window reconstruction |
| 21 | wash_churn (sampled) | rapid round trips ≤35% (PROPOSAL) | 35-65% (PROPOSAL) | >65% (PROPOSAL) | GeckoTerminal (sampled trades) |
| 22 | token2022_extended_controls | classic SPL, or no extended controls | confidential transfers / scaled-UI or interest-bearing with live authority / mint close authority |, | Solana RPC (mint account) |
| 23 | single_holder | ≤10% (PROPOSAL) | 10-25% (PROPOSAL) | >25% (PROPOSAL) | RugCheck (topHolders ex-pool) |
| 24 | holder_count | ≥200 (PROPOSAL) | 25-199; <25 on a pool under 24h old (PROPOSAL age gate) | <25 on a pool at least 24h old (PROPOSAL) | GeckoTerminal / Jupiter / RugCheck |
| 25 | liquidity_ratio | ≥5% of market value (PROPOSAL) | 1-5% (PROPOSAL) | <1% (PROPOSAL) | Jupiter (total liquidity) / GeckoTerminal |
| 26 | lp_providers | ≥5 (PROPOSAL) | 2-4 (PROPOSAL) | 1 (PROPOSAL) | RugCheck (totalLPProviders) |
| 27 | social_presence | website/social link present | no links published (PROPOSAL, warn-only) |, | GeckoTerminal (token info) / DexScreener |
| 28 | sell_route | Jupiter sell route exists (quote) |, | no route despite ≥$1k reserve, not on curve | Jupiter (swap quote) |
| 29 | ticker_collision | no verified namesake, or this mint is the verified one | different verified mint shares the ticker |, | Jupiter (token search) |

### Launchpad coverage (rules 16, 18, 19, 20)

Solana has many launchpads, not only pump.fun. The launchpad is
identified from the Jupiter token record (`launchpad` field:
pump.fun, letsbonk.fun, raydium-launchlab, stonkfun, met-dbc,
jup-studio, and others; DexScreener pair labels name the pool
type, not the launchpad). Coverage per rule:

| Launchpad | 16 pool_provenance | 18 creator_history | 19 dev_already_sold | 20 bundle_still_held |
| --- | --- | --- | --- | --- |
| pump.fun | BondingCurve complete flag / Jupiter graduation | pumpdata payer record | pumpdata launch record + RPC balance | pumpdata launch record |
| Raydium LaunchLab (incl. LetsBonk, StonkFun) | Jupiter launchpad + graduatedPool; named when ungraduated | RPC payer from creation tx + payer's pump.fun history; Jupiter devMints fallback | RPC launch-window reconstruction | RPC launch-window reconstruction |
| Meteora DBC (met-dbc; Moonshot/Believe-style launches) | same as LaunchLab | same as LaunchLab | same as LaunchLab | same as LaunchLab |
| Jupiter Studio and other Jupiter-named launchpads | same as LaunchLab | same as LaunchLab | same as LaunchLab | same as LaunchLab |
| No launchpad identified (direct Raydium/Orca launches, majors) | LP burn/lock only; origin unknown | Jupiter devMints fallback only | unknown (no launch record) | unknown (no launch record) |

RPC launch-window reconstruction is bounded (3,000-signature
scan cap, 25 window transactions, 25 balance accounts) and
cached per mint. Tokens whose signature history exceeds the cap
(most established tokens) report unknown with the reason named,
never a guessed figure. Details and live evidence:
`launchpad-coverage-2026-12-05.md`.

## Honest limits and roadmap

Verdict filters common, cheap-to-check traps. It does not read a
token's social channels, judge its team, or predict price. Rules
report "unknown" when data is missing, and an unknown never counts
as a pass.

Rules 19-20 (round 3, risk-references-round3-2026-12-04.md) close
the bundle and dev-exit gaps for pump.fun launches: the launch
record comes from the same pumpdata /free/launch call as rule 18
(first-10-seconds buyer grouping, a labeled proxy for exact-slot
bundles), and the payer's current balance from Solana RPC. Live
evidence (2026-12-04): QEPE's payer bought 79.31% of supply at
launch and holds 0% now (FAIL dev_already_sold); q/acc's 55
launch-window buyers took 43.06% at creation and hold 6.08% now.

Still uncovered, in roadmap order:

- Bundle and dev-exit data for launches whose signature history
  exceeds the 3,000-signature reconstruction cap (most established
  tokens) and for tokens with no identified launchpad: rules
  19-20 report unknown there, with the launchpad and the reason
  named. Exact-slot (Jito bundle) grouping would need a
  slot-level trace; the reconstruction window is the creation
  transaction plus 10 seconds, a labeled proxy. Public RPC
  responses also truncate intermittently on some networks
  (IncompleteRead), in which case reconstruction reports unknown
  rather than retrying forever.
- LP lock cancel and recipient-change permissions: RugCheck does
  not expose them; they need locker-program account reads.
- Full-history wash audit: rule 21 (`wash_churn`) samples only the
  last 300 pool trades (one keyless GeckoTerminal call) and reads
  the wallet as the tx fee payer; sybil wash split across many
  wallets and churn older than the sample stay invisible.
- Per-creator confirmed-rug flags: no live source exposes them yet,
  so the creator_history rug branch stays dormant until one does.

Hosting limits (live app on Railway): the trial keeps the
service always on; on the free plan after the trial it may sleep
after 5 to 10 idle minutes and the first request after sleep is
slower; check history is per session because the filesystem is
ephemeral, with the boot seed above keeping the History panel
populated; and the hosted service runs keyless on the
GeckoTerminal public API unless `COINGECKO_API_KEY` and
`COINGECKO_PLAN` are set in the Railway dashboard, in which case
the same checks run on CoinGecko data. Keyless and keyed modes
run the identical 29 rules; only the pool and token-info source
changes, and every figure keeps its source label either way.

A green result means no trap-class flags were found within the
published budget. It is not a safety guarantee and not
financial advice.

## Testing

359 automated tests pass (`python3 -m unittest discover -s tests`),
including `tests/test_a2_calibration.py` for the A2 aggregation,
gates, demotions, and holder cohort split, and
`tests/test_unknown_explanations.py` for the detailed unknown
explanations.
A formal whitebox and blackbox test report from 2026-12-05, with
per-case expected versus actual results against the live site,
is in [test-report-2026-12-05.md](test-report-2026-12-05.md)
(addendum covers the A2 calibration).

## License

MIT. See [LICENSE](LICENSE).
