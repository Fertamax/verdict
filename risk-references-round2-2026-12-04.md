# TailScout — Token-Risk Recon References, Round 2 (2026-12-04)

Read-only knowledge gathering from public sources only (published case
studies, official docs, public on-chain analysis write-ups). No active
testing against any target. Round 2 deepens the 7 technique areas below;
round 1 (`risk-references-2026-12-04.md`, 20 references) is not repeated.

**27 new references added this round, all verified by fetching the page**
(children fetched via browser; coordinator re-verified: 24 URLs HTTP 200
via `verify_url.py`, solana.com + CoinTeeth + Kairyx confirmed via browser
fetch after fetcher-side 429/502/503). Ledger: `risk-refs.json` now 47
entries (20 round-1 + 27 round-2), re-ranked with `rank_refs.py`:
3 official at 100, 37 secondary at 80, 6 community at 70, 1 unverified
round-1 entry at 45.

TailScout's current 12 rules (rules.py): mint_authority, freeze_authority,
top10_holders (ex-pool), dev_holding, liquidity, pool_age,
buy_sell_ratio, lp_locked, token2022_extensions, lp_lock_quality,
insider_network, mutable_metadata — plus pump.fun curve_stage.

Coverage labels: COVERED / PARTIAL / GAP, judged against those 12 rules.

---

## Top 5 techniques learned this round (highlight — full list below)

1. **Creator field ≠ paying wallet (pump.fun identity evasion).** The
   creator field written into a coin and the wallet that signed/paid for
   the create differed on 14.5% of launches in a measured day; 99% of
   launches paid by wallets with 100+ prior launches named a creator
   wallet that had never traded. Any creator-history rule keyed on the
   creator field (incl. RugCheck `creatorTokens`) is blind to this.
   (pumpdata.fun; DEV Community dev-wallet method.)
2. **Manual pool vs graduated pool (fake "graduated" liquidity).** A
   pump.fun graduation burns 100% LP via the migration program; a
   manually created PumpSwap/Raydium pool mints LP to the deployer,
   unlocked. One actor ran 28 unlocked-LP pulls in 15.5h behind pools
   with $50k-$100k TVL and renounced authorities — TVL without LP-lock
   provenance is meaningless. (Andy's thoughts case trace; Dexsnipe
   2,570-pool dataset: 68% fully withdrawn, median 23 min.)
3. **Cancelable "locks" (fake lock v2).** Jupiter Lock (official docs):
   a lock exists but if "who can cancel" / "who can change recipient"
   ≠ None, the creator can cancel and reclaim unvested LP. A lock
   percentage alone (RugCheck `lpLockedPct`) does not read these
   permissions. (Jupiter Documentation, official; Streamflow locker
   comparison.)
4. **Bundle still-held share (launch-slot coordination).** Same-slot
   buys via Jito bundles are measurable: 61% of 1,300 recent tokens
   bundled, median 6 wallets in block 0; still-held ≥25% across 5+
   wallets = high risk, >15% across several wallets = coordinated
   launch most likely. RugCheck rated one bundled dev-dump "Good, no
   risks" — bundle share is not in TailScout's data at all yet.
   (iLoveTool4, SolBundler, LabRat QBTC case.)
5. **Wash thresholds with outcome data.** Birdeye: volume >~50×
   liquidity is one of five stacked flags (4-5 flags = hard look).
   MemeSonar outcome data (248 tokens): 82% of the 5-20× vol/liq band
   halved within 3 days vs 6% for <1×. TailScout's buy_sell_ratio
   catches one-sided flow; wash flow is balanced (~1.0) — the opposite
   signature, still uncovered. (Birdeye Data; MemeSonar fake-volume.)

---

## Area 1 — Insider network structures

### 1a. Shared-funder sybil clusters (fan-out)
- How it works: one funder seeds many fresh wallets (often identical
  round SOL amounts, minutes before launch); wallets buy the same mint
  in the first slots, spreading supply so top-10 reads clean.
- Evidence: Raiden — detection needs 3 stacked conditions (fresh
  wallets + shared first-funder + same-slot entry); `is_dev` buyers
  funded by the dev wallet itself are the strongest flag. brain-ai
  handbook: >30% of initial buyer cohort from identical parent (or
  same CEX hot wallet <120s) = "Coordinated Cabal Cluster"; identical
  round funding (1.00/2.50/0.50 SOL) in same slot = automated nodes.
