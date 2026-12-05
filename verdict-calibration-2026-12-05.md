# Verdict calibration diagnosis — why zero tokens PASS

Date: 2026-12-05. Sample: the same 70 tokens as
`sample_output/readme_screenshots_2026-12-05/scan-results-2026-12-05.json`
(21 majors, 39 trending, 10 new pools), re-run locally with per-rule
statuses saved to `per-rule-rerun-2026-12-05.json` in the same folder.
Original scan: 0 PASS / 0 WARN / 70 FAIL. Re-run a few hours later:
0 PASS / 4 WARN / 66 FAIL (live data drift; e.g. JOB's single fail
cleared). No thresholds were changed for this analysis.

## 1. The aggregation makes PASS near-impossible (root cause)

`Verdict.overall` in `tailscout/rules.py`:

- any FAIL rule -> verdict FAIL
- else any WARN or UNKNOWN -> verdict WARN
- else PASS

So PASS requires **29 of 29 rules to pass, with zero unknowns**.
In the sample:

- tokens with 0 fails: 4 (all still have warns/unknowns -> WARN)
- tokens with 0 unknowns: 4
- tokens with 0 fail + 0 warn + 0 unknown: **0**

Even a perfectly clean token cannot PASS if any rule is
not-applicable (launch rules on non-pump.fun tokens are UNKNOWN by
design) or unpublished by its source. With 29 rules, the chance
that every single one lands "pass" is tiny. This is an aggregation
problem first, a threshold problem second.

## 2. Per-rule blocker frequencies (70 tokens, re-run)

| rule | fail | warn | unknown | pass |
|---|---|---|---|---|
| top10_holders | 37 | 25 | 0 | 8 |
| creator_history | 26 | 5 | 0 | 39 |
| insider_network | 24 | 8 | 20 | 18 |
| lp_locked | 22 | 15 | 6 | 27 |
| lp_lock_quality | 22 | 15 | 6 | 27 |
| dev_already_sold | 17 | 2 | 48 | 3 |
| single_holder | 14 | 13 | 6 | 37 |
| liquidity_ratio | 12 | 16 | 0 | 42 |
| mint_authority | 11 | 0 | 0 | 59 |
| holder_count | 9 | 1 | 0 | 60 |
| single_sided_pool | 7 | 0 | 4 | 59 |
| liquidity | 5 | 6 | 0 | 59 |
| freeze_authority | 4 | 0 | 0 | 66 |
| lp_providers | 3 | 2 | 40 | 25 |
| token2022_extensions | 2 | 1 | 0 | 67 |
| wash_churn | 2 | 4 | 9 | 55 |
| wash_proxy | 1 | 4 | 0 | 65 |
| bundle_still_held | 1 | 4 | 37 | 28 |
| dev_holding | 0 | 2 | 1 | 67 |
| pool_age | 0 | 10 | 0 | 60 |
| buy_sell_ratio | 0 | 0 | 1 | 69 |
| mutable_metadata | 0 | 22 | 0 | 48 |
| lp_lock_permissions | 0 | 0 | 40 | 30 |
| pool_provenance | 0 | 22 | 6 | 42 |
| token2022_latent_authority | 0 | 2 | 0 | 68 |
| token2022_extended_controls | 0 | 2 | 0 | 68 |
| social_presence | 0 | 6 | 0 | 64 |
| sell_route | 0 | 1 | 6 | 63 |
| ticker_collision | 0 | 1 | 0 | 69 |

Fail-count distribution: 0 fails: 4 tokens; 1: 11; 2: 16; 3: 6;
4: 18; 5: 8; 6: 3; 7: 4.

## 3. Blocker classification

### (a) Working as intended (catching real risk)

- **top10_holders / single_holder / insider_network**: trenches
  tokens really are concentrated. Single-holder fails include
  70.6%, 75.0%, 54.5% in one non-pool wallet. These are real.
- **creator_history** (26 fails): serial launchers are common in
  this sample; the 20+ prior-launch line has published support.
- **mint_authority** (11 fails): includes regulated stablecoins
  (USDC/USDT/PYUSD class) that legitimately keep mint authority.
  Correct for trenches screening; noisy on majors. A labeling
  matter, not a bug.
