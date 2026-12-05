# GAP 2 spike: per-wallet wash churn (2026-12-05)

Question: can a bounded sample of recent pool trades be fetched
free to detect same-wallet buy-sell churn within a window?
Current `wash_proxy` is volume/liquidity ratio only (pool-level
turnover, blind to per-wallet churn).

Verdict: IMPLEMENTABLE within a bound of exactly 1 keyless
GeckoTerminal public API call per check (~0.6-1.5s observed),
returning the last 300 pool trades with wallet addresses.
Implemented as rule 21 `wash_churn` (sampled), see "What changed
in code" below. Nothing was fabricated: every number below was
measured live on 2026-12-05 (~09:54-10:10 UTC).

## Endpoint evidence

### 1. GeckoTerminal trades (CHOSEN)

- `GET https://api.geckoterminal.com/api/v2/networks/solana/pools/{pool}/trades`
  -> 200 KEYLESS, 300 trades in one response, 0.60-1.52s latency
  across 8 measured calls.
- Fields per trade (verified live): `tx_hash`,
  `tx_from_address` (WALLET, present on 300/300 sampled trades),
  `kind` (buy/sell; consistent with from/to token direction on
  300/300), `from_token_address`, `to_token_address`,
  `from_token_amount`, `to_token_amount`, `volume_in_usd`,
  `block_timestamp`, `block_number`, `is_anomalous`.
- `tx_from_address` semantics cross-checked against Solana RPC
  `getTransaction` (jsonParsed): equals the transaction fee payer
  / sole signer (sample tx VrCh7duH...: GT from
  Em8J3gBWapfVBGVhVipwQnLrqCvnWBnLajw6XFsFECPF = RPC fee payer).
- `page`/`limit` params are ignored (fixed last-300 sample);
  `trade_volume_in_usd_greater_than` works as a filter (min vol
  $100.04 respected) but is not used (volume weighting handles
  dust; sampled min trade was $0.0004).
- Sample window varies with activity: BONK top pool 300 trades =
  ~37 min; WIF top pool ~112 min; BB84 (thin trending) ~19 hours.
  A brand-new pool returned 2 trades / 1 wallet / $5.39 (rule
  gates this to UNKNOWN, see below).
- CoinGecko Onchain equivalent
  (`/onchain/networks/solana/pools/{pool}/trades`) returns 401
  without an API key on both demo and pro bases (verified live),
  so the client always uses the GT public endpoint, which is
  also the production path (hosted backend runs keyless).

### 2. DexScreener (REJECTED: no trades endpoint)

- `/latest/dex/pairs/solana/{pool}/trades` -> 404.
- `/latest/dex/trades/solana/{pool}` -> 404.
- Pair payloads (`/latest/dex/pairs/...`, `/latest/dex/tokens/...`,
  `/token-pairs/v1/...`, all 200 keyless) carry only aggregate
  `txns` counts and `volume` per window, no per-trade wallets.

### 3. Solana RPC (REJECTED: cost + reliability)

Measured on the BONK top pool
(5zpyutJu9ee6jFymDGoK7F6S5Kczqtc9FomP3ueKuyA9, Orca BONK/SOL,
reserve ~$172k, h24 volume ~$802k at spike time):

- `getSignaturesForAddress(pool, limit=50)`: 200, 0.57s, 50 sigs,
  8/50 failed transactions (must be filtered).
- `getTransaction` x5 at a 1.0s throttle (same as existing
  clients): 2/5 hit HTTP 429 "Too many requests for a specific
  RPC call", 2/5 needed `maxSupportedTransactionVersion: 1`
  (error -32015 with 0), 1/5 parsed. Latency 0.47-0.71s each.
- Cost for ~50 trades: 1 + 50 calls, ~51s+ of throttle alone at
  the safe 1s interval, still 429-prone, plus per-DEX parsing
  (aggregator programs, token-balance deltas, failed txs).
  GT gives 300 trades with wallets in 1 call. RPC path rejected.

## Sample churn numbers (live, last-300 trades per pool)

Metrics: both-sides share = % of sampled USD volume from wallets
on both buy and sell sides; matched share = 2*min(buy,sell) per
wallet summed / total; rapid share = volume-matched round trips
with buy and sell of the same wallet within the window (greedy
nearest pairing, either order).

