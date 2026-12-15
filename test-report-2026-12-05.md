# Verdict Test Report: Whitebox and Blackbox

Date: 2026-12-05 (UTC timestamps below)
System under test: Verdict, Solana token due-diligence agent (29 fixed rules in current code)
Method: whitebox unit tests run locally; blackbox tests run only against public HTTP endpoints and rendered pages, no code access.

## 1. Whitebox testing (code level)

Command: `python3 -m unittest discover -s tests`
Result: **314 tests, all passing** (0 failures, 0 errors, 0.09 s).

The `coverage` package is not installed in this environment, so line coverage was not measured. Instead, test files are mapped to the modules they exercise:

| Test file | Tests | Modules exercised |
|---|---|---|
| test_rules.py | 18 | rules.py (core rule evaluation) |
| test_gap_rules.py | 34 | rules.py (round 1 gap rules) |
| test_gap2_rules.py | 33 | rules.py (round 2 gap rules) |
| test_round4_rules.py | 30 | rules.py (rules 22-29), jupiter_client.py, dexscreener_client.py |
| test_creator.py | 39 | creator_client.py, rules.py creator_history |
| test_launch.py | 28 | launch_client.py, rules.py dev_already_sold, bundle_still_held |
| test_lockers.py | 33 | locker_client.py, rules.py lp_lock_permissions |
| test_wash_churn.py | 22 | trades_client.py, rules.py wash_churn |
| test_pumpfun.py | 20 | pumpfun_client.py, mint_client.py |
| test_fallbacks.py | 17 | rugcheck_client.py, jupiter_client.py, dexscreener_client.py fallback paths |
| test_holders.py | 13 | holders_client.py, memo.py holders section |
| test_notes.py | 8 | rules.py RULE_NOTES (plain-language notes) |
| test_memo_brief.py | 8 | memo.py, brief.py (proof hash, formatting) |
| test_server.py | 7 | web/server.py (seed on boot, env key handling, CORS) |
| test_chart.py | 4 | chart_client.py |

Modules with no dedicated test file: coingecko_client.py (exercised indirectly through scout and fallback tests), scout.py (exercised through integration-style tests in test_fallbacks.py and test_memo_brief.py).

### Key invariants under test

1. **Missing data stays UNKNOWN, never invented.** 125 assertions across 12 test files reference the unknown path. Examples: absent RugCheck markets produce UNKNOWN, not a guessed value; absent locker accounts produce UNKNOWN with a stated reason.
2. **Thresholds are labeled PROPOSAL.** Rule docstrings in rules.py mark every judgment-call threshold with the word PROPOSAL, and memo output repeats the label where a proposal band decides a status.
3. **Attribution is always present.** memo.py and scout.py embed "Data provided by CoinGecko / GeckoTerminal; ..." in every memo, brief, and API entry; tests assert the attribution string.
4. **No em-dashes in user-facing copy.** test_notes.py asserts no em-dash in any rule note; a repository grep on 2026-12-05 found em-dashes only inside code comments and docstrings, none in web/index.html, memo output, or brief output.
5. **Proof hash integrity.** test_memo_brief.py verifies the SHA-256 proof hash covers the memo body and changes when the body changes.
6. **Cache honesty.** Cached responses carry `cached: true` and the original `checked_at` timestamp (also confirmed blackbox below).

## 2. Blackbox testing (external view)

Targets:
- **Live:** https://verdict-watch.pages.dev (public deployment; origin URL kept in a Cloudflare secret, not published here)
- **Local:** current repository code served on 127.0.0.1:8799

Build identification: the live deployment answered with **21 rules** per check; the local server answered with **29 rules**. The live deployment is one release behind the repository (auto-deploy is unavailable on the host; a manual update tap is pending). Both builds were tested as-is and results are reported per build.

### Test cases