- Detection: funding-graph 1-2 hops from early buyers; shared
  unlabeled funder; wallet age; first-slot buy timing.
- Coverage: PARTIAL. insider_network (RugCheck insiderNetworks %)
  catches network *holdings*, but TailScout does not build a funding
  graph or read first-funder. Fan-out into wallets RugCheck hasn't
  linked still defeats top10_holders.

### 1b. Fan-in / collection wallets
- How it works: cluster members drain SOL/proceeds into one collection
  wallet after the dump, revealing common control post-hoc.
- Evidence: Raiden fan-in signal (cluster members draining to one
  wallet); Digital Clarity case: nightly round-number sweeps of
  450-900 SOL to a staking vault.
- Detection: common destination of outbound transfers from early
  buyers within 24-72h.
- Coverage: GAP (post-hoc signal; TailScout is pre-entry screening —
  usable only as a memo caveat, not a live rule).

### 1c. Timed / same-slot coordinated buys
- How it works: cluster buys land in the same slot (~400ms) or
  consecutive slots — impossible for strangers; often via Jito bundle
  (see Area 5). brain-ai: same-slot buys sharing one Jito tip tx =
  bundle deconstruction target.
- Detection: group launch-window buys by slot; ≥2 wallets receiving
  tokens in one slot = bundle slot.
- Coverage: GAP. TailScout has no slot-level trade data (GT pool
  aggregates only).

### 1d. Wallet aging / sybil farming for launches
- How it works: wallets are created/funded in batches (e.g. six
  fake-buyer wallets created and funded within the same 41 seconds,
  first via one-use pass-throughs, then topped up directly — Digital
  Clarity case), aged briefly, reused across launches to look like
  independent "smart money".
- Evidence: Digital Clarity Analytics serial-launcher case study
  (4,331.7 SOL funded to 7 fake buyers across 172 transfers).
- Detection: wallet creation/first-funding timestamps clustered
  together; shared funder; reuse across the same creator's launches.