| Pool | Span | Vol | Wallets | Both | Matched | Rapid 5m | Rapid 10m |
|---|---|---|---|---|---|---|---|
| BONK top (Orca) | ~38 min | ~$5.3k | 101 | 79.5% | 45.0% | 23.9% | 27.6% |
| WIF top | ~112 min | ~$31.6k | 14 | 91.2% | 67.8% | 2.6% | 22.4% |
| BB84 (thin trending) | ~19 h | ~$18.2k | 153 | 63.6% | 43.1% | 1.9% | 2.9% |

Key calibration facts:

- Plain matched/both-sides shares are HIGH on healthy majors
  (45-68% matched), driven by arbitrage/scalping bots: one bot
  wallet (MfDuWeqSHEqTFVYZ7LoexgAK9dxk7cy4DFJWjWMGVWa, a regular
  System-owned wallet, ~298 SOL) was 72.0% of WIF sampled volume
  (236 trades) and 26.6% of BONK's. Gating on matched share
  would false-flag majors, so it is reported but never gated on.
- Rapid share at 5 minutes separates better (BONK 23.9%, WIF
  2.6%, BB84 1.9%) than at 10 minutes (both majors in the 20s;
  WIF's dominant bot cycles on a 5-10 min cadence).
- No sampled tx had both buy and sell legs under one tx_hash;
  `is_anomalous` was False on all 900 sampled trades (counted
  and reported by the client, not excluded).

## Rule design (rule 21, `wash_churn`, sampled)

- Gating metric: rapid round-trip share, 5-minute window.
- Bands (PROPOSAL, extreme-only, calibrated so all three live
  pools PASS with margin; pure wash = 100% by construction):
  PASS <=35%, WARN 35-65%, FAIL >65%.
- Minimum sample gate (PROPOSAL): >=30 trades, >=5 unique
  wallets, >=$50 sampled volume, else UNKNOWN with the actual
  sample figures in the reason.
- Reason string reports rapid %, matched %, both-sides %,
  sample n / wallets / USD / window span, and labels the source
  "sampled ... wallet = tx fee payer; GeckoTerminal sampled
  trades". `wash_proxy` is unchanged (turnover + churn are
  complementary signatures).
- Honest limits: sybil wash split across many wallets is
  invisible to per-wallet churn; a shared fee-payer account
  would merge users and overstate churn; only the last 300
  trades are sampled.

## Cost bound per check

- Exactly 1 GT public GET (throttled 2.1s like other GT calls,
  cached per pool in-process; web checks are also cached 15 min
  in SQLite). Observed latency 0.6-1.5s. No RPC, no key, no
  extra CoinGecko quota. `--no-trades` skips it (rule UNKNOWN).

## What changed in code

- `tailscout/trades_client.py` (new): GT trades fetcher + pure
  parser + pure churn computation (both-sides / matched / rapid
  shares, top-wallet share, anomalous count).
- `tailscout/rules.py`: rule 21 `wash_churn` + RULE_NOTES entry;
  `evaluate()` gains `trades=` param; docstring updated (wash
  churn removed from honest gaps, sampled limits stated).
- `tailscout/scout.py` + `web/server.py`: fetch and pass trades;
  sources map (`wash_churn: geckoterminal-trades`), entry
  payload (`trades` / `trades_error`); `--no-trades` flag.
- `tailscout/memo.py`: rule source label, "Sampled wash churn"
  key figure, trades-error caveat, PROPOSAL list updated.
- `tests/test_wash_churn.py` (new, 22 tests: parsing, churn math
  incl. pure-wash 100% and one-way 0%, bands/boundaries, gates,
  memo). Rule-count assertions updated 20 -> 21 in
  `tests/test_launch.py`, `tests/test_notes.py`; clean-pass
  fixtures in `tests/test_rules.py` pass a clean trades sample.
  Suite: 224 tests pass with this change alone (256 including a
  concurrent locker-client change in the same working tree).
- `README.md`: 21 rules, table row 21, honest-limits
  bullet rewritten (sampled limits instead of "uncovered").
- Live verification after implementation: BONK top pool via the
  new client -> `wash_churn pass | sampled rapid churn 23.9%
  (same wallet buys and sells within 5 min; matched round-trip
  45%, both-sides 80%; sample: 300 trades, 101 wallets, $5,283
  over 38 min; wallet = tx fee payer; GeckoTerminal sampled
  trades) (<=35% PROPOSAL line)`.

Not pushed (per task). Demo-video script still says "20 fixed
rules" (left untouched; update before recording if desired).