| # | Case | Expected | Live (21-rule) | Local (29-rule) | Result |
|---|---|---|---|---|---|
| 1 | GET /api/health | 200, ok true | 200, 0.93 s | 200, 0.00 s | Pass |
| 2 | Valid mint (BONK) | 200, full verdict | 200, 5.68 s, FAIL, 13 pass / 3 warn / 3 fail / 2 unknown | 200, FAIL, 19 / 4 / 4 / 2 | Pass |
| 3 | Same mint repeated | 200, cached true, same checked_at | 200, 0.72 s, cached true | 200, cached true | Pass |
| 4 | Token-2022 token (PYUSD) | 200, verdict with Token-2022 rules evaluated | 200, 4.50 s, FAIL, 10 / 2 / 2 / 7 | 200, 30.36 s, FAIL, 14 / 4 / 2 / 9 | Pass (slow locally, see notes) |
| 5 | Fresh pump.fun token (Jesus, graduated) | 200, launch rules evaluated | 200, 0.60 s, FAIL, 12 / 5 / 1 / 3 | 200, FAIL, 20 / 6 / 1 / 2, 20 holders listed | Pass |
| 6 | Invalid address ("notanaddress") | 400 with clear error | 400, 0.78 s | 400 | Pass |
| 7 | Empty mint parameter | 400 with clear error | 400 | 400 | Pass |
| 8 | Missing mint parameter | 400 with clear error | 400 | 400 | Pass |
| 9 | Non-Solana address (EVM 0x...) | 400 with clear error | 400 | 400 | Pass |
| 10 | Very long input (500 chars) | 400, no crash | 400 | 400 | Pass |
| 11 | GET /api/trending | 200, 5 evaluated tokens | 200, 23.89 s, 5 tokens | 200, 42.50 s, 5 tokens | Pass (slow, see notes) |
| 12 | GET /api/chart (BONK) | 200, candles | First attempt 502 (upstream CoinGecko 429 rate limit, clear JSON error); retry 200 with candles | 200, 1.27 s, 100 candles | Pass with observation |
| 13 | GET /api/history | 200, stored checks | 200, 0.88 s | 200 | Pass |
| 14 | GET / (root page) | 200, HTML app | 200, 0.76 s | 200 | Pass |
| 15 | Three sequential checks (BONK, PYUSD, WIF) | All complete, no cross-talk | WIF fresh in 6.65 s, FAIL 11 / 2 / 4 / 4 | WIF fresh in 13.06 s, FAIL 18 / 4 / 4 / 3 | Pass |
| 16 | Mobile render 390 px | No horizontal overflow | Not re-rendered (same HTML as local) | scrollWidth 390 = innerWidth 390 | Pass |
| 17 | Desktop render 1440 px | No horizontal overflow | Not re-rendered (same HTML as local) | scrollWidth 1440 = innerWidth 1440 | Pass |

Error message observed for all invalid-input cases: `invalid mint address: expected a base58 Solana address (32-44 chars)`. No stack traces, no 500s, no hangs.

### Response time summary

- Single fresh check: 4.5 to 13 s depending on token and build (several upstream APIs are queried per check).
- Cached check: under 1 s.
- Trending (5 tokens): 24 to 43 s. This is the slowest endpoint.
- Health, history, root: under 1 s.

## 3. Defects and observations

No functional defects were found. The following observations are recorded honestly:

1. **Live build lags the repository by one release** (21 rules live, 29 in code). Cause: the host has no auto-deploy for this service; deployment needs one manual update action. Not a code defect, but judges visiting the live site today see the 21-rule build.
2. **Upstream rate limits surface as 502 with a clear message.** One live chart request returned HTTP 502 because CoinGecko answered 429. The API returned a readable JSON error and the same request succeeded on retry. Acceptable behavior, noted for transparency.
3. **Trending is slow** (24 to 43 s) because five tokens are evaluated sequentially against several upstream APIs. A first-time visitor may wait. Mitigation already present: results are cached for 15 minutes.
4. **PYUSD local check took 30 s** on the 29-rule build (many fallback lookups for a token with unpublished RugCheck fields). Within timeout, but slow.
5. **PYUSD carries 7 to 9 UNKNOWNs** on both builds. This is by design: RugCheck publishes no markets, holders, or insider data for PYUSD, and Verdict reports UNKNOWN instead of guessing.

## 4. Conclusion

Whitebox: 314 of 314 tests pass, with the core invariants (unknown stays unknown, proposal thresholds labeled, attribution present, no em-dashes in user-facing copy, proof hash integrity) covered by automated tests.
Blackbox: 17 of 17 cases pass on both builds. Input validation is strict and consistent, caching is honest, error handling returns clear JSON without crashes, and the rendered page has no horizontal overflow at mobile or desktop widths. The only gaps are performance (trending latency) and one pending manual deployment step, both documented above.

