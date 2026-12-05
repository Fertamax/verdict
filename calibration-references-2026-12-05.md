# Calibration references: how established platforms avoid "everything fails"

Date: 2026-12-05. Context: Verdict's 29-rule engine FAILed 70 of 70 sampled tokens
(including BONK, WIF, JUP, USDC-class majors). Diagnosis in
`verdict-calibration-2026-12-05.md` found three layers: aggregation (PASS requires
29/29 with zero unknowns), calibration blockers (LP lock double-counted,
concentration triple-counted, size-blind dev-sold), and working trap-class rules.
This round gathers how Nansen and other checkers aggregate verdicts, so the
calibration decision (Option A in the diagnosis) rests on published methods, not
taste. Public sources only; every URL below was fetched and confirmed to load on
2026-12-05 unless marked otherwise.

Gap labels used in the ledger: C1 verdict aggregation, C2 holder concentration
ex-infrastructure, C3 bundle context, C4 wallet labeling / smart money.

## 1. Nansen

### 1.1 Smart Money labeling methodology
Source: https://academy.nansen.ai/articles/2132837-smart-money-101 (official,
updated 2026-11-26) and https://nansen.ai/post/what-is-smart-money-in-crypto-a-detailed-look-into-our-methodology (official).

- Two workflows: manual identification (expert analysis) and automated
  identification (predefined criteria). Smart Money = institutions/funds/whales
  plus top-performing onchain participants, ranked within activity categories
  (DEX trading, yield farming) by PnL, ROI, win rate.
- Timeframe labels: 30D / 90D / 180D / All-Time Smart Trader with different bars
  (short-term: higher win rate, lower profit threshold; long-term: higher profit
  requirement, greater token diversity). Counts are small on purpose (about 200
  addresses for 30D, about 850 all-time).
- Criteria families: core performance (minimum win rates, ROI, realized profit),
  trading diversity (number of profitable tokens, portfolio composition),
  consistency (performance through downturns).
- Verdict can adopt: labeling is editorial + heuristic, never fact. Nansen
  itself separates fact-grade labels (exchanges, bridges, treasuries) from
  heuristic cluster labels and editorial Smart Money labels. Our holder panel
  already follows this: labels only where derivable, identity never guessed.
  A "smart money present" signal needs a track-record method like this one;
  without it, presence claims would be fabricated.

### 1.2 Token God Mode holder analysis
Source: https://academy.nansen.ai/en/articles/0479852-how-to-use-token-god-mode-to-compare-holder-distribution (official, updated 2026-11-26) and
https://academy.nansen.ai/en/help/articles/1129448-detecting-accumulation-patterns-in-token-god-mode (official).

- Workflow: compare percent held by top 5 / 10 / 20 wallets, track whether
  distribution is improving or worsening over time, use the Nansen Distribution
  Score on the Holders tab. A 16-24 score range is described as healthy;
  avoid overly concentrated top holders. Bullish setup described as Smart Money
  and whales accumulating, exchange balances dropping, healthy distribution
  (under 40% in top 3 wallets).
- Nansen's Solana framework article states the same band we use: healthy tokens
  show top 10 holding under 40% of supply.
- Key difference from Verdict: Nansen does not issue a PASS/FAIL verdict at all.
  It presents labeled holder cohorts (Smart Money, Whales, Public Figures,
  Exchanges, Team/Vesting) and flows, and leaves the decision to the reader.
  Concentration is read per cohort, so exchange custody does not pollute the
  "who can dump" number.
