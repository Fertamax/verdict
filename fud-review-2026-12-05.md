# Verdict adversarial self-review (FUD review)

Date: 2026-12-05. Purpose: attack Verdict the way a skeptical
judge, a competitor (Token Check author), and a trenches trader
would, before they do. Every FUD line below is rated true /
partly true / false against our own docs, tests, and backtest
data, with severity and fix options. No code was changed for
this review. The user decides which fixes to apply.

Personas used:
- Skeptical judge: reads README, runs the web app once, checks
  whether claims match the repo.
- Competitor: Token Check author (6 checks, daily scan of 60
  tokens, live web). Motivated to find where Verdict overclaims.
- Trenches trader: scans a token they hold, sees FAIL, and
  assumes the tool is broken or rigged.

## Summary table

| # | FUD line | Verdict | Severity | Fixable before 16 Dec |
|---|---|---|---|---|
| 1 | All thresholds are PROPOSAL, made up | Partly true | High | Partly (copy) |
| 2 | A PASS token can still rug | True | High | No (honest limit) |
| 3 | Top-10 numbers are misleading (RAY 77.9% PASS) | True (presentation) | High | Yes |
| 4 | UNKNOWNs everywhere, the tool knows nothing | Partly true | Medium | Partly |
| 5 | It is just a RugCheck wrapper | Partly true | High | No (copy defense) |
| 6 | No real-time alerts, useless for trenches | True | Medium | No (roadmap) |
| 7 | History resets, track record is fake | Partly true | Medium | Partly (copy) |
| 8 | Keyless backend is weaker than the Analyst pitch | Partly true | Medium | Yes (copy) |
| 9 | Dev-exit rule punishes community tokens (QI) | Partly true | High | Yes (decision) |
| 10 | Wash churn misses sybil wash | True | Medium | No (documented) |
| 11 | Fresh-wallet holder share is missing | True | Low | No (documented) |
| 12 | Backtest is post-collapse, not launch-time | True | High | No (documented) |
| 13 | Video examples are cherry-picked | Partly true | Medium | Yes (copy) |
| 14 | Where is the AI? It is just if-statements | Partly true | High | Yes (copy) |
| 15 | Sell route is only a quote, not a real sell test | True | Medium | No (documented) |
| 16 | A2 was tuned on its own backtest (in-sample) | True | High | Partly (copy) |
| 17 | 29 rules but half never fire | Partly true | Medium | Partly (copy) |
| 18 | USDC and USDT FAIL, the tool calls stablecoins rugs | Partly true | Medium | Yes (copy) |

## Detailed findings

### 1. "All thresholds are PROPOSAL, made up"