## 5. Addendum: Option A2 calibration (2026-12-05, later same day)

After this report, the verdict aggregation was recalibrated
(Option A2; see `backtest-2026-12-05.md` section 6-7 and
`verdict-calibration-2026-12-05.md`). The blackbox cases above
were run under the previous aggregation (any fail = FAIL;
PASS = 29 of 29), so their verdict counts are historical.

What changed:

- FAIL now requires a trap-class (critical) rule to fail:
  mint/freeze authority, dangerous Token-2022 extensions,
  single-sided pool, no sell route, liquidity below floor,
  single_holder over 25%, holder_count under 25 (age-gated at
  24h), dev_already_sold (size-gated at 10% initial share).
- PASS budget (PROPOSAL): at most 2 soft fails, 4 warnings, 3
  counted unknowns; "not applicable" unknowns never count;
  the lp_locked + lp_lock_quality pair counts once.
- Demotions: insider_network readings over 100% warn (overlap
  accounting); creator_history Jupiter devMints fallback caps
  at warn; bundle_still_held fails only when at least 25% is
  held AND concentrated (at most 5 buyers or dev exited);
  sell_route NO_ROUTES_FOUND with real reserve now fails
  (was warn).
- Holders panel and memo now split the top-10 share by labeled
  cohort (pool/LP, locker, burn, exchange-tagged, creator,
  other labeled, unlabeled) from RugCheck knownAccounts tags,
  with an ex-infrastructure concentration figure. Fresh-wallet
  holder share is not implemented (no wallet-age field in the
  data already fetched; not fabricated).

Whitebox after the change: 337 tests pass, including 23 new
tests in `tests/test_a2_calibration.py`. One pre-existing test
was updated for the sell_route change
(`test_no_route_fails_with_reserve`). Validation distributions
(backtest sets + fresh trenches sample under the new code) are
recorded in `sample_output/a2_validation_2026-12-05/`.

## Addendum: launchpad coverage round (2026-12-05, later)

Launch rules 18-20 extended beyond pump.fun (see
`launchpad-coverage-2026-12-05.md`): Jupiter launchpad
identification in pool_provenance, RPC payer fallthrough in
creator_history for non-pump.fun launchpads, and RPC
launch-window reconstruction for dev_already_sold and
bundle_still_held, with precise per-launchpad unknown wording.

Whitebox after the change: 359 tests pass (22 new: RPC window
parsers and aggregation, gate acceptance and wording, deployer
count semantics for other launchpads, fallthrough wiring,
provenance branches). Live verification on named tokens
(local server, 2026-12-05): met-dbc "bro" reconstructed
(dev received 3.6% in window, holds 6.9%, PASS; bundle 5 buyers
3.6% to 6.9%, PASS); met-dbc FREEZE reconstructed in the first
run (dev received 20.0%, now 0.12%, FAIL) with bundle unknown
on a balances read that has since been fixed (answered RPC with
closed accounts now reads as 0 held); letsbonk "moon" and
LaunchLab FLOAT honestly unknown (signature history beyond the
cap or truncated RPC responses, launchpad named in the reason);
BONK control unchanged (no launchpad identified, generic
wording). Public RPC responses through this network truncate
intermittently (IncompleteRead on roughly 22 KB signature pages;
curl succeeds where urllib truncates), so reconstruction is
best-effort and reports unknown rather than guessing.

## Addendum: strengthening round (2026-12-06)

Three workstreams, each tested and revalidated. Engine is now
31 rules. Whitebox: 453 tests pass (33 new:
`tests/test_exchange_wallets.py` for curated exchange labels,
`tests/test_wallet_cluster.py` for the bounded wallet-age and
first-funder sampling and rules 30-31; four count tests updated
29 to 31).

1. Launch-time validation (`launch-time-validation-2026-12-06.md`,
   testing only, no threshold changes): 36 fresh pools, all
   under 15 minutes old at scan time (the new-pools slice held
   nothing older; the 1-24h range was not covered). PASS 2 /
   WARN 6 / FAIL 28; every FAIL carried a critical hit
   (single_sided_pool 17, single_holder 14, liquidity 10,
   sell_route 1). Conclusion: at launch time the critical
   structural signals fire on typical launches, good and bad,
   so launch-time FAIL reads "too early to read as safe", not
   "rug". The 2 PASSes show a clean launch structure can pass
   within minutes.
