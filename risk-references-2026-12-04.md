# TailScout — Token-Risk Recon References (2026-12-04)

Read-only knowledge gathering (bug-hunter recon mindset: map the attack
surface before judging; no active testing against any target). 20 new
references, 19 verified live via `verify_url.py` (HTTP 200), 1 unverified
(403, snippet only, flagged). Ledger: `risk-refs.json` (ranked: 17 secondary
at 80, 2 community at 70, 1 unverified community at 45).

TailScout's current 8 rules (rules.py): mint_authority, freeze_authority,
top10_holders (ex-pool), dev_holding, liquidity, pool_age, buy_sell_ratio,
lp_locked — plus pump.fun curve_stage in scout/memo.

Gap labels: R1 honeypot, R2 LP manipulation, R3 bundler/serial deployer,
R4 wash trading, R5 Token-2022, R6 pump.fun scams, R7 metadata spoofing,
R8 RugCheck taxonomy, R9 case studies, R10 authority tricks.

---

## R1 — Honeypot patterns on Solana

### j.tools — What Is a Honeypot Token
- URL: https://j.tools/en/blog/what-is-a-honeypot-token (verified 200)
- Technique: Solana honeypot = freeze authority kept by creator, or
  Token-2022 extensions (permanent delegate, transfer hook, near-total
  transfer fee). Buy works, sell fails.
- Detection: 5 checks — freeze authority, active Token-2022 extensions,
  whether real (non-team) holders have actually sold, liquidity reality,
  earliest-buyer behaviour.
- TailScout coverage: PARTIAL. freeze_authority FAIL exists; extension
  check and "real holders sold" check do NOT exist.

### CryptRing — Solana honeypot tokens: what 254 mints show
- URL: https://cryptring.com/learn/what-is-a-honeypot-token-solana (verified 200)
- Technique: six mint controls counted across 254 mints (17 Nov 2026):
  freeze authority, default account state, transfer hook, pausable, etc.
  Key insight: each control has a current state AND usually an authority
  that can change that state — a check must read both.
- Detection: read mint account fields + their authorities via RPC.
- TailScout coverage: PARTIAL (same as above). The state+authority
  distinction matters: e.g. transfer fee currently 0% but fee authority
  live = can be raised later (2-epoch delay per soltidy, see R5).

## R2 — LP manipulation (fake lock, withdrawal rights, locker spoofing)

### Scorplabs — Verify Locked or Burned Liquidity
- URL: https://trader.scorplabs.online/blog/verify-locked-burned-liquidity-solana-memecoin (verified 200)
- Technique: fake-lock tricks make an unlocked token look locked.
  Hierarchy: burned > long lock > short lock > unlocked. A "liquidity
  locked ✅" screenshot proves nothing; verify LP mint holders on-chain
  plus lock amount AND expiry.
- Detection: LP token holder list; lock expiry date; locker legitimacy.
- TailScout coverage: PARTIAL. lp_locked % exists (RugCheck), but
  TailScout does not read lock EXPIRY or distinguish burned vs
  time-locked. A 7-day lock at 100% currently PASSes.

### Saylor Innovations — How Rug Pulls Actually Work: Five Patterns
- URL: https://saylorinnovations.com/guides/how-rug-pulls-actually-work/ (verified 200)
- Technique: fake lock = LP tokens sent to a wallet the team controls, or
  to a "lock" contract with an undisclosed early-unlock function.
- Detection: verify lock destination + mechanism yourself; never take a
  percentage at face value.