Partly true. 66 PROPOSAL labels appear in `tailscout/rules.py`.
Many bands are sourced (top-10 15/30 matches solcheck and
Coinvote; wash proxy 50x/200x from Birdeye and MemeSonar;
creator history bands from MemeSonar data; LP lock 90/50 from
solcheck), but the A2 aggregation budget (2 soft fails, 4
warns, 3 unknowns), the 25% single-holder line, the 35/65 wash
churn lines, the 10% transfer-fee line, and the dev-exit size
gate are Verdict proposals with no external constant behind
them. The README says this plainly ("Thresholds marked
PROPOSAL are Verdict proposals, not sourced constants"), which
blunts the FUD but does not remove it.

Severity: high, because a judge can ask "why 25% and not 20%"
and the honest answer is "backtest separation plus judgment".

Fix options:
- Copy (before 16 Dec): add a short "where each line comes
  from" table in README: sourced vs proposal, one line each.
  The data already exists in `risk-references-round*.md` and
  `backtest-2026-12-05.md` section 3. This converts "made up"
  into "published and labeled".
- Roadmap: sensitivity analysis per line on a larger sample;
  publish flip counts (partly done in the backtest doc).

Quotable rebuttal: "Every threshold is published in the repo.
Sourced lines cite their source; proposal lines are labeled
PROPOSAL in the output itself, so no reader mistakes judgment
for a constant."

### 2. "A PASS token can still rug"

True, and unavoidable for any checker that reads public state.
PASS means "no trap-class flags found within the published
budget", and the web and memo say so ("It is not a safety
guarantee"). Concrete escape paths a trader will name: hidden
dev wallet spread (funding-source tracing needs indexed data
we do not have), post-launch bundles, sybil wash, social
engineering (fake team, fake audits), and liquidity pulled
through a second pool the evaluated pool does not show.

Severity: high if any copy implies safety; currently copy is
careful. The risk is a screenshot of a PASS card circulating
without the caveat line.

Fix options:
- Copy (before 16 Dec): make sure the PASS card itself, not
  only the About panel, carries "not a safety guarantee" in
  the same visual block. Web line 788 already appends "That is
  not a safety guarantee" to the pass summary. Verify the
  screenshot in README shows it; the current RAY screenshot
  caption does not mention the caveat.
- Roadmap: funding-source clustering via Helius enhanced
  transactions; second-pool liquidity scan.

### 3. "Top-10 numbers are misleading" (RAY 77.9% PASS)

True as presentation. The RAY check reads "top-10 ex-pool
77.9% (RugCheck owners); GT 82.9% incl. pools" and still
PASSes because top10 is a soft rule and the budget allows 2
soft fails. The video one-liner (demo_video/work/v5tmp/
v5_render.py line 422) says "No trap-class flags. One soft
flag: top-10 holders 77.9%." A viewer reads 77.9% as "ten
wallets own 78%", while much of that figure is exchange
custody that RugCheck does not label, which the backtest doc
states openly ("exchange custody inflates majors... the input
figure is the problem"). The holders panel already splits
cohorts (pool/LP, locker, burn, exchange-tagged, unlabeled),
but the headline reason string does not.

Severity: high. This is the single most quotable screenshot
against us: "their PASS token has 78% in ten wallets".

Fix options:
- Code (before 16 Dec): headline reason for top10_holders
  shows the ex-infrastructure figure (pool, locker, burn,
  exchange-tagged excluded) first, raw figure as context, and
  a short "includes unlabeled custody wallets" note when the
  unlabeled share is large. The cohort data is already
  fetched for the holders panel.
- Copy (before 16 Dec): video one-liner for RAY should not
  lead with 77.9%. Use the cohort-adjusted figure or drop
  the number from the card.
- Roadmap: complete exchange label coverage needs a paid
  label source (Arkham/Nansen); documented as a gap.

### 4. "UNKNOWNs everywhere, the tool knows nothing"

Partly true. Live counts (2026-12-05): BONK 2 unknown of 29,
fresh pump.fun token 3, PYUSD 9. PYUSD is the worst case
because RugCheck publishes no markets, holders, or insider
data for it. Every unknown now carries a category, a reason,
and a "what would resolve this" clause (35 sites rewritten,
tests in test_unknown_explanations.py), and "not applicable"
unknowns do not count against the PASS budget. A trader who
scans a brand-new token will still see several unknowns and
may read them as the tool failing.

Severity: medium. The detailed explanations turn this from
"broken" into "honest", but only if the user reads them.

Fix options:
- Copy (before 16 Dec): web summary line could say "2 checks
  could not be completed (reasons below)" instead of "2 not
  checked" (web line 788 uses "not checked"). Small wording
  change, clearer.
- Roadmap: Helius local path already deepens launch-window
  coverage; hosted keyless mode stays shallower (see #8).

### 5. "It is just a RugCheck wrapper"

Partly true, and the most likely competitor line. RugCheck
supplies LP lock, ex-pool top holders, insider networks,
metadata, locker data, and single-holder inputs (126 RugCheck
references in rules.py). A competitor will say: "29 rules, but
the hard data is one free API anyone can call."

What is false in the FUD: Verdict adds its own on-chain reads
(BondingCurve PDA derivation in pure Python, mint account
Token-2022 TLV parsing, RPC launch-window reconstruction,
payer-keyed creator history that caught creator-field
rotation live), Jupiter and DexScreener fallbacks, GT sampled
wash churn, the A2 aggregation with a published budget, and
source-linked memos. RugCheck's own `rugged` flag read false
for all 10 backtest rugs including LIBRA, which is why
Verdict does not gate on vendor composites.

Severity: high with judges who know RugCheck.

Fix options:
- Copy (before 16 Dec): README "How RugCheck is used" is
  honest but long; add one short paragraph: "What Verdict
  computes itself" listing the PDA derivation, TLV parsing,
  launch-window reconstruction, payer keying, and sampled
  churn. Competitors cannot copy that paragraph truthfully.
- Roadmap: none needed; the defense is the code.

### 6. "No real-time alerts, useless for trenches"

True. Verdict is pull-based: paste a mint, get a verdict.
There is no watchlist, no push alert, no streaming. A
trenches trader comparing to Telegram bots will call it slow
(single check 6-8 seconds live; trending 24-43 seconds for 5
tokens, mitigated by cache).

Severity: medium. The hackathon track asks for an agent with
CoinGecko data, not a trading bot, so this is a product-scope
FUD, not a requirements miss.

Fix options:
- Copy: none needed; do not promise alerts anywhere. Check
  the Earn submission text for alert wording before sending.
- Roadmap: scheduled scout runs with a diff brief ("new
  FAILs since last run") using the existing brief generator;
  no new data needed.

### 7. "History resets, the track record is fake"

Partly true. On Railway the filesystem is ephemeral;
verdict.db wipes on redeploy and is seeded on boot from the
saved 2026-12-04 history (7 rows, labeled source "seed").
README documents this. A judge who redeploys or waits for a
restart sees the same 7 seed rows plus their session checks,
and could call the History panel staged.

Severity: medium. The seed rows are real checks from a real
run and are labeled, but the label is a small source column.

Fix options:
- Copy (before 16 Dec): History panel could show a visible
  "seeded from the 2026-12-04 live run" note when seed rows
  are present, not only in README. One line in index.html.
- Roadmap: persistent volume or external store; out of scope
  for the free trial.

### 8. "Keyless backend is weaker than the Analyst pitch"

Partly true. The hosted service runs keyless on the
GeckoTerminal public API. The Analyst key exists (verified
live: megafilter and top_holders answer 200) but is not in
Railway env vars, by design after the Railway env-var
incident. Judges testing the live URL get keyless data; the
repo supports keyed mode with two env vars. The identical 29
rules run either way, and every figure keeps its source
label, which README states.

Severity: medium. A judge could ask "where is the CoinGecko
Analyst data in the live demo?" The honest answer: pool and
token data via GT public (CoinGecko's own onchain API
surface), keyed endpoints verified but not hosted.

Fix options:
- Copy (before 16 Dec): submission text must not imply the
  live site runs on the Analyst key. Say "keyed mode verified
  locally; hosted demo runs keyless on the same rules".
- Decision (user): putting the Analyst key in Railway env
  vars is possible but was advised against; do not do it
  without weighing the incident history.

### 9. "Dev-exit rule punishes community tokens" (QI)

Partly true, already raised by the user. dev_already_sold is
critical: initial share at least 10% and at least 90% gone
means FAIL, even when the token later distributed and trades
at $3M (QI). The trader argument: a dev with zero holdings
cannot dump, so the token is safer, not riskier. The
counter-argument from Chainalysis: 94% of liquidity pulls
are by the pool creator, so creator exit behavior is the
pattern that matters; and in the backtest the same signature
(dev bought 79.3%, now 0%) appears on rugged AnthropicAI
and CAR.

Severity: high, because it is the rule most likely to be
screenshot-tested by a trader holding a community token.

Fix options:
- Decision (before 16 Dec): the dev-exit refinement under
  analysis (demote to WARN when the token is demonstrably
  distributed and alive) directly answers this FUD. Its
  simulation must show zero rugs escaping FAIL.
- Copy: until decided, the rule note should state both
  readings ("a fully exited dev cannot dump; the same
  pattern also precedes launch-and-leave rugs").

### 10. "Wash churn misses sybil wash"

True. wash_churn samples the last 300 pool trades and keys
wallets by fee payer; coordinated multi-wallet wash is
invisible. Documented in README honest limits and the web
"Still uncovered" note. wash_proxy (volume/liquidity) catches
some of the same activity at pool level.

Severity: medium. Mitigated by honest documentation; a
competitor with full-history indexing could still claim the
gap.

Fix: roadmap only (full-history audit needs indexed trades,
e.g. Helius enhanced transactions at 100 credits per call;
not viable on free tier for every check).

### 11. "Fresh-wallet holder share is missing"

True. Bubblemaps-style fresh-wallet share is not implemented;
no wallet-age field exists in the fetched data. Documented in
README A2 section. Severity low: it is one signal among 29,
and claiming it without data would be fabrication.

Fix: roadmap (needs per-wallet first-activity reads; Helius
path could sample top holders' earliest signatures).

### 12. "Backtest is post-collapse, not launch-time"

True, and stated first in backtest-2026-12-05.md ("Honest
limits first"). The rules read current state; dead rugs show
dead signals. The backtest proves separation today, not
launch-time detection. Sample is 22 tokens.

Severity: high if anyone cites the backtest as launch-time
accuracy. Currently no copy does; keep it that way.

Fix options:
- Copy (before 16 Dec): any submission text mentioning the
  backtest must carry the words "current-state separation,
  22 tokens, partly in-sample". Do not write "caught 10 of
  10 rugs" without that qualifier in the same sentence.
- Roadmap: point-in-time backtest needs historical snapshots
  (archive RPC or saved daily briefs going forward; the
  daily brief already creates the raw material).

### 13. "Video examples are cherry-picked"

Partly true. The v5 video shows RAY PASS, BONK WARN, QI
FAIL, chosen because they demonstrate the three verdicts.
They are real fresh checks with UTC stamps and stored raw
responses (work/v5tmp/check_*.json), not mocked. But a
critic will note RAY and BONK are majors and QI is a known
serial-launcher case; the video does not show a fresh
trenches token or an unknown-heavy result.

Severity: medium.

Fix options:
- Copy (before 16 Dec): video script and submission text
  can state the selection plainly ("three real checks chosen
  to show each verdict"). The 70-token scan distribution
  (0 PASS under old logic) and the A2 fresh sample (13 PASS /
  5 WARN / 6 FAIL of 24) are the un-cherry-picked numbers;
  cite the fresh-sample distribution in the submission.
- Roadmap: none.

### 14. "Where is the AI? It is just if-statements"

Partly true and likely from a judge, since the track is "AI
Agents with CoinGecko Data". Verdict is a deterministic rule
engine with no LLM in the loop. The "agent" claim rests on:
autonomous fetching across 6+ sources, fallback routing,
bounded reconstruction, and memo generation. Nothing in the
repo claims machine learning, but the product name framing
("agent") invites the question.

Severity: high if unaddressed; low if framed first.

Fix options:
- Copy (before 16 Dec): one honest paragraph in README and
  submission: "Verdict is a deterministic agent by design:
  fixed published rules instead of a model, so every verdict
  is reproducible and auditable. The agent behavior is in
  data collection, fallback routing, and memo writing." This
  turns the FUD into the differentiator (Token Check also
  has no model; neither does RugCheck scoring).
- Do not add an LLM summary just to claim AI; it would break
  the "0 invented figures" principle.

### 15. "Sell route is only a quote, not a real sell test"

True. sell_route asks Jupiter for a token to SOL quote; a
quote proves a route exists, it is not a transfer simulation.
The rule note says exactly that. A honeypot that quotes but
blocks transfers would pass this rule (other rules, e.g.
freeze authority and Token-2022 controls, cover part of that
space).

Severity: medium. Documented; true sell simulation needs a
funded wallet or simulation API, both out of scope.

Fix: roadmap (Solana simulateTransaction with a synthetic
sell could approximate it without funds; needs care to stay
honest about what simulation proves).

### 16. "A2 was tuned on its own backtest (in-sample)"

True. The critical list was chosen from the backtest
discriminators; README and the backtest doc both say
"partly in-sample". Validation on fresh trenches tokens (24
tokens: 13 PASS / 5 WARN / 6 FAIL, all FAILs on criticals)
is the out-of-sample evidence so far, and it is small.

Severity: high with a statistically literate judge.

Fix options:
- Copy (before 16 Dec): lead with the fresh-token validation
  numbers, not the backtest separation, in submission text.
  Keep "PROPOSAL" on the A2 budget everywhere it appears.
- Roadmap: freeze A2, accumulate daily brief outcomes, and
  report forward accuracy after the hackathon.

### 17. "29 rules but half never fire"

Partly true. In the backtest, 7 rules never fired on either
set (token2022_extensions, token2022_latent_authority,
wash_proxy, pool_age, buy_sell_ratio, lp_lock_permissions,
lp_providers) because they are launch-time or activity
signals a dead or established token no longer shows. On
fresh trenches tokens several of them do fire (wash proxy
WARN on q/acc at 79x; Token-2022 FAIL on PYUSD live).

Severity: medium. "29 rules" is accurate as a count of
published checks; the FUD lands only if copy implies all 29
fire on every token.

Fix options:
- Copy (before 16 Dec): where the count is marketed ("29
  fixed rules"), the Rules panel already lists bands per
  rule; add nothing. In submission text, "29 published
  checks, each reporting pass, warn, fail, or unknown with a
  reason" is the defensible phrasing.

### 18. "USDC and USDT FAIL, the tool calls stablecoins rugs"

Partly true. Under A2 validation, USDC and USDT FAIL on
regulated mint/freeze authorities (critical class), and ORCA
FAILs on mint authority, MEW on single holder 38%. The memo
notes explain regulated stablecoins use these authorities
for compliance. A trader screenshot ("Verdict FAILs USDC")
is predictable FUD.

Severity: medium. The rule is doing its job (authority
exists), but the verdict word FAIL reads as an accusation.

Fix options:
- Copy (before 16 Dec): the FAIL summary line for authority
  fails could name the class: "trap-class flag: mint
  authority active (regulated issuers keep this by design)".
  The per-rule note already says this; the headline does
  not. One-line change in the summary generator.
- Decision: an allowlist (RugCheck exempts USDC) was
  considered and rejected earlier (no whitelist principle);
  keep rejected, but keep the explanatory note prominent.

## Copy audit findings (claims a critic can catch today)

1. README line 57, "How it works" step 3: "One fail = token
   dropped." This is pre-A2 wording and contradicts the A2
   section later in the same file. A judge reading top-down
   catches the contradiction. Fix before submission: replace
   with the A2 one-liner.
2. README test counts say 359 (lines 14-15 and 622); the
   suite now runs 376 tests (verified 2026-12-05). Stale
   numbers in the status line are exactly what a skeptical
   judge screenshots. Fix: update both, or drop the count
   from the status line and keep it only in Testing.
3. README status line says deadline 2026-12-15; the listing
   deadline communicated to the user is 16 Dec 06:59 WIB.
   These are likely the same instant in different zones, but
   the README does not say which zone. Fix: write the zone
   or remove the date from the status line.
4. Video one-liner for RAY leads with "top-10 holders
   77.9%" (see #3). Fix before upload: cohort-adjusted
   figure or no number.
5. Web pass summary says "N not checked" for unknowns (line
   788). "Not checked" reads as skipped; the detailed
   explanations say otherwise. Fix: "could not be checked
   (reasons below)".
6. README Screenshots caption for RAY: "every figure carries
   its source" is accurate; the caption does not repeat the
   not-a-guarantee caveat (see #2). Fix: add five words.
7. No overclaim found for: proof hash (explicitly "not
   on-chain yet"), Helius (explicitly local-only, vault key
   unreadable by the code), history seeding (documented),
   fresh-wallet share (documented as not implemented),
   sybil wash (documented). These are the strongest parts
   of the copy and should not be weakened.

## Fixable before 16 Dec (ranked)

1. README line 57 stale "One fail = token dropped" (copy,
   minutes).
2. README test count 359 to 376, two places (copy, minutes).
3. Top-10 headline figure: ex-infrastructure first, raw as
   context (code, small; data already fetched).
4. Video RAY one-liner number (render script, small).
5. Web "not checked" to "could not be checked" (copy,
   minutes).
6. FAIL headline naming the authority class for regulated
   issuers (code, small).
7. History panel seed note visible in UI (copy, minutes).
8. Dev-exit refinement decision (analysis running; code
   change only if simulation shows zero rugs escaping).
9. Submission text discipline: no Analyst-key implication
   for the live site; backtest cited with qualifiers;
   deterministic-agent paragraph included.

## Roadmap (after 16 Dec)

- Real-time or scheduled alerts from the existing brief
  pipeline.
- Funding-source clustering for hidden dev spread (Helius
  enhanced transactions, credit budget permitting).
- Fresh-wallet holder share via sampled earliest signatures.
- Sell simulation via simulateTransaction, labeled as
  simulation.
- Point-in-time backtest from accumulated daily briefs.
- Persistent history store for the hosted app.
- Exchange label coverage beyond RugCheck tags (paid
  source decision).

## Bottom line

The strongest FUD is not that Verdict is wrong; it is that
Verdict is honest about limits a competitor can quote back.
Every high-severity item above is already documented in our
own files, which is the defense: a judge who reads the repo
finds the caveats before the FUD does. The fixable-before-
deadline list is mostly copy discipline plus one headline
figure change (top-10 ex-infrastructure). The two judgment
calls that remain with the user: the dev-exit refinement
(#9) and whether the Analyst key ever goes into Railway
(#8).