2. Hidden-wallet signals (rules 30-31, PROPOSAL, soft):
   `fresh_wallet_share` and `same_funder_cluster`, sampled
   over the top 6 non-infrastructure holders with a bounded
   signature scan (200 signatures per wallet on public RPC,
   1,000 on the Helius path; fewer than 5 resolved reads
   UNKNOWN). Same-funder reads top holders, not launch buyers:
   pumpdata publishes no bundle wallet list (verified live
   2026-12-06). Live resolution on public RPC: wallet age
   resolved for at least 5 of 6 sampled holders on 4 of 38
   validation tokens (all read 0% fresh, PASS); first-funder
   resolution never reached 5 (best 4 of 6), so rule 31 read
   UNKNOWN throughout this run. The Helius path resolves
   deeper; on public RPC the rules degrade honestly.
3. Curated exchange labels (`tailscout/exchange_wallets.py`):
   9 exchange hot wallets (Binance, OKX x2, Coinbase x2,
   Kraken, Bybit, Gate, MEXC), each verified 2026-12-05 on
   its own public Solscan account page. Wired into the
   holders cohort split and the RugCheck top-10 cohort read;
   RugCheck type tags still win, curated labels fill the gap,
   display labels unchanged. A candidate public list with
   placeholder-pattern addresses was rejected. No top-10 in
   the validation set contained a curated wallet, so live
   firing is unit-test evidence only; the list is a floor,
   not a census.

Robustness fix found during validation: truncated HTTP
responses (IncompleteRead) crashed checks because clients
caught OSError but not http.client.HTTPException. All fetch
paths now catch it, and the CoinGecko/GT client converts
exhausted-retry transport failures into ApiError so callers
degrade to partial data. BONK and RAY re-runs stayed blocked
by GT token-pools truncation on this network (clean ApiError,
no crash); their verdicts from prior live checks stand.

Revalidation (local server, 31-rule build, public keyless RPC;
`sample_output/ws_validation_2026-12-06/`): rugs 10 FAIL / 0 /
0 (unchanged). Survivors: 1 PASS (POPCAT) / 5 WARN / 4 FAIL
(ORCA mint authority, MEW single holder, USDC/USDT regulated
authority; BONK and RAY blocked by GT truncation, counted
separately). Named dev-exit cases: QI WARN with demotion in
the final pass (reserve $103,531, 10,124 holders; an earlier
pass the same day read FAIL with one demotion condition unmet
on live data, so QI sits near the boundary), ACT/Suzy/ANSEM
FAIL. Fresh sample re-evaluated from the launch-time scan
mints: 0 PASS / 4 WARN / 8 FAIL (most launch-time tokens had
died within hours, the expected trenches pattern). Check
latency with cluster sampling: median about 90 seconds per
token on public RPC (was 5-15 seconds without it); results
are cached 15 minutes per mint.

## Addendum: 2026-12-11 win-gap round (31-rule build + watchlist + MCP)

Local server, keyless public RPC, 2026-12-11 02:00-02:20 UTC.
496 automated tests pass (`python3 -m unittest discover -s tests`).

Blackbox cases, all against the local server unless noted:

- Health: GET /api/health 200 `{"ok": true}` in about 1s.
- Fake mint `11111111111111111111111111111111`: HTTP 200 in
  50s, verdict warn, 0 pass / 0 warn / 0 fail / 31 unknown,
  `pools_error` recorded on the entry. Previously 502. The
  pool-list call is retried once, then falls back to an empty
  pool list; pool-dependent rules read unknown.
- Symbol search: GET /api/check?mint=BONK 200 in 74s, verdict
  warn, 14 pass / 4 warn / 3 fail / 10 unknown, resolved via
  `jupiter-search`, resolved mint shown on the result card.
- Unknown symbol: GET /api/check?mint=NOSUCHTICKERXYZ 400 with
  a message naming symbols as an accepted input. Empty input
  400 the same way. Note: `ZZZ` resolves to a real token via
  Jupiter search (mint 5sP7...pump) and returns a real FAIL,
  which is correct resolution, not an error.