- Verdict can adopt: cohort-split concentration (exchanges and pools separated
  before any concentration verdict), and trend-over-time instead of a single
  snapshot where data allows. The "no verdict, evidence only" stance is not
  available to us (Verdict's product is the verdict), but cohort separation is.

### 1.3 What Nansen does not publish
Distribution Score formula and Smart Money thresholds are not fully disclosed
("exact calculation is not publicly disclosed to prevent gaming" is Jupiter's
phrasing for its own score; Nansen similarly publishes criteria families, not
numbers). Treat Nansen bands as directional references, not copyable thresholds.

## 2. How other checkers aggregate verdicts

### 2.1 RugCheck: additive weighted score, three bands, allowlist exemptions
Sources: https://trader.scorplabs.online/blog/rugcheck-score-explained-solana
(secondary, API observed 2026-08-12), https://fluxrpc.com/docs/rugcheck
(secondary docs), https://wiki.bitsy.services/wiki/economics/defi/token-false-alarms/liquidity-and-holders/ (secondary, read 2026-08-31).

- Every risk carries points; the raw score is an unbounded sum, normalized to
  0-100 for display. Bands: Good under 1,000 raw (about 21 normalized),
  Warning 1,000-5,000 (about 21-40), Danger over 5,000 (over about 40).
  Lower is safer.
- Weights are wildly unequal by design: live mint authority 50,000 points,
  freeze authority 25,000, mutable metadata 100, single-holder ownership costs
  the holder's basis points. One trap-class flag can push a token to Danger
  alone; soft flags accumulate slowly. This is the critical-vs-soft split
  implemented as arithmetic.
- Allowlist exemptions exist: USDC scores 1 despite live mint/freeze powers,
  because regulated stablecoins are exempted; mSOL scores 71 for mint authority
  it structurally needs. The scanner knows context classes.
- Calibration warning from the bitsy wiki: RugCheck's own lpLockedPct reads
  under 25% for BONK and under 2% for JUP, PYTH, W, RENDER, mSOL, exactly zero
  for USDC (scored 1). Any consumer rule of the form "require N% of liquidity
  locked" is stricter than the scanner supplying the number and fails almost
  every established token. This is our lp_locked blocker, documented externally.
- False positive documented in a public repo (verified live probes 2026-08-23):
  BONK scores 96/100 risk because the raw score sums per-market rows, so a
  token on many pools accumulates the same risk repeatedly. Lesson recorded
  there: never gate a decision on any vendor's composite score; read the
  underlying fields. Verdict already does this (we read fields, not scores).
  Source: https://github.com/maxxmonderoy/meme-coin-/blob/HEAD/CLAUDE.md
- Head-to-head evidence: Unhosted vs RugCheck on the same 37 new tokens
  (2026-10-21): RugCheck rated RAY DANGER (score 15,646) while rating five
  other majors GOOD; of 12 tokens that went bad within 7 days RugCheck had
  warned on 3. Source: https://www.unhosted.ai/compare/unhosted-vs-rugcheck
  (vendor-run test, read as evidence not verdict).

### 2.2 GoPlus-based scoring: critical = 100 points, positive signals subtract
Source: https://docs.fibrous.finance/fibrous-solutions/fibrous-interface/token_security (integrator docs built on GoPlus Token Security API).

- Critical risks (honeypot, hidden owner, can-take-back-ownership, 100% taxes)
  each contribute 100 points alone: one critical flag puts the token in
  CRITICAL_RISK (100+) by itself.
- Graded taxes: over 15% = 50 (HIGH), 5-15% = 30 (MEDIUM), 0-5% = 10 (LOW).
- Positive signals subtract points: renounced ownership -50, non-modifiable
  anti-whale -10. Bands: 0-19 SAFE_TO_TRADE, 20-49 MEDIUM_RISK, 50-99
  HIGH_RISK, 100+ CRITICAL_RISK, plus a curated VERIFIED tier.
- Verdict can adopt: the critical-flag-alone-decides pattern (our Option A
  trap-class list) and graded rather than binary bands for continuous signals
  like taxes/fees. Positive-signal offsets are a design choice we have not
  used; they let a token with one soft flag still land in a low band.

### 2.3 Jupiter: holistic verification, criteria balance each other
Source: https://docs.jup.ag/user-docs/launch/vrfd/token-verification (official).

- "Token verification is a holistic evaluation. No single metric is looked at
  in isolation. The criteria balance each other, and expectations can vary
  depending on the token's age, category (e.g. stablecoin, utility token), and
  the strength of other metrics."
- Criteria: market cap, Organic Score (undisclosed formula), token holders
  (distribution quality over raw count), ticker uniqueness, social support
  (most important), onchain liquidity (locked liquidity counted).
- Hard preconditions still exist underneath (revoked mint/freeze authority,
  on-chain metadata, active pool) per ecosystem guides; the holistic layer
  sits on top of a small set of non-negotiables.
- Verdict can adopt: age/category-conditioned expectations. Our holder_count
  and lp_locked rules fail fresh and established tokens for opposite structural
  reasons; Jupiter's model conditions the bar on token age and category
  instead of one absolute band for all.

### 2.4 SolSniffer: proprietary weighted composite, findings shown
Source: https://solanacompass.com/projects/solsniffer (secondary review, checked
2026-11-15).

- Snifscore 0-100, higher is safer, from 18+ indicators (authority, LP lock,
  holder concentration, metadata, deployer). Formula and weights are
  proprietary; the audit page lists which checks fired so users see what
  dragged the score down, but cannot rebuild the number.
- Pattern: score + itemized findings. Verdict can adopt the presentation
  (already have itemized rules) but should NOT adopt undisclosed weights:
  our differentiation is published rules and thresholds.

