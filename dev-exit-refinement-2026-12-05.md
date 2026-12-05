# Dev-exit refinement analysis (2026-12-05)

Analysis only. No code changed. User decides.

Question: should `dev_already_sold` demote from critical FAIL to WARN when the
dev bought a material launch share (>=10%), fully exited (>=90% gone), but the
token demonstrably kept running and distributed afterwards? The user's
argument: a dev who no longer holds cannot dump; if the token survived and
distributed, holders are clean of dev overhang.

## 1. Current rule

`dev_already_sold` (critical class under A2): FAIL when initial launch share
>=10% and >=90% of it is gone (size gate, PROPOSAL). WARN at >=90% gone under
the size gate, or >=50% gone. The rule reads launch history only; it does not
look at the token's present state.

## 2. Cases where the rule FAILs (all datasets)

Backtest rugs (10): dev_already_sold FAILs on CAR, AnthropicAI, HEHE.
Backtest survivors (12): no dev_already_sold FAILs (rule mostly not
applicable or PASS).
70-token sample: no dev_already_sold FAILs recorded in the saved per-rule run
(the FAILs appear in the A2 validation fresh set instead).
A2 validation fresh set (24): dev_already_sold FAILs on QI, ACT, Suzy, ANSEM.

Context per case (live re-checks 2026-12-05, Railway build; CAR/AnthropicAI/
HEHE also in backtest-results.json):

| token | set | dev initial -> now | holders | liquidity | pool age | top10 ex-pool | single holder | bundle still held | creator history | wash churn |
|---|---|---|---|---|---|---|---|---|---|---|
| CAR | rug (disputed, -97% in a day) | 79.3% -> 0.20% | 16,555 | $136,494 | 15,927h | 42.4% FAIL | 21.6% WARN | 79.3% FAIL (1 buyer) | PASS (1 prior) | unknown (no trades sampled) |
| AnthropicAI | rug (creator dumped in 7 min) | 79.3% -> 0.00% | 52 | $1,421 | 529h | 6.8% PASS | 1.8% PASS | 79.3% FAIL (1 buyer) | PASS (1 prior) | unknown |
| HEHE | rug set | 11.1% -> 0.00% | 28 | $1,043 | 48.5h | 0.1% PASS | 0.0% PASS | 11.1% WARN (32 buyers) | PASS (1 prior) | unknown |
| QI | fresh, alive, mcap ~$3M (user-reported) | 79.3% -> 0.00% | 9,039 | $118,946 | ~37h at v5 capture | 24.2% WARN | PASS (from v5 capture rules) | not flagged in v5 summary | FAIL (50 prior launches) | PASS (v5 capture) |
| ACT | fresh, established (Oct 2024) | 12.6% -> 0.00% | 40,093 | $1,007,808 | 18,650h | 75.7% FAIL | 41.1% FAIL (critical) | 13.6% WARN (4 buyers) | PASS (1 prior) | PASS 24.9% |
| Suzy | fresh, ~1 day old | 69.0% -> 0.06% | 1,318 | $30,254 | 25.4h | 18.9% WARN | 3.5% PASS | 0.7% PASS (4 buyers) | FAIL (21 prior, 20 graduated) | PASS 11.1% |
| ANSEM | fresh set (Jun 2026) | 79.2% -> 0.00% | 153,239 | $595,514 | 4,121h | 58.0% FAIL | 49.2% FAIL (critical) | 65.0% FAIL (2 buyers) | FAIL (488 prior launches) | unknown |

The critical observation: "dev bought ~79% at launch" is the pump.fun
bundle-record default shape (the launch bundle took 79.3% in CAR, AnthropicAI,
QI, ANSEM alike). What separates the dead rugs from the alive tokens is not
the dev exit itself; it is what the token looks like now.

## 3. Proposed demotion conditions (PROPOSAL)