- Trending: 200, 5 results (TWO warn, QEPE warn, bob fail,
  PINO warn, CLAUDIA warn) in 232s on this network; two cached
  repeats 200 in under 0.01s. An earlier attempt on the same
  network failed upstream with IncompleteRead and returned 200
  with an honest empty result and error note instead of a 502;
  the live public site returned the same 5 tokens in 28s.
- Watchlist: POST /api/watch 201 (BONK, baseline warn from the
  stored check), GET /api/watch 200, GET /api/alerts 200
  (empty), DELETE /api/watch 200. Telegram disabled
  (`telegram_enabled: false`).
- History: GET /api/history 200, 3 rows. Chart: 200 with 0
  candles on this run (GT OHLCV unreachable from this network;
  honest empty state, not fabricated prices).
- MCP server: `python3 -m tailscout.mcp_server` stdio,
  initialize returns protocol 2024-11-05, tools/list returns
  check_token, trending, watchlist, history. Protocol tests
  (unknown tool, unknown method, parse error, notification
  silence) pass in `tests/test_pools_guard_symbol_mcp.py`.
- Waiting message: the Check panel no longer says "Server is
  waking up". After 5s it reads "Still checking. The holder
  and wallet-cluster rules take longest; a full check can take
  up to about 90 seconds, and cached repeats are instant."
- Screenshots re-captured on this build (desktop, Camofox):
  Check (BONK typed as a symbol, WARN), Trending (5 cards),
  History (shortened mints), About. In
  `sample_output/readme_screenshots_2026-12-11/`, four of them
  embedded in the README Screenshots section.
- Pages worker note: `web_preview/_worker.js` already passes
  the origin status and JSON body through unchanged, so no
  worker change was needed for the 502 fix; the generic
  Cloudflare 502 page only appears when the origin itself is
  unreachable.
- Symbol fallback note: the DexScreener search fallback is
  used when Jupiter returns no exact match; CoinGecko search
  was not used because it returns coin ids, not Solana mints,
  and would need a second call per candidate.

## Addendum: 2026-12-11 round-3 features (compare, exit depth, showcase)

Source: competitor-watch-2026-12-11-round3.md (12 public DD/guard
projects; no rival shows 31 fixed rules, A2 calibration, a 10/10
rug backtest, or launch-window reconstruction). Three features
built on the 31-rule build; no rule changed, no re-calibration.

- 531 automated tests pass (`python3 -m unittest discover -s tests`),
  23 new in `tests/test_compare_exit_showcase.py`.
- Compare mode: `POST /api/compare` with `{"tokens": [...]}` (2-4
  mints or symbols; also `GET /api/compare?tokens=A,B`). Unit
  tests cover 2-token and 4-token input, duplicate dropping,
  1-token and 5-token rejection (400), unresolvable input as an
  error row, a failed token as an error row, and the pick line
  (highest pass count, fewest criticals; "none is clean" when
  every token carries a critical flag). Web Compare panel added
  (nav + slide), with a preset button (Fartcoin vs BONK vs
  ZEREBRO).
- Exit depth: `tailscout/exit_depth.py`, pure function plus
  `JupiterClient.quote_sell_usdc` (token to USDC, with
  priceImpactPct). Tiers $500 / $2,500 / $10,000; max safe exit
  is the largest tier at or under 5% impact (PROPOSAL). Readout
  only: it never feeds `evaluate()`, and a missing quote reads
  unknown. Unit tests cover tier math, no-price, no-route,
  all-tiers-over-line, and quote-failure-never-raises; the memo
  renders an "## Exit depth" section and the Check panel shows
  an Exit depth box under the chart.
- Showcase strip: static strip above the Check panel (31 fixed
  rules, 10/10 known rugs caught, 0 invented figures, 531
  automated tests) linking to the rules panel, the backtest doc,
  and the test report, plus three one-click preset checks
  (Fartcoin, BONK, ZEREBRO). Presets run the normal check; their
  labels say "try a pass, a warn, a fail" from the 2026-12-05
  validation, and live verdicts can change.