- TailScout coverage: PARTIAL (same gap as above; RugCheck `lockers` map
  with unlockDate exists in the API response but TailScout doesn't parse it).

### SolFoundry — Solana LP Locks Explained
- URL: https://solfoundry.io/blog/what-is-liquidity-locking (verified 200)
- Technique: Meteora DAMM v2 permanent lock (position NFT flag) replaces
  LP-token burn on that venue; <90% locked = effectively unlocked;
  DexScreener can lag/misrepresent locks.
- Detection: venue-native lock flag (Meteora pool page / position NFT).
- TailScout coverage: PARTIAL. RugCheck covers Meteora lockers per its
  docs, but TailScout memos don't state lock mechanism per market.

## R3 — Bundler/sniper patterns + serial deployers

### MemeAssist — Check a Creator Wallet for Serial Rugs
- URL: https://memeassist.com/learn/how-to-check-solana-token-creator-wallet (verified 200)
- Technique: serial launcher factories. Production telemetry: 1,837
  graduations rejected for serial creators (336 creators with 50+ prior
  launches); 1 confirmed rug = permanent blacklist (53 creators, 252
  entries blocked). Honest counterpoint: dev-selling did NOT raise 24h
  death rate in their study (13.6% vs 16.0%).
- Detection: count creator wallet's prior mint creations + outcomes.
- TailScout coverage: GAP. No creator-history rule. RugCheck report has a
  Creator section (other tokens by same wallet) TailScout doesn't parse.

### MemeSonar — 7 checks from 10,650 tokens
- URL: https://memesonar.app/blog/how-to-spot-a-rug-pull (verified 200)
- Technique/data: 2x-rate by creator's previous launches — first token
  16.8%, 1-5 prior 9.2%, 6-20 prior 3.8%, 20+ prior 1.4% (n=10,650,
  Oct 2026). Dev already sold: 6.6% vs still holding 16.1%. Dev moving
  >90% of tokens out to fresh wallets flagged as hidden-share pattern.
- Detection: prior-launch count; dev sold/moved-out share.
- TailScout coverage: GAP (creator history). dev_holding reads current
  % only — a dev who already dumped reads as low holding = PASS.

### Sybil detection skill (agiprolabs)
- URL: https://akshatnaruka.github.io/aidentity/skills/agiprolabs-claude-trading-skills/sybil-detection/ (verified 200)
- Technique: coordinated wallet clusters. Thresholds: 3+ holders funded
  from same source = cluster; funding within 24h of creation = high
  suspicion; identical funding amounts = automated distribution;
  same-slot buys = coordinated, same-transaction = bundled.
- Detection: funding-graph 1-2 hops, co-trade slot windows, bundle ratio.
- TailScout coverage: GAP. RugCheck insiderNetworks (trade/transfer)
  exist in the API but TailScout doesn't surface them in rules/memos.

### NFT Venue Ledger — Slot-0 sniper bundle telemetry (UNVERIFIED, 403)
- URL: https://nftvenueledger.com/protocols/meme-token-bonding-curve-sniper-bundles-rug-pull-telemetry (403 on fetch; snippet only — do not cite as proof)
- Technique (snippet): Jito bundle at creation slot — 25 fresh wallets
  buy ~78% of curve supply, fan out 3 hops so top holder reads 1.8%,
  wash to graduation, synchronized dump.
- TailScout coverage: GAP, and note the attack directly defeats
  top10_holders + dev_holding as currently implemented (fan-out).

## R4 — Wash trading / fake volume

### Bitquery — Three Wallets Are Inflating Solana Volume
- URL: https://bitquery.io/blog/solana-volume-numbers-are-a-lie (verified 200)
- Technique: one funder seeded 200 bots with exactly 0.5 SOL each in a
  52-second burst; OpenLie: $532k volume from 233 wallets / 40,523
  trades, 96% of wallets bought AND sold, round-trip ratio 0.95-1.00,
  avg trade $13.14.
- Detection: round-trip ratio per wallet, trades-per-trader, avg trade
  size, shared funder.
- TailScout coverage: WEAK. buy_sell_ratio >8 catches one-sided flow,
  but wash flow is balanced (~1.0) — the opposite signature. No
  volume/liquidity turnover check, no round-trip check.

### PumpView — Wash Score detection
- URL: https://www.pumpview.fun/blog/pumpview-wash-trading-detection-solana-dex (verified 200)
- Technique/detection: 4-signal model — same-wallet round-trips (40%),
  top-5 wallet volume concentration (25%), repeat frequency (20%),
  unique wallet count (15%); 50%+ = heavy wash. Needs per-trade stream
  (60s window) TailScout doesn't have; but volume/liquidity and
  txns-per-unique-wallet proxies are computable from GT pool data.
- TailScout coverage: GAP (proxy version feasible).

## R5 — Token-2022 malicious extensions

### dev.to — Token-2022 Traps That Drain AI Trading Agents
- URL: https://dev.to/mrwizardlyloaf/token-2022-traps-that-drain-ai-trading-agents-and-how-to-screen-them-33bo (verified 200)
- Technique: permanentDelegate (move/burn your tokens), transferHook
  (sell can fail), pausable, nonTransferable (permanent honeypot),
  defaultAccountState=frozen. None visible on chart/token page; all in
  mint account via getAccountInfo.
- TailScout coverage: GAP. GT token/info does not surface extensions;
  RugCheck Token Overview does (per PumpStriker) but TailScout doesn't
  parse it. This is the single largest rule gap: a Token-2022 mint can
  pass all 8 current rules and still be unsellable.

### The Onchain Diary — Token-2022 Scams: 5 Extensions
- URL: https://theonchaindiary.com/articles/token-2022-extensions-solana/ (verified 200)
- Technique: revoked mint/freeze says NOTHING about permanent delegate,
  transfer hook, default-frozen — separate authorities on separate
  extensions. Common rug checklists report "safe" for hooked mints.
- TailScout coverage: GAP (same as above).

### PumpAPI — How to filter scam tokens
- URL: https://pumpapi.io/tutorials/detect_scam_tokens (verified 200)
- Technique: transferFeeConfig = most common Token-2022 scam; also
  memoTransfer, cpiGuard, confidentialTransferFeeConfig rated high risk.
  Check `tokenExtensions` array; dangerous extension on unknown token
  ≈ scam.
- TailScout coverage: GAP (same). Note their claim that pump.fun/Bonk
  launchpad tokens need no extension check — pump.fun mints are classic
  SPL, so extension risk concentrates in non-launchpad pools.

## R6 — pump.fun-specific scams

### OAK — Pump.fun bonding-curve rug-pull cohort
- URL: https://onchainattack.org/document/examples/2024-2025-pump-fun-bonding-curve-rug-cohort/ (verified 200)
- Technique/data: Solidus Labs 2025 — 98.6% of pump.fun tokens collapsed
  (pump-and-dump or rug); 93% of Raydium pools showed soft-rug traits;
  "Rug Republic" 12 wallet clusters ≈ 82% of liquidity drains across
  ~20% of creations, ~$4.2M extracted.
- TailScout coverage: curve_stage exists (ground truth flag). Dev-sell
  pattern + cluster reuse across launches NOT covered (see R3).

## R7 — Metadata/social spoofing

### Scorplabs — Verify a Solana Contract Address
- URL: https://trader.scorplabs.online/blog/verify-solana-contract-address-fake-tokens (verified 200)
- Technique: name/symbol/image are cloneable metadata strings; vanity
  address prefixes grindable; `isMutable` + live update authority =
  brand can be rewritten after you looked (honest at 12:00, impostor
  at 12:40).
- Detection: mint-address identity; metadata isMutable/updateAuthority.
- TailScout coverage: GAP. No mutable-metadata rule (candidate already
  noted in references-extra 1.1/7.2; RugCheck flags it, BONK has it —
  warn-level, not fail).

### DolanDuck — Ticker Collisions
- URL: https://dolanduck.io/blog/memecoin-ticker-collision-fake-tokens/ (verified 200)
- Technique: metadata swap — old dead token renamed to impersonate a
  trending one, arriving with a long reassuring history. Age is only
  evidence when metadata has been immutable.
- TailScout coverage: GAP, and it interacts with pool_age: an old pool
  + mutable metadata is weaker evidence than pool_age implies.

## R8 — RugCheck risk taxonomy (deep-dive)

### PumpStriker — How to Read a RugCheck Report
- URL: https://pumpstriker.fun/answers/how-to-read-a-rugcheck-report (verified 200)
- Taxonomy: report sections — Risks (named, warn/danger), Token
  Overview (mint/freeze/metadata authority + Token-2022 fields:
  permanent delegate, transfer fee, pause authority, default account
  state, non-transferable), Markets & lockers (lock %, next unlock
  date), Holders (known accounts labelled), Insiders (linked wallet
  networks + holdings), Creator (balance + other tokens created).
  Hard stops: live mint/freeze, creator rug history, permanent
  delegate, large LP unlocked.
- TailScout coverage: TailScout parses only lp_locked_pct + topHolders
  from RugCheck. Risks[], insiders, creator, lockers/unlock dates,
  Token-2022 overview fields are all fetched-or-fetchable but unused.

## R9 — Known rug case studies

### Chainlabs — $LIBRA Rug Pull Re-Verified
- URL: https://chainlabs.ai/insights/libra-re-verified (verified 200)
- Case: LIBRA (Feb 2025) — mint/freeze authority REVOKED (cosmetic);
  extraction ran through single-sided Meteora pools (only LIBRA, no
  real asset); 82% supply in one cluster; 74 sniper wallets bought
  $13.5M around the endorsement tweet; ~$87-107M pulled.
- Lesson for TailScout: authority rules are necessary, not sufficient.
  Single-sided pool (no quote asset) + cluster concentration are the
  signals that would have caught LIBRA. TailScout's liquidity rule
  reads reserve_in_usd — a single-sided pool's reserve is the token
  itself, so the figure can look real while being extractable.

## R10 — Authority re-enable / transfer tricks

### Alchemii — Transfer Mint Authority: Move vs Revoke
- URL: https://www.alchemii.io/blog/transfer-mint-authority-solana (verified 200)
- Technique: SetAuthority with Some(pubkey) MOVES authority instead of
  revoking — "authority transferred to multisig" can be a single-key
  EOA in disguise (rug vector merely relocated). Any active authority
  on a memecoin = yellow flag.
- TailScout coverage: COVERED for mint/freeze (any non-null = FAIL,
  regardless of holder). Extension authorities (fee authority, hook
  authority, pause authority) are the uncovered analogue — see R5.
  Note: a revoked (null) authority cannot be re-enabled on Solana —
  SetAuthority to None is final for mint/freeze; the "re-enable" risk
  lives in extension authorities that were never revoked.

---

## Rule gaps found (ranked by importance)

1. **Token-2022 extensions (R5/R1)** — permanent delegate, transfer
   hook, pausable, non-transferable, default-frozen, transfer fee.
   A mint can pass all 8 current rules and be unsellable. Data path:
   RugCheck Token Overview fields and/or RPC getAccountInfo on mint.
2. **Creator history / serial deployer (R3)** — strongest single
   predictor in MemeSonar's 10,650-token data (16.8% → 1.4% 2x rate).
   Data path: RugCheck Creator section (other tokens by wallet).
3. **LP lock quality (R2)** — burned vs time-locked vs expiry date;
   100% locked for 7 days currently PASSes. Data path: RugCheck
   lockers map (unlockDate) already in API response.
4. **Insider/cluster networks (R3)** — fan-out defeats top-10/dev
   rules; RugCheck insiderNetworks (trade = wash, transfer = fake
   holders) fetched but unused.
5. **Wash-trading proxies (R4)** — balanced round-trip flow passes
   buy_sell_ratio; volume/liquidity turnover + trades-per-wallet
   proxies computable from GT data already collected.
6. **Mutable metadata / update authority (R7)** — impersonation +
   metadata-swap; interacts with pool_age. Warn-level (BONK has it).
7. **Single-sided pool (R9 LIBRA)** — reserve figure can be the token
   itself; check quote-side reserve presence.
8. **Dev already sold / moved out (R3)** — dev_holding reads current
   %; a dumped dev reads as PASS. Needs creator-balance history or
   RugCheck creatorBalance vs initial.

## Suggested new rules (thresholds marked by support)

- `token2022_extensions`: FAIL if permanentDelegate, nonTransferable,
  defaultAccountState=frozen, or pausable present; FAIL/WARN if
  transferHook programId set; WARN if transferFee > 0, FAIL if fee
  > 10% *(fee threshold is a PROPOSAL — sources say "near-total"/
  "very high" without a number; 10% is our proposal, not sourced)*.
- `creator_history`: WARN if creator launched 6-20 prior tokens, FAIL
  if 20+ *(supported: MemeSonar 2x-rate cliff at 20+; MemeAssist
  rejects serial creators, 50+ = factory)*. Prior confirmed rug =
  FAIL *(supported: MemeAssist blacklist practice)*.
- `lp_lock_quality`: PASS only if burned/permanent or lock expiry
  > 90 days; WARN 30-90 days; FAIL < 30 days or unlocked portion
  > 10% *(90-day line is a PROPOSAL — sources say "meaningful
  duration"/"3+ months minimum" (OpenLiquid guide); treat as proposal
  until cross-checked)*.
- `insider_networks`: WARN if any RugCheck insider network holds
  > 10% combined, FAIL > 30% *(PROPOSAL thresholds — sources define
  network types but no holder-share cutoffs; align with top-10 bands
  for consistency, label as proposal)*.
- `wash_proxy`: WARN if 24h volume / liquidity > 3x with buy/sell
  ratio near 1 *(PROPOSAL — IVY case showed 3.5x turnover as wash
  signature in one forensic report; single-source, label proposal)*.
- `mutable_metadata`: WARN if metadata isMutable/update authority
  live *(supported as warn-level: RugCheck flags it; BONK counterexample
  against FAIL)*.
- `single_sided_pool`: FAIL if pool holds no quote asset (SOL/USDC
  reserve = 0) *(supported by LIBRA case mechanics)*.

## Honest limits
- NFT Venue Ledger source unverified (403) — its slot-0 numbers are
  snippet-only and must not be cited as proof.
- MemeSonar/MemeAssist datasets are self-reported (selected cohorts,
  not random samples) — directionally strong, not ground truth.
- No live testing was done against any token or endpoint in this round;
  all detection claims are from fetched pages.
