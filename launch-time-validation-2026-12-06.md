# Launch-time validation (2026-12-06)

Testing only. No thresholds were changed for this study.

## Question

The 2026-12-05 backtest (`backtest-2026-12-05.md`) read tokens
in their post-collapse state: 10 known rugs all FAIL, 12
survivors split 2 PASS / 6 WARN / 4 FAIL. A fair challenge is
whether the same rules separate anything at launch time, when a
trader would actually use the check. This study scanned fresh
pools and recorded the verdicts the system produced at that
moment.

## Method

- Sample: 36 tokens from GeckoTerminal new pools (pages 1-4)
  plus trending page 1, filtered to pools younger than 24h,
  evaluated with the 29-rule build that was current when the
  scan started (2026-12-06 00:46 WIB), local server, public
  keyless RPC, serialized.
- Raw data: `sample_output/launch_time_2026-12-06/`
  (`launch-time-results.json`, `run.log`, `run_launch_time.py`).
- Honest sample limit: at scan time the new-pools slice
  contained only very fresh pools. All 36 tokens were between
  0.02h and 0.22h old (about 1 to 13 minutes). The 1-24h range
  was not covered. This study therefore measures the first
  minutes after launch, not the whole first day.

## Results

| Verdict | Count | Share |
| --- | --- | --- |
| PASS | 2 | 5.6% |
| WARN | 6 | 16.7% |
| FAIL | 28 | 77.8% |

Critical (trap-class) hits across the 28 FAILs: every FAIL had
at least one critical hit; there were zero soft-only FAILs.

| Critical rule | Hits |
| --- | --- |
| single_sided_pool | 17 |
| single_holder | 14 |
| liquidity (under $1,000 floor) | 10 |
| sell_route | 1 |

Most frequent soft fails: creator_history 23 of 36 (serial
launchers dominate fresh launches), top10_holders 14,
wash_churn 7. pool_age and holder_count warned on all 36 by
design (pools under 1h old; the holder_count age gate keeps it
from going critical). Unknowns per token: median 5, max 9.
Structural unknowns at launch: lp_providers 36 of 36,
insider_network 34, bundle_still_held 25 and dev_already_sold
24 (launch data still settling), sell_route 18 (not applicable
on the bonding curve).

The 2 PASSes (Bottomicular, Chillest Frog; both pump.fun,
on-curve, 22 pass / 3 warn / 2 fail / 2 unknown) show PASS is
reachable within minutes when the launch structure is clean.
The 6 WARNs had zero critical hits; three of them failed only
creator_history.

## Comparison

| Sample | PASS | WARN | FAIL |
| --- | --- | --- | --- |
| Known rugs, post-collapse (10) | 0 | 0 | 10 |
| Survivors, post-collapse (12) | 2 | 6 | 4 |
| Fresh trenches, A2 validation (24) | 13 | 5 | 6 |
| Fresh trenches, dev-exit validation (24) | 12 | 6 | 6 |
| Launch time, this study (36) | 2 | 6 | 28 |

## Conclusions (honest)

1. Separation at launch time is weaker than post-collapse, and
   the reason is structural. In the first minutes almost every
   launch is single-sided or near it, has one dominant holder,
   and holds under $1,000 of reserve. Those are exactly the
   critical rules, so they fire on typical launches, good and
   bad alike. A launch-time FAIL mostly means "too early to
   read as safe", not "this is a rug".
2. The system does not pretend otherwise: the FAIL wording is
   "trap-class flags found", and at launch the flags are
   visible and named. The 2 PASSes prove the verdict is not
   hard-wired to fail fresh tokens; a clean launch structure
   passes immediately.
3. creator_history failing on 23 of 36 fresh launches is a
   real trenches fact (serial launchers), and it stays a soft
   signal, so it cannot sink a token alone.
4. What would sharpen launch-time reading is not looser
   thresholds but time: the same token re-checked after
   graduation and a few hours of trading carries far fewer
   structural unknowns (median 5 unknowns here vs 2 in the
   trenches samples). Verdict already labels every unknown
   with its reason, so the launch-time memo says plainly what
   could not be checked yet.
5. No threshold changes were made from this study. If a future
   round wants a launch-time-specific reading, the honest
   candidate is a "too early to judge" presentation state for
   pools under 1h, not weaker critical rules. That is a
   product decision, not a calibration fix, and it is not
   implemented here.