- **single_sided_pool, token2022_extensions, freeze_authority**:
  rare and severe when they fire. Keep as hard fails.

### (b) Calibration issues (band makes PASS near-impossible)

- **lp_locked + lp_lock_quality double-count one signal.** Both
  fail whenever locked < 50% (22 tokens each, identical counts).
  One fact produces two fails, and majors whose LP is simply not
  locked (normal for established tokens) always collect both.
  Among the 21 majors, lp_locked fails 12.
- **Concentration triple-counted.** top10_holders, single_holder
  and insider_network measure overlapping things; a concentrated
  token collects up to 3 fails for one underlying fact.
- **dev_already_sold ignores size.** 17 fails include devs who
  bought 6.7% / 9.5% / 9.6% at launch and sold all of it. A small
  launch buy fully sold is ordinary profit-taking; the rule
  FAILs any >=90% exit regardless of initial share. Candidate
  fix (PROPOSAL): FAIL only when initial share >= 10-20% AND
  >=90% gone; WARN otherwise.
- **holder_count FAIL < 25** hits fresh tokens by construction
  (9 fails). A token launched an hour ago cannot have 200
  holders. Candidate (PROPOSAL): age-gate the rule (e.g. only
  WARN when pool age < 24h).
- **liquidity_ratio** FAIL < 1% / WARN < 5% (PROPOSAL bands):
  12 fails + 16 warns. Multi-pool majors sit low by structure;
  the band was set on one calibration point (BONK 3.5%).

### (c) Aggregation issues

- PASS requires zero UNKNOWN, but 66 of 70 tokens have at least
  one UNKNOWN, mostly "not applicable" (launch rules: 37-48
  unknowns) or "source does not publish" (lp_providers 40,
  lp_lock_permissions 40, insider_network 20). Unknown-as-blocker
  alone kills PASS for almost everything.
- One soft fail (e.g. holder_count on a fresh token) sinks a
  token that passes 28 other rules.

## 4. Holder audit: pool/LP accounts counted as holders?

Which rules use which figure:

| rule | figure used | pools excluded? |
|---|---|---|
| top10_holders | RugCheck ex-pool preferred; GT upper bound fallback; Jupiter audit fallback | Yes on RugCheck path (AMM/LOCKER/BURN + market accounts excluded in `rugcheck_client.excluded_accounts`); **No on GT/Jupiter fallbacks** (reason string says "may include pools") |
| single_holder | RugCheck topHolders ex-pool max | Yes |
| insider_network | RugCheck insiderNetworks currentHolding sum | Not filtered by us; networks are RugCheck wallet clusters (pools are not clusters, but accounting can overlap, >100% observed historically) |
| dev_holding | GT developer % / RugCheck creatorBalance / Jupiter | Creator wallet only, pools irrelevant |
| holders panel | RugCheck topHolders raw + labels | Raw, but pool/LP accounts are labeled, not hidden |

Quantified impact (55 tokens where the reason carries both
figures): raw top-10 minus ex-pool top-10 has median 2.8pp,
mean 6.2pp, max 57.6pp. **10 of 55 tokens would change band**
if the raw figure were used (e.g. BB84: ex-pool 18.2% WARN vs
raw 75.8% FAIL; QTC: 24.8% vs 69.7%). So the ex-pool path is
doing real work; the risk is only on fallback paths when
RugCheck is unavailable.

Remaining gap: **exchange custody wallets are not excluded.**
`excluded_accounts` removes AMM/LOCKER/BURN types and market
accounts, but CEX hot wallets holding user balances count as
ordinary holders. That inflates concentration on majors
(top10_holders fails 15 of 21 majors; BONK ex-pool top-10 is
40.8%). Excluding labeled exchange wallets would need a labeled
source; RugCheck `knownAccounts` types are the only free one we
have, and they do not cover all CEX wallets. Honest status:
partially mitigated, not solved.

## 5. Bundle nuance: floor-keeping vs supply control

`bundle_still_held` outcomes in the sample (33 non-unknown):
28 PASS, 4 WARN, **1 FAIL**. The rule is not a PASS blocker;
its nuance is about what the WARN/FAIL means.

