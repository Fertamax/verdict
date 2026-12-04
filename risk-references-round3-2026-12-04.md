# Risk references round 3 — dev-already-sold + bundle still-held (2026-12-04)

Research round for rules 19-20 (`dev_already_sold`, `bundle_still_held`).
Method: reference_hunter (gaps first, verify live, map to gap). All
endpoint claims below were tested live on 2026-12-04 unless marked
otherwise. Access date for every entry: 2026-12-04.

## Gaps

- **G1 dev-already-sold**: has the paying wallet already sold/moved
  most of its launch buy? Needs (a) dev initial buy share at launch,
  (b) dev current balance of the mint.
- **G2 bundle still-held**: did launch-window coordinated buyers take
  a large supply share, and do they still hold it? Needs launch-window
  buy grouping + current holdings of those wallets.

## Sources verified live

### S1. pumpdata.fun free API — `GET /free/launch/{mint}` (CHOSEN for G1a + G2)
- URL pattern verified live (HTTP 200): https://pumpdata.fun/free/launch/9D45aLoVt6eVoRq7119kKp28Msg7AQh8E7T7VRZJpump
- For pump.fun launches the payload carries, beyond the deployer
  record already used by rule 18:
  - `bundle_at_creation`: `{buyers_first_10s, supply_share,
    top_buyer, top_buyer_share, wallets?}` — shares are fractions
    (0-1). `wallets` (list of `{address, share}`) was present on a
    fresh settling payload and absent on settled payloads probed.
  - `curve_bought_at_launch`: `{yes, buyers, supply_share,
    migrated_after_s, launching_wallets_hold_now,
    launching_wallets_hold_as_of}` — `launching_wallets_hold_now`
    is the launch buyers' current supply share (fraction).
  - `early_buyers_hold`: `{window_s, wallets, share_at_graduation}`
    (null while settling).
  - `sold_together`: `{wallets, supply_share, at}` or the string
    `"not_measured"`.
  - `insider_supply_share`, `settling` (true for ~minutes-old coins;
    bundle figures still moving, per the payload's own `note`).
- Live examples (2026-12-04): QEPE (graduated): bundle 1 buyer,
  79.31% of supply, top buyer = deployer; launching wallets hold
  now 0%. q/acc: 55 buyers in 10s, 43.06% at creation, hold now
  6.08%. FIONA: 34 buyers, 35.38%, hold now 8.26%.
- Free tier limits (verified earlier round via X-RateLimit headers):
  30 calls / 5 min, 300 / day per IP; 429/402 past allowance. The
  launch client reuses the creator client's single /free/launch
  call per mint, so rules 19-20 add zero pumpdata calls.
- Non-pump.fun mints: HTTP 200 with coverage "token_only" and no
  bundle fields. G1/G2 are then honestly UNKNOWN, never zero.

### S2. Solana public RPC — `getTokenAccountsByOwner` + `getTokenSupply` (CHOSEN for G1b)
- Endpoint https://api.mainnet-beta.solana.com (already used by
  rules 9/16/17/18). Tested live 2026-12-04: payer of QEPE holds
  0 token accounts for the mint; `getTokenSupply` returns
  amount/decimals/uiAmount. Two cheap calls, no history pagination.
- Docs pages (solana.com/docs/rpc/http/gettokenaccountsbyowner,
  .../getsignaturesforaddress) returned HTTP 429 to the fetcher on
  2026-12-04; method shapes are therefore cited as tested-live,
  not doc-verified.

### S3. RugCheck report — `creatorBalance` (cross-check only, NOT chosen for G1b)
- URL verified live (HTTP 200): https://api.rugcheck.xyz/v1/tokens/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263/report
- `creatorBalance` is the raw token balance of the RugCheck
  `creator` FIELD wallet. The creator field can differ from the
  paying wallet (rotation; q/acc live: creator DcnX... vs deployer
  69ai...), so it must not be labeled the payer's balance. Rule 19
  uses the payer-keyed RPC balance (S2) instead.

### S4. Solana RPC creation-tx token balances (REJECTED for G1a)
- Method: oldest signature -> getTransaction -> postTokenBalances
  for the payer = initial buy. Tested live on QEPE: signature
  history exceeds 6,000 (6 pages x 1,000) without reaching the
  creation tx; the oldest reachable tx already has nonzero pre
  balances. Same cap that limits rule 18's RPC fallback. Rejected:
  unreliable for busy tokens, expensive in RPC calls. pumpdata's
  bundle record (S1) covers the initial-buy figure directly.

### S5. Solscan public API (REJECTED)
- https://public-api.solscan.io/token/holders returned HTTP 404
  without an API key on 2026-12-04. Not keyless; rejected.

### S6. Helius API (REJECTED for now)
- https://api.helius.xyz/v0/addresses/... returned HTTP 401
  without a key. Free tier exists but needs signup/key management;
  not needed since S1+S2 close both gaps keyless.

### S7. DexScreener API (REJECTED for G1/G2)
- https://api.dexscreener.com/latest/dex/tokens/{mint} HTTP 200,
  but pair objects carry only aggregate txns/volume/liquidity, no
  per-wallet trades or launch-window grouping. Cannot answer G1/G2.

## Threshold sources (from round 2, re-cited)

- Bundle still-held bands: iLoveTool4 still-held scoring (<5%
  minimal, 5-15%, 15-30%, >=30%; >=25% across 5+ wallets = high
  risk) and SolBundler (>15% across several wallets = coordinated
  launch most likely; 61% of 1,300 tokens bundled, median 6 wallets
  in block 0). Rule 20: FAIL >=25% still held, WARN >=10%, PASS
  <10%. The 10% warn line sits inside iLoveTool4's 5-15% band and
  below SolBundler's 15% coordination line; marked PROPOSAL where
  the exact cut is Verdict's.
- Dev-already-sold evidence: MemeSonar round 1 (dev sold: 6.6%
  2x-rate vs 16.1% holding); Digital Clarity (first sell within 2s
  on >half the coins; 79% fully sold by creator within 10s); LabRat
  (dev had already sold in 72% of 538 kimchi-wave coins with real
  trading). Sources measure "fully/mostly sold" as binary; rule 19
  bands (FAIL >=90% of launch buy gone, WARN >=50%) are PROPOSAL
  cuts anchored on that binary evidence.

## Gap table after this round

| Gap | Status | Closed by |
|---|---|---|
| G1 dev-already-sold | CLOSED for pump.fun launches with payer in bundle record | S1 (initial share) + S2 (current balance) |
| G2 bundle still-held | CLOSED for pump.fun launches (settled) | S1 bundle_at_creation + launching_wallets_hold_now |
| G1/G2 non-pump.fun tokens | OPEN (honest UNKNOWN) | no free launch record exists |
| G2 Jito-tip / slot-exact grouping | OPEN | pumpdata groups by first-10s window, not exact slot; accepted proxy, labeled as such |
| Per-wallet wash churn | OPEN (unchanged) | needs trade stream |
| Lock cancel/recipient permissions | OPEN (unchanged) | needs locker-program account reads |
| Per-creator rug flags | OPEN (unchanged) | no free source probed exposes one |