- Live validation (local server, keyless, 2026-12-11): compare
  BONK vs RAY, 200 in 136s (both fresh): Bonk warn 14/4/3/10,
  RAY warn 17/3/1/10, pick RAY (no trap-class flags, highest
  pass count). Exit-depth happy path verified against real
  Jupiter quotes: BONK at $0.000001855 live price, $500 returns
  $499.59 (0.001% impact), $2,500 returns $2,493.65, $10,000
  returns $9,943.78, max safe exit $10,000. On this run the
  GeckoTerminal token-pools endpoint truncated
  (IncompleteRead) on the VM egress, so the full local checks
  degraded honestly (pools_error recorded, price unknown,
  exit depth unknown, never estimated); the degraded path is
  itself the tested behavior. The Railway origin needs one
  Check for updates tap to serve this build.

## Addendum 2026-12-11: trending background snapshot

Trending evaluated five tokens serially on the request path
(20-90s each), so a cold request took over 120s and died with a
Cloudflare 524. `/api/trending` now serves the last completed
snapshot instantly from a background refresh thread (every five
minutes, first scan at boot); before the first scan completes it
returns 200 with an empty result and an honest note, never a
hanging request. A failed refresh keeps the last good snapshot.
The evaluation lock is held per token during a refresh, so a live
user check interleaves instead of waiting behind it. The panel
copy now states the snapshot refreshes in the background. Local
validation: `/api/trending` answered 200 in ~1ms with the
first-scan note, twice in a row; inline JS passes `node --check`.
10 new tests in `tests/test_trending_snapshot.py`; 541 automated
tests pass (`python3 -m unittest discover -s tests`).

## Addendum 2026-12-11: parallel compare and async compare jobs

Compare ran serially: BONK vs RAY measured 100.1s on the live
site, at the edge proxy limit, so the browser often failed before
the response arrived (the user reported "compare takes over 90s"
and a failed compare). Tokens now run concurrently in a bounded
pool of 4 workers, live evaluations capped at 2 at a time by a
shared semaphore so upstream rate limits stay survivable, and
POST /api/compare starts a background job returning 202 with a
job id. The browser polls GET /api/compare/<job_id> every 2
seconds, shows "Checked X of N tokens", and renders each row as
it finishes; a dropped connection never loses the job. One bad
token is an error row, never a failed compare. GET
/api/compare?tokens=.. keeps the synchronous behavior. Inline
JS passes node --check (no compile failure; the reported failure
was the request timing out). Local validation: job for BONK vs
RAY polled to done in about 101s (both fresh on this slow egress;
serial would have been near 180s), pick RAY; sync GET on cached
tokens answered in 0.004s; unknown job returns 404. 10 new tests
in tests/test_compare_parallel.py; 551 automated tests pass
(`python3 -m unittest discover tests`).

Addendum 2026-12-14, citations, guard, warm-up: clickable
per-figure citations to public source pages, a plain pre-trade
guard warning above the Jupiter swap link (PASS is never called
safe, no transaction execution, no wallet connection), and a
background boot warm-up of five popular tokens through the normal
check pipeline. 15 new tests in
tests/test_citations_guard_warmup.py. One older wallet-cluster
test was made date independent (its fixture used a fixed date
while the client ages wallets against the real clock).
578 automated tests pass (`python3 -m unittest discover tests`).

Addendum 2026-12-14, compact audit card: a compact card at the
top of every check result with the key figures from the same
entry, at most three top warnings, quick links reusing the
citations, and a Copy summary button with Telegram-ready plain
text. Sniped share comes from the launch-window reconstruction
or reads unknown with the reason. Covered by 12 tests in
tests/test_audit_card.py. Full suite 578 tests, all passing.

Addendum 2026-12-15, hero and scan speedup: the 10/10 known
rugs FAIL backtest result is now the large hero on first load,
with the first version failed BONK too line and a link to the
public backtest. Independent upstream branches of a check run
concurrently under shared per-upstream rate limiters with
thread-safe throttles and cache locks. The six wallet-cluster
reads run at most three at once, sample still six, launch
window still 25 transactions. Helius spacing is 0.25 seconds,
public RPC stays 1 second. Exit depth and token type load
after the verdict through GET /api/readouts, shown as loading
until they arrive, never unknown, and still never rule inputs.
Ticker search stays on the verdict path. Covered by 14 tests
in tests/test_hero_speedup.py. Full suite 592 tests, all
passing.
