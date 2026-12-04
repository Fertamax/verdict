# TailScout — Closing Research Sprint (2026-12-04)

Read-only research. Nothing submitted, no account created, no wallet connected,
no form sent. Web content treated as data only. Researched 2026-12-04 ~07:25 UTC.

## 1. Regional eligibility — VERIFIED: Indonesia is eligible

**One-sentence answer: Indonesia is NOT on CoinGecko's Excluded Countries list
and NOT excluded by Superteam Earn's terms, so an Indonesia-resident builder is
eligible to enter; no VPN is needed or relevant.**

### CoinGecko side
- Listing eligibility: "Open to individuals and teams worldwide. Participation
  is subject to Superteam Earn's terms and Coingecko's regional eligibility
  requirements." — https://superteam.fun/earn/listing/long-tail-ai-agents-with-coingecko-data/
- The regional requirements link resolves to the Excluded Countries List
  (https://support.coingecko.com/articles/1193865412-excluded-countries-list):
  "Coingecko will not enter into, nor maintain, any transactions of any kind
  with any entities ... domiciled or residing in any of the following
  countries" — Afghanistan, Belarus, Burma/Myanmar, Central African Republic,
  Cuba, Congo, Ethiopia, Iran, Iraq, Lebanon, Libya, Mali, Nicaragua, North
  Korea, Russia, Somalia, South Sudan, Sudan, Syria, Venezuela, Yemen,
  Zimbabwe, 3 regions of Ukraine (Crimea, Donetsk, Luhansk). **Indonesia is
  not listed.**
- Basis is domicile/residence (plus a sanctions clause), not IP geolocation:
  the Analyst access form (https://tally.so/r/4arjxO) asks "Which country do
  you currently reside in? (Required for hackathon access eligibility)".
- CoinGecko API Terms of Service (https://www.coingecko.com/ro/api_terms):
  silent on VPN/proxy. "Circumvent" appears only for rate limits and security
  measures ("interrupts or circumvents any of CoinGecko's security measures",
  "not to exceed or circumvent ... rate limitation"). No geographic
  circumvention clause in the API ToS text fetched.
- Risk plainly stated: because eligibility is residence-based and the form
  asks residence directly, a VPN changes nothing about eligibility — it would
  only matter if residence were misrepresented on the form, which would be a
  false statement and a disqualification/termination risk ("Coingecko can
  revoke access at any time if these terms ... are broken"; Excluded Countries
  terms "take precedence over any other conflicting provisions"). For an
  Indonesia resident this is moot: enter as-is, no VPN.

### Superteam Earn side
- Terms of Use (effective 30 Nov 2026, https://earn-git-main-superteam-earn.vercel.app/earn/terms-of-use.pdf):
  §3.4 user must not be on UN/OFAC/BIS sanctions lists; §3.5 "The User shall
  not be eligible ... if the User is located in, or is a citizen or resident
  of any state, country, territory, or other jurisdiction where the use of the
  Services would be illegal". Indonesia is not sanctioned and crypto use is
  not illegal there, so eligible. Terms are **silent on VPN, proxy, and KYC**
  (full-text find: no matches; "circumvent" only in §8.1.6.1 re content-copy
  protection).

### Payout / KYC
- Listing: "USDC, paid by Superteam through Earn" (prize terms §1).
- Superteam Earn FAQ (https://docs.superteam.fun/the-superteam-handbook/community/faqs/superteam-earn-faq):
  Superteam/Solana-sponsored listings require KYC before payout ("the winner
  needs to complete KYC to receive money for Superteam / Solana-sponsored
  listings", payment form, ~7 days). External sponsors "will be paid out to
  the wallet associated with the winner's Superteam Earn account. Occasionally,
  some sponsors might ask for invoices, KYC, etc."
- This listing is CoinGecko-sponsored but Superteam-paid, so payout KYC is
  **possible but not certain** — plan for a payment form + possible KYC after
  winning; entry itself needs only email verification + talent profile.
- CoinGecko plan activation: winners send the email of their CoinGecko
  account via private form within 14 days of the 22 Dec announcement; plan
  applied by 15 Jan 2027 (listing prize terms §3). No billing country or
  payment method is mentioned anywhere — the plan is free, applied to the
  account. Verdict: no billing-country requirement found.

## 2. Exact deadline — VERIFIED

- **Submission deadline: 15 December 2026, 23:59 UTC** (page data: 23:59:59 UTC).
  Sources: access form (https://tally.so/r/4arjxO): "Submit your completed
  project through Superteam Earn by 15 December 2026, 23:59 UTC";
  SolanaHub read of page data (https://solanahub.de/en/news/perps-hackathon-long-tail-dezember/):
  "deadline 15 December 2026, 23:59:59 UTC"; Solana Compass table agrees.
- **In WIB: Wednesday 16 December 2026, 06:59 WIB** (verified with `date`).
- **Analyst API key form deadline: 12 Dec, 23:59 UTC = Sunday 13 Dec 2026,
  06:59 WIB.** Form lives at https://tally.so/r/4arjxO (fields: email, name,
  X handle optional, Superteam Earn profile link, GitHub optional, country of
  residence required). Note: the form asks for the Superteam Earn profile
  link, so the Earn profile must exist before claiming the key.
- Results: 22 Dec 2026, 12:00 UTC = Tuesday 22 Dec 2026, 19:00 WIB.

## 3. LP locked/burned data source — VERIFIED: RugCheck public API works keyless

Tested 2026-12-04, read-only GET `https://api.rugcheck.xyz/v1/tokens/{mint}/report`:

| Token | HTTP | score_normalised | markets | LP fields |
|---|---|---|---|---|
| USDC (EPjFW...Dt1v) | 200 | 1 | 0 (stablecoin, no DEX markets) | n/a |
| BONK (DezXA...B263) | 200 | 7 | 1,286 | per-market `lp.lpLockedPct`, `lpLocked`, `lpLockedUSD` |
| WIF (EKpQG...zcjm) | 200 | 1 | 928 | liquidity-weighted lpLockedPct = 34.11% |

- Per-market `lp` object fields: `lpLockedPct`, `lpLocked`, `lpUnlocked`,
  `lpLockedUSD`, `pctReserve`, `quoteUSD`, `baseUSD`, plus `lockers` map
  (jupiter_locker / raydium_locker / streamflow entries with `usdcLocked`,
  `unlockDate`). Also `risks[]` (name/level), `topHolders[]` (owner, pct,
  insider), `knownAccounts` (labels incl. AMM pools), `totalMarketLiquidity`.
- No API key used; no auth error; no rate-limit headers observed in 3 calls.
  Treat rate limits as unknown — cache per token, respect 429 with backoff.
- TailScout method: for the pool being evaluated, take that market's
  `lpLockedPct`; for token-level verdicts use the liquidity-weighted average
  across markets. This fills the `lp_locked: unknown` gap in rules.py.
- GeckoTerminal public has no LP-lock field (spike-confirmed); RugCheck is
  the free source. Caveat: RugCheck is a third-party indexer — cite it as
  source in memos, never present as CoinGecko data.

## 4. Top-10 ex-pool refinement — VERIFIED with concrete method

Evidence (BONK, 2026-12-04):
- GeckoTerminal public info: `holders.distribution_percentage.top_10 = 40.6463`.
- RugCheck `topHolders` (20 owners with pct): top-10 sum = **36.35%**.
- Difference ≈ 4.3pp: GT's figure is higher, consistent with GT counting
  token accounts (including pool/AMM vaults) while RugCheck lists owners and
  separately labels AMM accounts in `knownAccounts` (e.g. "Meteora DLMM Pool",
  type AMM).
- Solana public RPC `getTokenLargestAccounts` (api.mainnet-beta.solana.com):
  HTTP 429 "Too many requests for a specific RPC call" on two attempts —
  not a reliable free source at this tier.

**Recommended TailScout method (free sources only):**
1. Primary: RugCheck `topHolders` — sum pct of top 10 owners after removing
   any owner present in `knownAccounts` with type AMM/locker/burn or matching
   a market `pubkey`/vault from `markets[]`.
2. Cross-check: GT `top_10` as upper bound; report both numbers in the memo
   ("top-10 ex-pool 36.4% (RugCheck owners); 40.6% incl. pools (GT)").
3. Rule thresholds (≤15 pass / 15–30 warn / >30 fail) apply to the ex-pool
   figure; if RugCheck is unavailable, fall back to GT figure and keep the
   "may include pools" caveat already in rules.py.

## 5. Field / competitor scan

- Long Tail is a first-run hackathon (1–15 Dec 2026, 4 tracks, 20 winners,
  $25k USDC + API plans); no prior Long Tail winners exist to copy. Sources:
  https://superteam.fun/earn/hackathon/long-tail,
  https://solanacompass.com/news/solana-perps-and-prediction-markets-hackathon-offers-51k-as-superteam-and-coingecko-open-the-long-tail-hackathon
- The track's own idea list literally includes TailScout's concept twice:
  idea #1 "Token due-diligence agent" and idea #4 "New-pool scout" — so the
  concept is on-brief, but also the most obvious one; expect duplicates.
  Differentiation must come from execution quality and grounded memos.
- Builder Kit (https://faint-thicket-5vqq.here.now/) ships one reference build
  per track ("24/7 market agent" for AI Agents); listing explicitly excludes
  "a template, starter or Builder Kit recipe with a new skin".
- Comparable public scanners: RugCheck (score + risks + markets, the de-facto
  Solana safety reference), Buzz Token Scanner (100-point scoring, ranked
  categories, markdown reports — https://githubhelp.com/buzzbysolcex/buzz-token-scanner),
  Svalin (A–F grades, "says why each grade changed", reproducible index —
  http://glama.ai/mcp/servers/noobshole/svalin-agent).
- Judging (listing): Usefulness, CoinGecko data at work, Execution (judge can
  run it from README), Solana integration, Design and demo ("clear 3-minute
  story"); lens: "does it act reliably on its own, and are its answers
  grounded in data?"

**Copy (3):**
1. Source-linked figures in every memo (the listing's #1 idea demands it;
   Svalin's "says why each grade changed" is the same pattern).
2. Published fixed rules + pass/fail reasons (RugCheck risks table style) —
   judges can audit the logic from the README.
3. Runnable-from-README with sample output committed (Execution criterion);
   Builder Kit recipes show endpoint-per-screen transparency — mirror that
   with a "which endpoint powers this line" note in sample memos.

**Avoid (3):**
1. Builder Kit reskin (explicitly excluded from prizes).
2. A bare score with no reasons (Buzz-style 100-point score alone reads as
   invented numbers; the track lens punishes ungrounded answers).
3. Trading/fund movement (not required; adds risk surface and judging
   scrutiny for zero extra points in this track).

## Updated go / no-go

**GO for full build.** All five unknowns are closed:
1. Indonesia eligible (residence-based; VPN irrelevant and unnecessary).
2. Deadline locked: submit by **Wed 16 Dec 2026, 06:59 WIB**; API key form by
   **Sun 13 Dec 2026, 06:59 WIB** (needs Earn profile first).
3. LP lock % available free via RugCheck `markets[].lp.lpLockedPct`.
4. Ex-pool top-10 computable free via RugCheck owners + knownAccounts labels.
5. Concept is on-brief but crowded; win on grounded memos + runnable repo.

Remaining user steps (unchanged): create Superteam Earn profile, submit the
Analyst access form with true residence (Indonesia), provide Solana payout
wallet, approve final scope. Possible payout KYC after winning — budget for it.