- Coverage: GAP (needs wallet-age/funding data TailScout doesn't fetch).

### 1e. Stealth split (hidden effective holding)
- How it works: top holder transfers tokens (non-DEX) to fresh
  wallets, which then sell via DEX — effective holding is higher than
  any single wallet shows.
- Evidence: brain-ai handbook "Stealth Split" pattern; aggregate
  split wallets into parent effective holding.
- Coverage: PARTIAL (insider_network aggregates linked networks when
  RugCheck links them; unlinked splits remain invisible).

## Area 2 — Serial deployer / creator history

### 2a. Creator-field rotation (identity evasion)
- How it works: every pump.fun launch names two wallets — the creator
  field in the coin and the wallet that signed/paid for the create.
  Serial devs rotate a fresh creator field per coin so creator-based
  checkers show a "first-time dev", while the paying wallet trades
  and sells.
- Evidence: pumpdata.fun — differed on 6,572 of 45,312 launches
  (14.5%, 24h to 29 Oct 2026); of 4,176 launches paid by wallets with
  ≥100 earlier launches, 99% named a never-traded creator; five
  biggest payers sold in 413 of 428 such coins. DEV Community method:
  dev wallet = fee payer of the tx containing `Create`; funder = SOL
  transfer minutes before; `CollectCreatorFee` signer proves nothing
  (anyone can submit it).
- Detection: key history to the paying wallet, not the creator field;
  when they differ, trust the payer's record.
- Coverage: GAP. No creator-history rule exists; RugCheck `creator` /
  `creatorTokens[]` (Scorp Labs: outcomes not included) would be
  fooled by rotation anyway.

### 2b. Serial deployer factories (repeat-rug economics)
- How it works: deployers launch tens-to-hundreds of tokens, extract
  small amounts per token (avg rug ROI ~0.7-1.2 SOL/token), abandon
  within 24h; Hydra archetype wallets fund each other pre/post launch.
- Evidence: MantuaMetrics Rugonomics (30-day scan): 154 of 2,312
  deployers launched ≥10 tokens (6.5% of wallets, ~17% of launches);
  83% of serial-deployer tokens exhibited rug behavior; >80%
  inactive/abandoned within 24h; median post-rug lifespan 1.8h.
  Veriql (7-day, 1,795 tokens): 13% from repeat creators; 99 tokens
  from creators with ≥5 others; max 63; 33 tokens from creators with
  ≥1 prior measured collapse. Scorp Labs example: 164 tokens, 163
  rugged, migration_rate 0.0061, grade F "serial_rugger".
- Detection: prior-launch count of paying wallet + prior outcomes
  (migrated vs died/rugged); burst deployment (5+ in a day), scripted
  time windows, recycled naming.
- Coverage: GAP (strongest known predictor per round-1 MemeSonar
  10,650-token data: 2x-rate 16.8% first token → 1.4% at 20+ prior).

### 2c. Dev-already-sold (dumped dev reads as clean)
- How it works: dev sells most/all of their bag early; current
  dev_holding reads low = PASS, but the exit already happened.
- Evidence: round-1 MemeSonar (dev sold: 6.6% 2x-rate vs 16.1%
  holding); round-2 Digital Clarity (first sell within 2s on >half
  the coins; 79% fully sold by creator within 10s); LabRat (of 538
  kimchi-wave coins with real trading, dev had already sold in 72%).
- Detection: creator balance history / first-sell timing vs launch;
  RugCheck creatorBalance vs initial allocation.
- Coverage: GAP. dev_holding reads current % only.

## Area 3 — Wash trading & fake volume

### 3a. Balanced round-trip wash (self-trading)
- How it works: same cluster passes supply back and forth in one pool
  to print volume and climb trending lists; buy volume ≈ sell volume
  (within a few %); top traders end the day with ~no net position.
- Evidence: Birdeye 5-signal detector (churn = top-trader buy vs sell
  within a few %); MemeSonar ("research flags differences under 5%
  between linked wallets"); round-1 Bitquery (96% of wallets both
  sides, round-trip ratio 0.95-1.00).
- Detection: per-wallet buy/sell balance; trades-per-unique-wallet;
  avg trade size; 5-second cadence regularity (bot timer).
- Coverage: GAP. buy_sell_ratio >8 catches one-sided flow only; wash
  is balanced — opposite signature. No per-wallet trade data fetched.

### 3b. Volume/liquidity turnover inflation
- How it works: printed volume is a large multiple of pool liquidity;
  ranking screeners sort by volume, so wash buys visibility.
- Evidence: Birdeye flag >~50× liquidity (1 of 5 stacked points;
  4-5 points = hard look); MemeSonar: >50× rug-score penalty, >200×
  hard warn, Kaiko >100× order-book depth; outcome data: 82% of
  5-20× band halved in 3 days vs 6% for <1× (n=248, Nov-Dec 2026);
  normal active memecoin = 1-5×.
- Detection: 24h volume / liquidity ratio — computable from GT pool
  data TailScout already fetches.
- Coverage: GAP (proxy feasible with existing data; rule not yet
  implemented).

### 3c. Wash-to-rug conveyor (wash as rug camouflage)
- How it works: seed a manual pool with real SOL (passes liquidity
  filters, authorities renounced), wash-trade with sybils to fake a
  breakout/trending, then withdraw unlocked LP 10-40 min later;
  rotate fresh deployer/hop/splitter wallets daily.
- Evidence: Andy's thoughts full trace — 28 consecutive unlocked-LP
  pulls in 15.5h, ~1,100-1,175 SOL revolving bankroll, +153.44 SOL
  net; ZELDA cycle: ~80 sybils, $735,761 wash volume in 11 min
  (1,873 swaps), then one withdraw drained 751.316 SOL → 1 lamport,
  price -84.7% in one slot. All 28 pools: RugCheck lpLockedPct=0.0%,
  score_normalised 52-69 vs 1-25 for clean graduated pools.
- Detection: lpLockedPct=0 regardless of TVL; manual CreatePool vs
  migration-program graduation; funding cluster fingerprint persists
  across rotated wallets.
- Coverage: PARTIAL. lp_locked FAIL (<50%) catches the unlocked LP;
  the wash layer itself (balanced flow, sybil count) is not detected.

## Area 4 — LP manipulation deep

### 4a. Cancelable locks (fake lock v2)
- How it works: a real lock on a legitimate locker (Jupiter Lock)
  whose creator set "who can cancel" / "who can change recipient" to
  themselves at creation; cancelling returns unvested tokens to the
  creator. Both permissions default to None and cannot change after
  creation — but the creator chooses them at creation.
- Evidence: Jupiter Documentation (official): "a lock that its
  creator can cancel at any time offers much weaker guarantees than a
  fully irreversible one, where both permissions are set to None."
  Streamflow comparison: legitimacy checklist = who can cancel, who
  audited, where public can verify (Streamflow immutable/audited;
  Jupiter/Meteora free open-source OtterSec/Sec3; UNCX Solana audit
  not confirmed).
- Detection: per-lock permission fields on the locker (cancel
  authority, recipient-change authority), cliff unlock amount
  (= full amount → everything unlocks at cliff), recipient wallet.
- Coverage: PARTIAL. lp_lock_quality reads RugCheck lockers
  (unlockDate/usdcLocked) + burned %, but not cancel/recipient
  permissions. A 100% "locked" cancelable lock can still PASS.

### 4b. Lock expiry games
- How it works: short locks (days) marketed as "LP locked ✅"; lock
  expires soon after buyers arrive; or cliff set to full amount so
  everything unlocks at once.
- Evidence: round-1 Scorplabs/Saylor (verify amount AND expiry);
  Jupiter docs cliff-amount check; Streamflow (dev supply needs
  immutable lock with no cancel rights, created within minutes;
  median rug in cited dataset over in <1h).
- Detection: earliest unlock date vs now; share of locked USD
  unlocking ≤7 days; cliff amount share.
- Coverage: PARTIAL→mostly COVERED. lp_lock_quality FAILs when >25%
  of locked USD (PROPOSAL materiality) expired/unlocks ≤7 days, PASS
  needs burned or >90-day unlock (PROPOSAL line). Cliff-amount share
  not read.

### 4c. Single-sided liquidity extraction (LIBRA-style)
- How it works: deployer adds one-sided pools containing only the
  token, simultaneously removes USDC/SOL from paired pools — net
  effect is swapping team inventory for pool reserves at ~zero
  slippage; chart only "drifts" while reserves exit.
- Evidence: Bubblemaps LIBRA playbook — ~$87M in one hour
  (148,343 SOL + 69,275 SOL + 42.79M USDC itemised); signals visible
  within 1h: 82% supply one cluster, >$25M fees in 1h from Meteora
  dynamic pools. Round-1 Chainlabs: mint/freeze revoked (cosmetic).
- Detection: pool with no quote asset (SOL/USDC reserve = 0);
  reserve_in_usd that is the token itself; fee-rate anomaly.
- Coverage: GAP. liquidity rule reads reserve_in_usd — a single-sided
  pool's reserve is the token itself and can look real.

### 4d. Manual-pool pull (hand-opened pool rug)
- How it works: deployer hand-opens a pool (not via launchpad
  graduation), keeps LP, withdraws everything minutes-to-hours later;
  fake first-minute buys (tiny, from repeat wallets) simulate demand.
- Evidence: Dexsnipe dataset — 68.1% of 2,570 hand-opened Raydium
  CPMM pools fully withdrawn (median 22.8 min; 67% ≤1h, 92% ≤24h);
  pools opened with 20-50 SOL pulled 90% of the time; mint/freeze
  checks did not stop pulls; 86% of first-60s buys from just 34
  wallets, 80% <0.005 SOL; 52/209 sampled pools never had a single
  real buyer.
- Detection: pool provenance (graduation/migration vs manual
  CreatePool); LP holder = opener; pool age vs pull timing.
- Coverage: PARTIAL. lp_locked/lp_lock_quality catch unlocked LP;
  pool provenance (manual vs graduated) is not distinguished —
  curve_stage only covers pump.fun curve state.

### 4e. Liquidity migration theft / post-migration pull
- How it works: at migration trigger, reserve is redirected instead
  of forming the AMM pool, or LP tokens are not actually
  burned/locked as advertised so the deployer pulls right after
  migration; price discontinuity at migration is arbitraged.
- Evidence: Onchain Atlas migration failure modes (theft,
  post-migration pull, front-running trigger); check: LP burned /
  timelocked / held by unaccountable address; autonomous vs
  trusted-party trigger.
- Coverage: PARTIAL (same LP rules as 4d; migration moment itself not
  monitored — TailScout is snapshot screening).

## Area 5 — pump.fun-specific

### 5a. Dev sell into bonding curve (instant exit)
- How it works: dev buys 5/6/12 SOL (~14-30% of supply) inside the
  create transaction at the lowest curve price, sells into the first
  wave of buyers, out in seconds; operator-funded "fake buyer"
  wallets buy 2-11s later so copy-trading tools see "smart money"
  (coins with fake buyers earned the launcher ~15× more).
- Evidence: Digital Clarity case — 146,731 coins by one wallet since
  Aug 2025 (~425/day); first sell <2s on >half; 79% fully sold by
  creator within 10s; outside first-60s buyers got back 22-28% less.
  LabRat: one dev launched 347 coins in 24h, dumped 339.
- Detection: creator first-sell timing; creator launch count;
  fake-buyer wallets funded together by operator.
- Coverage: GAP. curve_stage knows on-curve state; dev-sell timing
  and creator launch count are not read. (dev_holding current-% only
  — see 2c.)

### 5b. Bundled buys at launch (Jito bundles)
- How it works: creation tx + insider buys in one Jito bundle (up to
  5 txs, all-or-nothing, tipped to one of 8 tip accounts); several
  wallets receive tokens in the launch slot, hiding control in the
  holder list; later sold together or piecemeal.
- Evidence: iLoveTool4 — still-held bands (<5% minimal, 5-15% +12,
  15-30% +26, ≥30% +38 pts; ≥25% across 5+ wallets high risk);
  example 24 wallets holding 76% within 0.4s. SolBundler — 61% of
  1,300 tokens bundled, median 6 wallets in block 0, 76% of bundles
  fully sold, 23% funded mostly from a single wallet; >15% across
  several wallets = coordinated most likely. LabRat QBTC: dev sold
  6.1 SOL at 4s, bundle sold at 23s, price back at launch 38 min
  later — RugCheck rated it Good, no risks.
- Detection: group launch-window (launch slot +2) buys by slot;
  bundled-at-launch % vs still-held %; Jito tips in launch slot;
  fresh wallets funded minutes earlier from one source.
- Coverage: GAP. No slot-level data; top10 ex-pool is defeated by
  fan-out (see 1a); insider_network only catches RugCheck-linked
  networks.

### 5c. Curve sniping bots
- How it works: bots buy in the launch second paying priority fees,
  sell 5-15s later; first-minute buy counts are mostly bots (Dexsnipe:
  86% of first-60s buys from 34 wallets across 209 pools).
- Evidence: LabRat — top 1% bought in launch second, sold 5-15s
  later; buying 3s after launch lost money under all 150 exit rules
  tested; 93 in 100 normal coins dead within 3h.
- Detection: first-minute buys <0.005 SOL / from repeat sniper
  wallets = noise; tx/maker counts in first minute "tell you almost
  nothing" (Dexsnipe).
- Coverage: PARTIAL. pool_age WARN (<1h) is the only nod; buy_sell
  counts are not sniper-filtered.

### 5d. Fake graduation (wash to PumpSwap)
- How it works: volume bots round-trip to print volume/trending, but
  graduation triggers on net SOL in curve (~85 SOL), not raw volume;
  wash leaks ~19 SOL per 2,000 SOL printed to protocol fees — "more
  than a fifth of the reserves a token needs to graduate" — so pure
  wash rarely graduates; fake graduation instead uses real net buys
  from controlled wallets (see 3c manual-pool variant post-migration).
- Evidence: Streamflow — 832,941 launches (May-Jun 2026): 0.198%
  graduated within first minutes; median time to graduation 1.66 min;
  fee split 1.25% (0.30% creator / 0.95% protocol); LP burned at
  migration; BOOST takes ~20% of migration liquidity for auto-buys in
  first 5 min. LabRat: graduation ~85 SOL, <3% of active coins.
- Detection: real reserve progress vs volume counter; distinct
  independent buyers vs few coordinated wallets; holder count vs
  curve progress mismatch.
- Coverage: PARTIAL. curve_stage (BondingCurve complete flag) is
  ground truth for graduated/not; whether graduation was organic is
  not assessed.

### 5e. Graduation dump (post-migration dev bag)
- How it works: large dev bag retained through migration is dumped
  into the new AMM pool; "a large dev bag is the single biggest dump
  risk on the chart" (Streamflow).
- Detection: dev holding at migration; dev sell within minutes
  post-migration.
- Coverage: PARTIAL. dev_holding WARN/FAIL bands exist but read
  current % at screening time only.

## Area 6 — Metadata / social spoofing

### 6a. Copycat tokens (same name/ticker/logo)
- How it works: name/symbol are unregistered metadata text; within
  minutes of a token trending, dozens of same-name fakes launch on
  the same chain, some with a few thousand dollars of liquidity and
  wash volume to look tradable. Vectors: DEX search-by-name (six
  results, pick top), reply bots posting "CA:" + fake address faster
  than the real team, fake Telegram groups with pinned fake address
  (admins ban callouts), cross-chain same-name "official" launches,
  fake USDT/USDC, typo/Unicode lookalike tickers.
- Evidence: Kairyx — verify order: official website via known URL →
  pinned post/bio on verified X → docs/GitHub → launchpad page;
  cross-check ≥2, disagreement = stop; typical gap real $2M liq /
  15,000 holders vs copycat $9,000 / 120 holders (supporting signal
  only). "Names are marketing, addresses are identity."
- Detection: mint address from ≥2 official sources; duplicate
  name/symbol count on chain; holder/age gap vs the real token.
- Coverage: GAP. TailScout screens a given mint; it does not check
  whether the mint is the "real" one for its name, nor metadata
  social links against official channels.

### 6b. Mutable metadata rebrand (post-launch identity swap)
- How it works: update authority left live → name/symbol/image can be
  rewritten after buys (honest at 12:00, impostor at 12:40 — round-1
  Scorplabs); old dead token renamed to impersonate a trending one,
  arriving with long reassuring history (round-1 DolanDuck).
- Evidence: Watchtower FCR case — mint/freeze revoked, no permanent
  delegate, BUT metadata update authority active; Telegram-only
  metadata, no website/repo, no DexScreener pair; graded LIKELY FAKE
  30/100. FCR launch block: 2 wallets bought 100% (one 95%).
- Detection: metadata isMutable + update authority; metadata links
  (Telegram-only, no website) not corroborated by official site/X;
  DexScreener pair missing for a claimed-trading token.
- Coverage: PARTIAL. mutable_metadata WARN exists (RugCheck
  tokenMeta.mutable). Social-link corroboration and pair-existence
  checks do not. Interacts with pool_age: old pool + mutable
  metadata is weaker evidence than pool_age implies.

## Area 7 — Token-2022 in the wild

### 7a. Permanent delegate burn (RED incident)
- How it works: Token-2022 mint with permanent delegate retained;
  delegate signs BurnChecked/TransferChecked for any holder account
  "the same way as if the token account owner signed them" — no
  holder signature needed; owners cannot revoke the delegate.
- Evidence: Solana official docs (security warning: "A permanent
  delegate can empty any account… Reject mints with PermanentDelegate
  unless your design accounts for that authority"); CoinTeeth RED
  case (Sep 2024): victim's balance burned 7 seconds after swap;
  Beosin/PeckShield: burn others' tokens to inflate price / exploit
  DeFi protocols reading circulating supply. Solana Compass
  (on-chain, 23 Nov 2026): PYUSD/USDG/AUSD/xStocks legitimately carry
  permanent delegate (regulated issuers) — presence alone is not
  proof of scam; unknown-issuer + delegate is.
- Detection: Token-2022 mint + PermanentDelegate TLV with non-null
  delegate; post-trade burn tx signed by delegate ≠ holder.
- Coverage: COVERED. token2022_extensions FAILs on permanent
  delegate (mint_client via RPC). Caveat: no issuer allowlist —
  PYUSD-class regulated tokens also FAIL; acceptable for memecoin
  screening, note in memo.

### 7b. Transfer hook / pausable / default-frozen (sell blocking)
- How it works: TransferHook CPI to a hook program can fail sells;
  Pausable authority can pause minting/burning/transferring;
  DefaultAccountState=Frozen freezes new accounts by default.
  Extensions are pre-installed at 0%/empty by legit issuers because
  "most extensions can't be added once a token exists" — settings can
  still change later (hook program set later, fee raised later).
- Evidence: Solana extensions overview (official enum); Solana
  Compass: PYUSD hook set up but switched off (points at no program);
  Superstate fund tokens default-frozen (legit); xStocks/USDPT
  pausable (legit). Round-1 CryptRing: read state AND authority.
- Detection: hook programId non-null; pausable authority present;
  default state = frozen; authority live even when current state
  benign.
- Coverage: COVERED for current state (FAIL on hook program set,
  pausable, default-frozen). PARTIAL on latent risk: hook extension
  present with null programId but live authority to set it later is
  not separately flagged.

### 7c. Mutable transfer fee (fee raised after buys)
- How it works: TransferFeeConfig with live set-authority; fee starts
  at 0% (looks clean), raised later (2-epoch delay per round-1
  soltidy note) to confiscatory levels.
- Evidence: Solana Compass — BERN launched at 6.9% fee, read 2.69%
  on-chain 23 Nov 2026 (proves mutability both ways); PYUSD fee 0%
  "fail-safe" with authority retained.
- Detection: fee bps >0 now; fee authority live with bps=0 = latent.
- Coverage: PARTIAL. WARN >0 bps, FAIL >1000 bps (10% PROPOSAL line).
  Live set-authority at 0 bps is not flagged.

### 7d. TLV detection method (implementation ground truth)
- How it works: bare Token-2022 mint = exactly 166 bytes; owner
  `TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb` + data len >166 ⇒
  extensions present; TLV entries from offset 166 (u16 type + u16
  length, payload-only), type 0 = end sentinel.
- Evidence: Solana Bytes TLV primer (82/165/166-byte constants,
  reference walker); mint_client already parses via jsonParsed +
  base64 TLV fallback (round-1 gap-closing build).
- Coverage: COVERED (implementation exists; primer confirms layout).

---

## Updated gap list vs the 12 rules

| # | Gap | Status after round 2 | Notes |
|---|---|---|---|
| 1 | Token-2022 extensions | COVERED (knowledge + rule) | Official docs + RED incident + real-token table confirm FAIL set. Residual: latent authorities at benign state (hook null programId, fee 0 bps with live set-authority) not flagged; no regulated-issuer allowlist. |
| 2 | Creator history / serial deployer | GAP (knowledge deep, no rule) | Now precisely specified: key on paying wallet, not creator field (14.5% divergence). Needs creator-index pipeline (RugCheck creatorTokens lacks outcomes; pumpdata free tier 300 calls/day exists). |
| 3 | LP lock quality | PARTIAL | Burned/expiry covered; cancel/recipient permissions (Jupiter Lock official) not read. Cliff-amount share not read. |
| 4 | Insider/cluster networks | PARTIAL | Holdings % covered (PROPOSAL bands). Funding-graph, same-slot, wallet-age signals not fetched. Bundle still-held % (Area 5b) is the measurable upgrade. |
| 5 | Wash-trading proxies | GAP (proxy now well-specified) | Vol/liq thresholds sourced (Birdeye >50× flag; MemeSonar outcome bands). Computable from GT data already fetched. Per-wallet churn needs trade stream. |
| 6 | Mutable metadata | PARTIAL | WARN exists. Social-link corroboration (official site/X → mint binding) and DexScreener pair-existence not checked. |
| 7 | Single-sided pool | GAP (mechanism confirmed twice) | Bubblemaps + Chainlabs LIBRA; quote-reserve presence check is cheap (pool base/quote reserves). |
| 8 | Dev already sold | GAP | First-sell timing / creator balance history not fetched. |
| 9 | Pool provenance (manual vs graduated) | GAP (new, round 2) | Dexsnipe 68% pull rate on hand-opened pools vs graduations behaving differently; Andy's trace: manual PumpSwap pools are the rug vehicle. |
| 10 | Bundle still-held % | GAP (new, round 2) | Needs slot-level launch trace; thresholds sourced (iLoveTool4/SolBundler). |

## Concrete rule proposals (thresholds sourced or marked PROPOSAL)

- `wash_proxy` (upgrade of round-1 proposal, now sourced): WARN if
  24h volume / liquidity > 50× *(supported: Birdeye flag line;
  MemeSonar penalty line)*; FAIL if > 200× *(supported: MemeSonar
  hard-warn line)*. Add trades-per-unique-wallet only if GT exposes
  unique wallets; otherwise vol/liq alone. Note Birdeye: no single
  signal is proof — keep as WARN-level input to overall verdict, not
  standalone FAIL below 200×. Round-1's 3× turnover line is superseded
  by these sourced lines (3× was single-source PROPOSAL).
- `creator_history`: key on paying wallet. WARN if payer launched
  6-20 prior tokens, FAIL if 20+ *(supported: MemeSonar 2x-rate cliff;
  MantuaMetrics serial definition ≥10 with 83% rug behavior)*. FAIL
  if payer has ≥1 prior confirmed rug *(supported: MemeAssist
  blacklist practice)*. Data path: pumpdata free API (300 calls/day,
  no key) or own deployer index; RugCheck creatorTokens alone is
  insufficient (creator-field keyed, no outcomes).
- `bundle_still_held`: WARN if bundle wallets still hold 5-15%,
  FAIL if ≥25% across ≥5 wallets *(supported: iLoveTool4 bands;
  SolBundler >15% across several wallets = coordinated most likely —
  use 15% as WARN/FAIL boundary variant, mark choice)*. Needs
  slot-level launch trace (RPC getBlock on creation slot) — new data
  pipeline.
- `lp_lock_permissions`: extend lp_lock_quality — FAIL/WARN if lock
  cancel authority or recipient-change authority ≠ None *(supported:
  Jupiter official docs)*. Data path: locker program account read
  (Jupiter Lock / Streamflow) — not in RugCheck response; new fetch.
- `single_sided_pool`: FAIL if pool holds no quote asset (SOL/USDC
  reserve = 0) *(supported: LIBRA mechanics, two independent
  write-ups)*. Data path: GT pool base/quote reserve fields.
- `pool_provenance`: WARN if pool was manually created (not a
  launchpad graduation/migration) AND lp_locked < 90% *(supported:
  Dexsnipe 68% pull rate on hand-opened pools; Andy's trace manual
  PumpSwap pools lpLockedPct=0.0%)*. Data path: pool creation
  instruction/signer via RPC — new fetch.
- `dev_sold_early`: WARN if creator's first sell < 60s after launch
  or creator sold >90% of initial allocation *(first-sell timing
  supported qualitatively: Digital Clarity median exit 5-6s, LabRat
  72% already-sold; the 60s/90% lines are PROPOSAL)*. Data path:
  creator wallet tx history — new fetch.
- `token2022_latent_authority`: WARN if transfer-hook extension
  present with null programId but live hook authority, or transfer
  fee 0 bps with live set-authority *(supported as latent risk:
  Solana Compass pre-installed-at-0% pattern; BERN fee mutability)*.
  Data path: mint_client already parses extensions — read authority
  fields too.

## Honest limits
- Several datasets are self-reported by tool vendors (MemeSonar,
  MemeAssist, SolBundler, Dexsnipe, Veriql) — selected cohorts, not
  random samples; directionally strong, not ground truth.
- brain-ai handbook thresholds (30% cabal, 15% insider supply) are a
  community skill's heuristics, single-source — cited as method, not
  as validated cutoffs.
- pump.fun constants (~85 SOL graduation, 1.25% fee split) are
  secondary-sourced (official pump.fun docs not directly fetched);
  ~85 SOL corroborated on two fetched pages.
- No live testing against any token/endpoint in this round; detection
  claims are from fetched pages. verify_url.py returned 429/502/503
  for solana.com/CoinTeeth/Kairyx (fetcher-side); those pages were
  confirmed via browser fetch instead.