### 2.5 Bubblemaps: concentration after removing infrastructure, clusters as entities
Sources: https://solscanner.org/reviews/bubblemaps (secondary review),
https://uwuu.ai/blog/bubblemaps-review (secondary, wiki-based).

- Score 0-100 (higher = more decentralized) over the top 250 holders,
  excluding exchanges, DEX pools and contracts. More and larger clusters push
  the score down; one cluster holding the whole supply lands near zero. The
  score can be null when the algorithm does not apply (an honest "unknown").
- Entity-level metrics: top_10_adjusted counts the ten largest entities where
  an entity is a lone holder or a cluster, after exchanges and DEXes are
  ignored; bundles = supply in the ten largest clusters only (a lone whale is
  not a bundle); fresh_wallets = supply in wallets younger than 10 days;
  Gini, HHI and Nakamoto coefficient published alongside.
- Documented limit: anything the detector misses does not affect the score, so
  a carefully distributed token scores as well distributed. Clusters are where
  investigation starts, not proof of common ownership.
- Verdict can adopt: entity-adjusted top-10 (merge known clusters before
  ranking), fresh-wallet supply share as a separate signal, and the null-score
  honesty pattern (matches our UNKNOWN).

### 2.6 TokenSniffer (EVM): published absolute thresholds, human override
Sources: https://wiki.bitsy.services/wiki/economics/defi/token-false-alarms/liquidity-and-holders/ (secondary),
https://github.com/soliduslabsexternal/tokensniffer-skills/blob/HEAD/SKILL.md (official skill repo).

- Publishes absolute fail thresholds: creator/owner/any wallet at 5%+ of
  supply fails; under 95% of liquidity locked or burned fails. Score 0-100,
  bands low 85+, medium 60+, high below 60.
- Score is forced to 0 for flagged scams (automatic or moderator decision): a
  human/allowlist override sits above the arithmetic.
- Cautionary tale for Verdict: absolute thresholds with no context classes are
  exactly what makes "everything fails" on established tokens (a vesting
  contract, treasury or staking contract is "a wallet" to the test). This is
  the anti-pattern our diagnosis found in our own lp_locked rule.

### 2.7 DexScreener: no verdict, partner flags, paid visibility separated
Source: https://solanacompass.com/projects/dex-screener (secondary review).

- DexScreener issues no safety verdict. Security warnings come from partners
  (GoPlus, QuickIntel, TokenSniffer) surfaced inline; tokens flagged by
  partners cannot be boosted. Trending score blends trading, attention and
  trust inputs with unpublished weights; boosts are paid multipliers and are
  not safety checks.
- Verdict can adopt: nothing structural (different product), but the
  separation principle matters for our own copy: visibility signals (trending,
  volume) must never read as safety signals in our UI.

## 3. Holder concentration methodology (ex-infrastructure)

Sources: https://j.tools/en/blog/how-to-read-token-holder-distribution
(reviewed 2026-08-05), https://ratekite.com/guides/holder-concentration
(updated 2026-10-06), https://cryptouniversity.network/guides/how-to-check-token-ownership-concentration.

- Consensus method: compute top-10 over "real wallets" after excluding the
  liquidity pool and exchange wallets. j.tools working bands on that basis:
  under 15% wide, 15-30% common zone, 30-50% significant, over 50% a few
  parties control the exit; flag any single non-pool non-exchange wallet over
  5% separately.
- RateKite graded points (pools excluded): top-10 over 25% adds 6 points,
  over 40% adds 12, over 60% adds 20; largest holder over 5% adds 3, over 10%
  adds 8, over 25% adds 15. Missing holder data adds no points and shows as
  not available (unknown adds nothing, coverage reported separately).
- Excluding protocol-controlled addresses changes HHI by a median factor of
  2.3x (altcoininvestor summary of concentration research), which quantifies
  why raw top-10 misleads.
- Verdict status: our RugCheck path already excludes AMM/LOCKER/BURN + market
  accounts (diagnosis quantified median 2.8pp, max 57.6pp gap). Remaining gap
  is exchange custody wallets, which no free complete label source covers.
  RateKite's "unknown adds nothing" is a calibration choice worth noting
  against our "unknown blocks PASS" aggregation.

## 4. Bundle context (not every bundle is a trap)

Sources: https://www.pumppill.org/learn/bundles-can-they-get-out (fetched
2026-12-05; scan data over 18,211 launches), https://talk.markets/t/bundles-on-solana-explained/5753 (community FAQ),
https://bitquery.io/investigations/solstice-memecoin-bundling (case study).

- Base rate: 85% of scanned Solana memecoin launches had a coordinated cluster
  buying in the first slot; 62% had a cluster holding over half the supply.
  If "bundled" meant walk away, there would be nothing left to trade. Bundle
  presence alone cannot be a FAIL condition at that base rate.