Demote dev_already_sold FAIL -> WARN ("dev fully exited; token distributed
since") only when ALL of the following hold, from data already fetched:

1. holder_count >= 1,000 (PROPOSAL). Rationale: distribution breadth.
2. liquidity >= $50,000 (PROPOSAL). Rationale: outside demand exists now.
3. pool age >= 24h (PROPOSAL). Rationale: survived past the launch window.
4. top10 ex-pool <= 30% OR single_holder <= 25% with no critical single-holder
   fail. Rationale: supply is not re-concentrated in one wallet.
5. bundle_still_held is not FAIL. Rationale: the launch cluster is not still
   sitting on a concentrated majority (exit capacity already exercised or
   dispersed).

FAIL stays when any condition fails (dead/thin/re-concentrated token).

## 4. Simulation: old vs new

| token | old dev_already_sold | conditions met? | new | overall verdict old -> new |
|---|---|---|---|---|
| CAR (rug) | FAIL | holders yes, liq yes, age yes, top10 42.4% no, bundle FAIL no | FAIL (kept) | FAIL -> FAIL |
| AnthropicAI (rug) | FAIL | holders 52 no, liq $1.4k no, bundle FAIL no | FAIL (kept) | FAIL -> FAIL |
| HEHE (rug set) | FAIL | holders 28 no, liq $1.0k no, age 48h yes | FAIL (kept) | FAIL -> FAIL |
| QI (alive) | FAIL | holders 9,039 yes, liq $119k yes, age ~37h yes, top10 24.2% yes, bundle not FAIL | WARN (demoted) | FAIL -> WARN* |
| ACT (established) | FAIL | holders yes, liq yes, age yes, BUT single_holder 41.1% critical FAIL, top10 75.7% | FAIL (kept by condition 4) | FAIL -> FAIL |
| Suzy (~1 day) | FAIL | holders 1,318 yes, liq $30k NO (<$50k), age 25.4h yes, top10 18.9% yes, bundle PASS | FAIL (kept by condition 2) | FAIL -> FAIL |
| ANSEM | FAIL | holders yes, liq yes, age yes, BUT single_holder 49.2% critical, bundle 65% FAIL | FAIL (kept) | FAIL -> FAIL |

*QI overall: its other FAIL is creator_history (50 prior launches), which is
a soft fail under A2, not critical. With dev_already_sold demoted to WARN,
QI would carry 1 soft fail + warns, landing at WARN (or PASS if within
budget: 1 soft fail is within the <=2 budget, but its warn count decides;
v5 capture counts were 23 pass / 2 warn / 2 fail / 2 unknown, so demotion
gives 23/3/1/2 -> PASS budget met on soft fails (1<=2), warns (3<=4),
unknowns (2<=3): QI would read PASS. That is the sharpest consequence and
must be a conscious choice, see section 6.)

**Rugs escaping FAIL under the refinement: 0 of 3** dev_already_sold rug
FAILs (CAR, AnthropicAI, HEHE all kept by at least two conditions each).
Survivors: unaffected (no dev_already_sold FAILs to demote).
Fresh set: 1 of 4 demoted (QI); ACT and ANSEM kept by re-concentration
(single_holder critical + bundle), Suzy kept by the liquidity line.

Sensitivity: Suzy sits close to two lines (liquidity $30k vs $50k, age 25.4h
vs 24h). Lowering liquidity to $25k would demote Suzy too (a 1-day-old token
whose creator has 21 prior launches). The $50k line is doing real work; keep
it or raise the age line to 72h, which would also hold Suzy. QI at ~37h would
be held by a 72h age line as well, so age 72h + liquidity $50k demotes
nothing in the current data. The choice is between demoting QI-class tokens
(age 24h) and demoting nothing yet (age 72h).

## 5. How the collected reference methods inform the conditions

- **Chainalysis, "pattern, not intent" + 94% pool-creator drains**
  (calibration-references-round2): the critical signal is the deployer's
  control over liquidity, observed as a pattern, not inferred intent. This
  supports keeping dev-exit as critical by default (the drain pattern), and
  demoting only when the observable pattern afterwards contradicts a drain:
  liquidity present and growing holders. Conditions 1+2 are exactly that
  counter-pattern. It also warns against demoting on age alone: LIBRA kept
  $20M liquidity on paper while being a rug, so liquidity must pair with
  distribution (condition 1) and non-concentration (condition 4).
- **Nansen cohort distribution over time**: healthy tokens show distribution
  broadening across cohorts after launch; unhealthy ones re-concentrate. Our
  snapshot proxies: holder_count (breadth), top10 ex-pool and single_holder
  (re-concentration), bundle_still_held (launch cohort still dominant).
  Conditions 1, 4, 5 are the Nansen reading with free data: the dev cohort
  exited AND the remaining cohorts are broad, not one wallet.
- **Bubblemaps entity-merged concentration**: concentration must be measured
  after merging linked wallets into entities. We cannot merge entities with
  free data, so condition 4 uses the two proxies we have (top10 ex-pool,
  single_holder) and condition 5 (bundle still held, concentrated) catches
  the known linked cluster from the launch record. Honest limit: a dev who
  spread holdings across fresh wallets after exit is invisible here; that is
  why demotion caps at WARN, never PASS-by-itself (the rule result becomes
  WARN; overall PASS still needs the full A2 budget).
- **Jupiter holistic age/category conditioning**: expectations vary by token
  age and category; no single metric decides. Condition 3 (age >=24h) is the
  direct adoption: a dev exit inside the first day is judged more harshly
  than the same exit on a token that has traded for weeks. Jupiter's stance
  also supports the all-conditions-must-hold shape rather than a score.
- **PumpPill bundle exit-capacity vs outside demand**: what separates runners
  from collapses is cluster exit capacity relative to current demand, not
  supply share at launch. Conditions 2+5 encode this: liquidity now (outside
  demand) and bundle no longer concentrated (exit capacity spent or
  dispersed). CAR is the counterexample that validates the pair: $136k
  liquidity but the 1-buyer launch cluster still holds 79.3% on paper
  (bundle FAIL), so exit capacity is not actually spent; demotion correctly
  withheld.

## 6. Judge-facing accuracy: false-PASS vs false-FAIL

This rule will judge tokens that users and judges scan in the future, so the
error balance matters more than fitting today's seven cases.

- **False-FAIL cost (current rule):** condemns tokens like QI (alive, $3M
  mcap, 9k holders, dev gone) and ACT-class tokens on launch history alone.
  In the A2 fresh set, 4 of 6 FAILs involved dev_already_sold. A checker
  that FAILs living, distributed tokens looks broken to exactly the users
  scanning trenches tokens, which is the product's stated population.
- **False-PASS cost (refinement risk):** a rug that kept liquidity and
  holders on paper could shed its critical fail. In-sample: 0 of 3 rugs
  escape, each blocked by >=2 conditions. But the sample is small (7 cases),
  conditions were chosen looking at these cases (in-sample risk, same caveat
  as A2), and LIBRA-class rugs (large paper liquidity, many holders) are the
  known shape that could pass conditions 1-3; they are held only by
  conditions 4-5 (concentration/bundle). LIBRA itself: dev_already_sold is
  unknown there, so it does not test this rule; do not over-claim.
- **Asymmetry:** for a due-diligence tool, a false PASS (calling a trap
  clean) damages trust more than a false FAIL (calling a live token risky),
  because users act on PASS. The refinement respects this by demoting only
  to WARN at rule level and requiring five simultaneous counter-signals. The
  residual risk is QI-class overall PASS via the A2 budget (section 4 note):
  a serial creator (50 prior launches) reading PASS overall. If that is
  judged too generous, the narrower variant is: demoted dev_already_sold
  counts as a WARN that also blocks overall PASS (verdict ceiling WARN when
  this demotion fired). That keeps QI at WARN, preserves the rug catch, and
  still fixes the "alive token condemned" problem.

**Recommendation:** adopt the refinement with the five conditions at
holders >=1,000, liquidity >=$50,000, age >=24h, top10 ex-pool <=30% and no
critical single_holder, bundle not FAIL; demote to WARN with the note "dev
fully exited; token distributed since (holders, liquidity and age checks
pass)"; and add the verdict ceiling: when this demotion fired, overall
verdict is at most WARN. Re-validate on a fresh trenches sample after
implementation before shipping (same discipline as A2).

## 7. Top-10 presentation fix (RAY / BONK / QI numbers)

From the v5 capture checks (demo_video/work/v5tmp/check_*.json), the holders
cohort split for all three tokens is 100% "unlabeled": RugCheck
knownAccounts tags none of their top-10 holders as pool, locker, burn, or
exchange. So ex-infrastructure top10 equals the raw ex-pool figure:

| token | top10 ex-pool (rule figure) | top10 ex-infrastructure (cohort-adjusted) | labeled share of top10 |
|---|---|---|---|
| RAY | 77.9% | 77.9% (no labeled holders to exclude) | 0% |
| BONK | 40.8% | 40.8% | 0% |
| QI | 24.2% | 24.2% | 0% |

Honest conclusion: with free data we cannot show that RAY's 77.9% is exchange
custody; the wallets are unlabeled. Claiming otherwise would be fabrication.
The ambiguity the user flagged is therefore a labeling problem, not a number
problem. What the one-line reason should display:

- When labeled cohorts exist: "top-10 holders 41% (12% pool/locker, 29%
  unlabeled wallets)" style, i.e. show the split.
- When nothing is labeled (RAY/BONK/QI today): "top-10 holders 77.9% in
  unlabeled wallets (free data cannot separate exchange custody from
  individual holders)". The rule stays soft for exactly this reason, and
  the line must say so.

That wording makes RAY PASS / BONK WARN / QI FAIL readable: the top-10 figure
is a soft, partially-blind signal; verdicts turn on critical fails and the
soft-fail budget, which the card should state next to the figure.