Evidence patterns (buyers in first 10s / took at creation /
still hold now / dev_already_sold):

- **Supply control (FAIL is right):** ANSEM — 2 buyers, took
  79.3%, still hold 65.0%, dev already sold. Two wallets
  control the float; coordinated exit risk is real.
- **Floor-keeping (WARN may overstate):** CLAUDIA — 20 buyers,
  took 39.7%, still hold 13.0%, churn PASS. Twenty dispersed
  wallets still holding reads as a holder base keeping a floor,
  not one hand on the supply. VINE — 7 buyers, 14.5% held,
  dev_already_sold PASS (dev still holds): aligned, not exited.
- **Already dispersed (PASS, but check the pair):** most PASSes
  show hold_now 0-8% — the bundle sold. Several pair with
  dev_already_sold FAIL (Pois, QI, Suzy, CATE): bundle gone AND
  dev gone is its own pattern (launch-and-leave), which the
  bundle rule alone reads as clean.

Context-aware proposal (PROPOSAL, needs user decision):

- FAIL: hold_now >= 25% **and** concentrated (buyers <= 5, or
  dev_already_sold FAIL). Supply in few hands that can exit
  together.
- WARN: hold_now >= 10% but dispersed (buyers >= 10) and dev
  not fully exited — floor-keeping holders; note it, do not
  sink the token.
- Keep PASS < 10%.
- Cross-signal note in the reason: when bundle PASS pairs with
  dev_already_sold FAIL, say "launch wallets and dev have both
  exited" instead of a clean pass reading.

All inputs (buyers, at_creation, hold_now, dev status) are
already in the reason strings; no new data source is needed.

## 6. Verdict-band options (simulated on the 70-token re-run)

All numbers PROPOSAL. Tool: `verdict_calibration` skill,
`scripts/calibrate.py`.

| option | PASS | WARN | FAIL |
|---|---|---|---|
| current (any fail = FAIL; PASS = 29/29) | 0 | 4 | 66 |
| A critical-fail list | 22 | 13 | 35 |
| B graded fails | 0 | 28 | 42 |
| C score bands 90/70 | 5 | 55 | 10 |

- **Option A — critical-fail list.** FAIL only when a trap-class
  rule fails (mint/freeze authority, Token-2022 dangerous
  extensions, single-sided pool, no sell route, liquidity below
  floor, LP locked <50%). PASS when no critical fail, <=2 soft
  fails, <=4 warns, <=3 unknowns; else WARN. Gives a real
  spectrum: 22 pass. Risk: "PASS" tokens still carry soft fails;
  the memo must keep showing every rule so PASS never reads as
  "safe".
- **Option B — graded fails.** FAIL at >=3 fails or any critical
  fail; PASS only at 0 fails and <=3 warn+unknown. Still yields
  0 PASS on this sample (the 4 zero-fail tokens have too many
  warns/unknowns), but separates "1-2 soft fails" (WARN) from
  real failures. Honest but does not solve the no-PASS optics.
- **Option C — score bands.** pass=2, warn=1, unknown=1, fail=0;
  PASS >=90%, WARN >=70%. Yields 5/55/10. Smooth, but a score
  hides which rule failed unless the breakdown stays primary,
  and unknown=1 rewards missing data. Weakest honesty fit.

## 7. Recommendation

Adopt **Option A (critical-fail list)** with two calibration
fixes, all labeled PROPOSAL until re-validated:

1. Critical list as above; PASS budget <=2 soft fails, <=4
   warns, <=3 unknowns (unknowns from "not applicable" should
   not count against the budget once reason classes are split).
2. dev_already_sold: FAIL only when initial share >= 10%
   (PROPOSAL) and >=90% gone.
3. holder_count: age-gate (WARN-only under 24h pool age,
   PROPOSAL).
4. Bundle context rules from section 5.
5. Keep every per-rule result visible in memo/web regardless of
   verdict, and rename the top band in copy to make clear PASS
   means "no trap-class flags found", not "safe".

Expected effect on this sample: roughly 22 PASS / 13 WARN /
35 FAIL before fixes 2-4, with majors and clean trenches tokens
able to pass and trap-class tokens still failing outright.

No code was changed in this analysis. Decision is the user's.