- What separates runners from collapses in their data is not supply share but
  exit capacity: whether the cluster can already sell at a profit (breakeven
  market cap vs current cap) and whether outside demand exists. Clusters that
  dumped into real demand appear in every big runner; collapses are the same
  mechanic with nobody underneath. "The bundle's behaviour follows demand; it
  does not create it." They found no documented case of a team bundling to
  block snipers then vesting with a good outcome (counterpoint to the
  floor-keeping thesis, stated honestly).
- Community guidance (talk.markets): bundling is not always bad, only if they
  sell/kill the token; supply held in the right hands can be a good sign;
  automated detection misclassifies, human judgement required.
- Solstice case (Bitquery, checking a Bubblemaps X thread): one 542-wallet
  cluster created and bought five promoted coins; dev wallets took 51.8% at
  launch and sold within half an hour. Shows the harmful pattern is
  concentration + fast coordinated exit, not bundling per se.
- Verdict status: bundle_still_held is not a PASS blocker in our sample (28
  pass / 4 warn / 1 fail of 33 applicable; the one FAIL, ANSEM, is genuine
  supply control). Diagnosis proposal (FAIL only when 25%+ held AND
  concentrated; WARN when dispersed) aligns with this literature. The
  breakeven/exit-capacity framing is a candidate future signal, not a current
  rule input.

## 5. X / Twitter findings

Direct X search via web search returned no usable public posts (site:x.com
query returned zero results; X content is largely login-walled to search
indexers). What surfaced instead, via secondary reporting of X threads:

- Bubblemaps' Solstice thread on X (26 Oct 2026), independently checked by
  Bitquery against its own Solana data: thread held up, one detail wrong.
  https://bitquery.io/investigations/solstice-memecoin-bundling
- No public X discussion of token-checker calibration (score bands, false
  positives) was retrievable without login. Recorded as an open gap, not
  filled with guesses.

## 6. What Verdict can adopt (mapped to the diagnosis)

1. Critical-vs-soft arithmetic (RugCheck weights, GoPlus 100-point criticals):
   trap-class flags decide FAIL alone; soft flags accumulate. This is Option A
   in the diagnosis, now with two published precedents.
2. Age/category-conditioned bars (Jupiter holistic model): holder_count and
   liquidity expectations conditioned on token age; established-token classes
   (stablecoins, LSTs) get context notes instead of structural FAILs. RugCheck
   does this via allowlists; we can do it via labeled context classes, never
   silent exemptions.
3. Entity-adjusted concentration (Bubblemaps top_10_adjusted, j.tools real
   wallets): keep ex-pool, add cluster merging where RugCheck insider networks
   already identify clusters, keep exchange-custody gap disclosed.
4. Unknown adds nothing, coverage reported (RateKite): alternative to
   "unknown blocks PASS". If adopted, PASS copy must state coverage (rules
   answered of 29) so a thin-data PASS cannot masquerade as a full PASS.
5. Bundle = context, not verdict (PumpPill base rates, talk.markets): FAIL
   only on concentration + control pattern; dispersed bundles WARN. Breakeven
   framing as future research.
6. Never gate on a vendor composite (public repo lesson): already our
   practice; keep reading fields, keep our own published thresholds.
7. Positive offsets (Fibrous/GoPlus): optional; renounced authorities already
   PASS their own rules, so offsets would double-count. Not recommended.

## 7. Gap table after this round

| Gap | Status | Moved by |
|---|---|---|
| C1 verdict aggregation (everything FAILs) | Open, decision pending (Option A) | RugCheck bands, GoPlus criticals, Jupiter holistic, TokenSniffer anti-pattern |
| C2 holder concentration ex-infrastructure | Partial (ex-pool done; exchange custody gap documented) | j.tools, RateKite, Bubblemaps top_10_adjusted, Nansen cohorts |
| C3 bundle context | Partial (proposal in diagnosis; breakeven framing new) | PumpPill, talk.markets, Bitquery Solstice |
| C4 smart money labeling | Reference only (no free label source; method documented) | Nansen Smart Money 101, Token God Mode |
| X calibration discussion | Open (not retrievable without login) | Bitquery secondary report only |

Feed into backtest: the backtest task (rug vs survivor) can use RugCheck's
published weights and the bitsy wiki majors table (RENDER 76, mSOL 71, JTO 30,
BONK/JUP/PYTH/W 7, USDC 1, read 2026-08-31) as external reference points for
what established tokens score under a weighted system, and the Unhosted
head-to-head as a warning that even calibrated scores miss most 7-day rugs.
No code changed in this round.
