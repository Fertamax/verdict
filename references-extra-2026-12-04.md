# TailScout — Extra References (2026-12-04)

Read-only web research. Nothing submitted, no account created, no key requested.
All URLs below were found via web search 2026-12-04; key pages were fetched
and confirmed loading. These are NEW references beyond the 19 already in
`research-closing-2026-12-04.md` (solcheck, j.tools, Coinvote, CoinGecko
docs/ToS/excluded list, GeckoTerminal, RugCheck API itself, Solana public RPC,
Superteam listing/ToS/FAQ, Tally form, SolanaHub, Solana Compass, Long Tail
page, Builder Kit, Buzz, Svalin).

Four open gaps referenced throughout:
- **G1** Paid CoinGecko endpoints untested (token info / top_holders / megafilter need Analyst key)
- **G2** GeckoTerminal authority fields not cross-checked against Solana RPC
- **G3** RugCheck bulk rate limits undocumented / untested at 50+ tokens
- **G4** pump.fun bonding-curve stage detection is heuristic (LP 100% pre-migration)

---

## 1. Solana token safety rules — more sources

### 1.1 Helius — How to Find Solana Mint, Freeze, and Update Authority
- URL: https://www.helius.dev/docs/orb/explore-authorities
- Verified: fetched 2026-12-04, loads.
- Proves/teaches: mint authority set to `null` = permanently revoked; pump.fun/LetsBonk set mint authority to null by default; freeze authority can be used maliciously to create a honeypot; best practice for memecoins is revoke freeze + update authority at launch; missing freeze-authority row on explorer = none exists.
- TailScout use: authoritative citation for the mint/freeze FAIL rules and for explaining *why* in memos. Also documents the update-authority (metadata mutability) check TailScout does not yet score — candidate new rule.
- Gaps: G2 (defines ground-truth semantics to cross-check GT fields against).

### 1.2 Scorplabs — Mint Authority vs Freeze Authority on Solana + Token-2022
- URL: https://trader.scorplabs.online/blog/solana-mint-authority-freeze-authority-token-2022
- Verified: search result with dated on-chain check (21 Aug 2026, BONK/USDC via getAccountInfo).
- Proves/teaches: one RPC `getAccountInfo` call reads mintAuthority, freezeAuthority AND Token-2022 extensions; four Token-2022 extensions a basic scanner misses — transfer fee (up to 100%), transfer hook, permanent delegate, default account state (frozen).
- TailScout use: blueprint for the RPC cross-check (G2) and for extending rules beyond classic SPL: a Token-2022 token can pass mint/freeze checks yet still trap holders via extensions. GT `is_honeypot`/gt_score may not surface these.
- Gaps: G2 directly.

### 1.3 Solana Developer Docs — Permanent Delegate (Token Extensions)
- URL: https://solana.com/developers/docs/tokens/extensions/permanent-delegate
- Verified: search result, official solana.com docs.
- Proves/teaches: permanent delegate can transfer or burn tokens from ANY account of the mint without holder signature; holders cannot revoke it; role can be reassigned via SetAuthority. Official warning: "A permanent delegate can empty any account."
- TailScout use: justifies a hard FAIL rule for permanent-delegate mints (Raydium itself blocks pool creation for them — see 1.4). Cite official docs in README rule rationale.
- Gaps: G2.

### 1.4 Raydium docs — SPL Token and Token-2022 fundamentals
- URL: https://github.com/raydium-io/raydium-docs-v1/blob/HEAD/solana-fundamentals/spl-token-and-token-2022.mdx
- Verified: GitHub file, search-indexed.
- Proves/teaches: Raydium blocks pool creation for mints with permanent delegate, non-transferable, confidential transfer; transfer hook programs can reject transfers arbitrarily.
- TailScout use: if a token trades on Raydium CPMM/CLMM, permanent-delegate risk is structurally absent — a useful negative signal; conversely tokens only on curve/other venues need the extension check.
- Gaps: G2.

### 1.5 GoPlus Solana token security API (via dev.to walkthrough)
- URL: https://dev.to/mrvlyouknowwho/freeze-authority-is-the-solana-honeypot-how-to-check-any-spl-token-in-10-seconds-free-no-wallet-15h4
- Verified: search result; API pattern `api.gopluslabs.io/api/v1/solana/token_security?contract_addresses=<MINT>` keyless.
- Proves/teaches: GoPlus returns `freezable.status`, `mintable.status`, `balance_mutable_authority`, `closable`, `transfer_fee`, `transfer_hook`, holders, dex liquidity in one call. Also warns: public indexers lag fresh mints by minutes — "too new to verify" is the honest verdict.
- TailScout use: a third independent source for authority/extension fields to triangulate GT vs RugCheck (G2); the indexer-lag warning supports an explicit "too new" state in memos instead of false passes.
- Gaps: G2.

### 1.6 Wallet Master — Best Solana Rug Checkers Compared (Nov 2026)
- URL: https://www.walletmaster.tools/blog/best-solana-rug-checkers/
- Verified: search result, dated Nov 2026, ran same token through 4 scanners.
- Proves/teaches: comparison table of what each scanner checks (mint/freeze, Token-2022 levers, liquidity, holders, bundles, dev history, free/API). GoPlus = widest contract checks, free 150k CU/month; notes GoPlus has NO bundle/sniper/dev-history checks.
- TailScout use: competitive positioning map — shows the gap TailScout can own (bundle/insider + source-linked memo) vs contract-only checkers.
- Gaps: none directly; informs differentiation.

### 1.7 Jupiter Docs — Risks and Limitations / Jupiter Shield warnings
- URL: https://docs.jup.ag/user-docs/trade/spot/risks-and-limitations
- Verified: search result, updated 2026-11-27.
- Proves/teaches: Jupiter Shield warning taxonomy: Not Verified, Low Organic Activity, New Listing, Has Freeze Authority, Has Mint Authority. Jupiter displays authority indicators on token pages.
- TailScout use: Jupiter's warning set is a ready-made, judge-recognizable risk vocabulary; TailScout memos can mirror these labels (and note where TailScout goes deeper: ex-pool holders, LP lock %). Jupiter token API warnings also appear in third-party SCOUT reports (see 4.2).
- Gaps: G2 (independent authority signal).

### 1.8 BubbleLens — How to Check if a Solana Token Is Bundled
- URL: https://www.bubblelens.io/guides/check-if-solana-token-is-bundled
- Verified: search result, updated ~2026-11-30.
- Proves/teaches: two bundle patterns — same-slot buys and funding-chain clusters; cluster detection from co-buy timing, shared funders, fee payers, transfers; curated list of 476 known bundler wallets; launch-bundle pattern scoring of earliest buyers.
- TailScout use: concrete method for a future bundle/cluster rule using data TailScout can partially get (RugCheck insiderNetworks + topHolders). Defines what "bundled" means operationally.
- Gaps: none directly; new-rule candidate.

### 1.9 TrenchScore — Bundled Wallets, Snipers & Insiders
- URL: https://trenchscore.com/blog/bundles-snipers-and-insider-wallets
- Verified: search result.
- Proves/teaches: definitions (bundle / sniper / insider cluster) + real Bubblemaps cases (MYSTERY ~90 wallets ~90% supply; HAWK 285 wallets ~96%). Detection signals: same-block buys, common funding, fresh wallets, identical sizes, coordinated sells.
- TailScout use: memo language for cluster risk; the five detection signals map to checks feasible from RugCheck insider graph + GT trades.
- Gaps: none directly.

### 1.10 Birdeye — Holder Distribution API + Token Investigation Dashboard
- URLs: https://data.birdeye.so/docs/data-api/holder/get-holder-v1-distribution
  and https://data.birdeye.so/docs/use-cases/risk-and-integrity/token-investigation-dashboard
- Verified: official Birdeye data docs, search-indexed Nov 2026.
- Proves/teaches: `GET /holder/v1/distribution` (wallet vs token_account modes, percent_of_supply precomputed, 30 CU/request); holder-profile endpoint returns bundler/sniper/insider/dev breakdown (bundler data accurate only for tokens created after 2026-03-01); `/defi/token_security` rug check. Requires API key (free tier exists, 1 rps Standard).
- TailScout use: benchmark for what a paid holder API gives vs free RugCheck/GT; the wallet-vs-token-account distinction validates TailScout's ex-pool owner-level method. Not adopted (CoinGecko must be core data), but useful for README "why not Birdeye" honesty.
- Gaps: G1 partially (shows what top_holders-class data looks like; still needs key).

---

## 2. pump.fun bonding curve mechanics

### 2.1 pump.fun public docs — Bonding Curve Mechanism (DeepWiki mirror of official repo)
- URL: https://deepwiki.com/pump-fun/pump-public-docs/3.1-bonding-curve-mechanism
- Verified: fetched 2026-12-04, loads; sourced from pump-fun/pump-public-docs `docs/PUMP_PROGRAM_README.md` + `idl/pump.json`.
- Proves/teaches: BondingCurve account is a PDA with seeds `["bonding-curve", mint]`, program `6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`; fields include `complete` bool, `real_token_reserves`, `virtual_*_reserves`. Completion = `complete == true` AND `real_token_reserves == 0`; flag never reverts. Initial state: 793.1M real tokens for sale of 1B supply, 30 virtual SOL.
- TailScout use: **closes G4 properly** — instead of heuristic (LP≥99.9% + age<48h), read the BondingCurve PDA via RPC `getAccountInfo` and check `complete`. Pre-migration, there is no AMM pool, so "LP locked 100%" from RugCheck is the curve itself, not locked LP — memo should say "on bonding curve, LP rule not applicable" rather than pass.
- Gaps: G4 (primary fix), G2 (RPC read path).

### 2.2 Chainstack — Listening to pump.fun migrations to PumpSwap
- URL: https://docs.chainstack.com/docs/solana-listening-to-pumpfun-migrations-to-raydium
- Verified: search result, updated 2026-09-27.
- Proves/teaches: since 20 Mar 2025 graduations migrate to **PumpSwap** (pump.fun's own AMM, `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`), NOT Raydium; migration burns LP tokens (liquidity locked); `migrate` is permissionless; scripts provided to read curve state and listen for migration events.
- TailScout use: corrects the outdated "graduates to Raydium" assumption in older guides; post-migration LP is burned, so RugCheck lpLockedPct ~100% is *real* after migration but meaningless before — exactly the distinction the memo caveat needs.
- Gaps: G4.

### 2.3 Bybit Wiki — Pump.fun Solana Memecoin Launchpad Guide
- URL: https://www.bybit.com/en/wiki/article/pump-fun-solana-meme-coin-launchpad-guide/
- Verified: search result (Oct 2026).
- Proves/teaches: three-phase lifecycle; graduation at ~$69,000 market cap (historically cited, moves with SOL price); graduation rate ~1–2% of launches.
- TailScout use: plain-language numbers for the demo/README ("only ~1–2% graduate") to justify why curve-stage tokens get caution, not pass. Treat $69k as dated, verify at pump.fun.
- Gaps: G4 (context).

### 2.4 ByPanther — Memecoin Graduation: What Happens After the Bonding Curve?
- URL: https://www.bypanther.pro/knowledge/why-memecoin-prices-change-after-bonding
- Verified: search result.
- Proves/teaches: published curve parameters table (1B supply, 793.1M sold on curve, 206.9M held for DEX pool, 30 virtual SOL); graduation ≈ 85 SOL raised; pump.fun docs publish no fixed USD threshold.
- TailScout use: the 206.9M held-back supply explains why ex-pool top-10 can understate concentration pre-migration (curve holds most supply); supports reporting curve-stage holder figures with the caveat already in memo.py.
- Gaps: G4.

---

## 3. CoinGecko Onchain / GeckoTerminal deeper docs

### 3.1 CoinGecko API — Endpoint Overview (official, updated 2026-12-01)
- URL: https://docs.coingecko.com/reference/endpoint-overview
- Verified: fetched 2026-12-04, loads.
- Proves/teaches: canonical endpoint list incl. `/onchain/pools/megafilter`, `/onchain/networks/{network}/tokens/{address}/info`, `/top_holders`, `/holders_chart`, `/tokens/{address}/top_traders`, pool/token OHLCV, trades, liquidity_events, wallet PnL/transfers.
- TailScout use: authoritative path spellings for the Analyst-key integration (G1) — code against these, not blog copies. Also reveals endpoints TailScout hasn't used that fit the brief: `liquidity_events` (LP add/remove = rug signal), `top_traders`.
- Gaps: G1 (documentation side closed; live test still needs key).

### 3.2 CoinGecko Learn — How to Get Token Holder Data with CoinGecko API
- URL: https://www.coingecko.com/learn/get-token-holders
- Verified: search result.
- Proves/teaches: Token Info endpoint is free-to-use (with key); **Top Token Holders and Historical Holders Chart require Analyst tier or above**; typed response example with `distribution_percentage.top_10`.
- TailScout use: confirms exactly which holder endpoints the hackathon Analyst key unlocks (G1) and the response shape to code against.
- Gaps: G1.

### 3.3 DeepWiki — CoinGecko v2-beta API (Advanced) / Megafilter
- URL: https://deepwiki.com/coingecko/coingecko-api-oas/3.1-v2-beta-api-(advanced)
- Verified: search result (from official OpenAPI spec repo).
- Proves/teaches: megafilter filter categories: networks/dexes, fdv/reserve/volume min-max, pool age hours, tx/buys/sells counts, safety `checks`, buy/sell tax percentages.
- TailScout use: megafilter can pre-filter pools server-side by reserve/age/tax — replaces client-side filtering once Analyst key lands; safety `checks` param may overlap TailScout rules (document overlap honestly in README).
- Gaps: G1.

### 3.4 CoinGecko pricing/attribution analyses (multiple, Dec 2026)
- URLs: https://cryptomarkets.tools/tools/coingecko-api ; https://coinstats.app/blog/coingecko-api-vs-coinstats-api/ ; https://fincodelabs.com/en/blog/coingecko-api
- Verified: search results, pricing read Sep–Dec 2026 (third-party; confirm on coingecko.com/en/api/pricing before shipping).
- Proves/teaches: Analyst = 500,000 credits/month, 500 calls/min; Demo = 10,000/month, 100/min; keyless ≈5 calls/min per IP; every 4xx/5xx counts toward per-minute limit but only 200s deduct credits. Attribution required on ALL plans: API Terms §4.3 asks for "Powered by CoinGecko" credit; pricing page wording "Data provided by CoinGecko" with link.
- TailScout use: budget math for bulk runs (500/min Analyst is plenty for 50-token briefs); exact attribution wording for README/memo footer — use "Data provided by CoinGecko" + link, and keep RugCheck credited separately (never present RugCheck data as CoinGecko).
- Gaps: G1 (limits known; live behavior still untested), G3-adjacent (CG side).

---

## 4. Comparable agents / scanners

### 4.1 Scorplabs — Solana Rug Check API: Automate Token Security Checks
- URL: https://trader.scorplabs.online/blog/solana-rug-check-api-automate-token-security
- Verified: search result, tested 20 Aug 2026.
- Proves/teaches: four-call recipe (RugCheck flags + Jupiter price/sellability + DexScreener liquidity + RPC/DAS authorities); warns RugCheck scored established BONK 96/100 risk while a 2-minute curve token scored 1/100 — score direction/context traps; three scoring conventions across vendors (0–100 high=bad RugCheck, 1–10 Solana Tracker, 0–100 high=good others).
- TailScout use: validates TailScout's multi-source design and its refusal to show a naked score; the BONK/curve inversion is a concrete example for the README "why rules, not scores" section.
- Gaps: G3 (notes RugCheck rate limit not publicly documented), G4 (curve tokens score deceptively well).

### 4.2 Codeflex SCOUT reports (Jupiter + DexScreener based)
- URL: https://www.codeflex.si/scan/JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN/ (example; per-token pages)
- Verified: search results, reports dated Dec 2026.
- Proves/teaches: report format — "passes X of Y checks", Clear/Watch/Flag per check, Jupiter warnings listed verbatim, top-10 %, liquidity-to-mcap flag, "Facts, not advice" framing, explicit "does not decide whether a token is safe".
- TailScout use: closest public analogue to TailScout memos; borrow the check-count summary line and the not-advice framing. Note their mint/freeze often shows "Unknown" where TailScout (GT+RugCheck) has real values — a differentiator.
- Gaps: none directly.

### 4.3 Emblem memecoin-scout agent skill (GitHub)
- URL: https://github.com/emblemcompany/agent-skills/blob/HEAD/skills/emblem-memecoin-scout/SKILL.md
- Verified: search result.
- Proves/teaches: agent-skill packaging of RugCheck (score bands — note: this skill INVERTS RugCheck direction, treating 80–100 as low risk; contradicts official docs in 7.1 — a cautionary example), insider networks, creator history.
- TailScout use: shows how competing agent submissions may package the same data; also a warning to verify score direction from primary docs (see 7.1) rather than copying skills.
- Gaps: G3-adjacent (score semantics).

### 4.4 DexScreener API (free, no key)
- URL: https://blog.ape.store/dexscreener-api/ (guide); API base https://api.dexscreener.com
- Verified: search results; ~300 req/min pairs, 60/min profiles/boosts.
- Proves/teaches: pair-centric snapshots (price, liquidity.usd, volume, txns buys/sells per window, pairCreatedAt); a token still on a bonding curve "doesn't exist to the API at all" (no DEX pair).
- TailScout use: free cross-check for liquidity/volume figures in memos; curve-stage absence on DexScreener is itself a curve-stage signal (supports G4 detection: GT pool exists but no DexScreener pair → likely curve).
- Gaps: G4 (heuristic support), G2 (figure cross-check).

---

## 5. Superteam Earn past hackathon winners / submission craft

### 5.1 Superteam × Solana Hackathon Hub — past winners + common mistakes
- URL: https://superteam.fun/hackathon
- Verified: fetched 2026-12-04, loads.
- Proves/teaches: winning submission videos showcased (TapeDrive, Ore, Reflect — $50k grand prizes, Colosseum-era); common mistakes list: missing key details, private code with no access, no clear team roles, weak presentation video ("judged heavily on clarity and storytelling"), unpolished/broken demo; 5-question idea cheat sheet.
- TailScout use: submission checklist — public repo (or grant access), team roles stated, 3-min video as story not feature list, demo tested end-to-end. The 5 questions map directly onto README intro sections.
- Gaps: none; submission craft.

### 5.2 Cookie Chain Superteam submissions repo (GitHub)
- URL: https://github.com/cookiechain/superteam-hackathon-submissions/blob/HEAD/README.md
- Verified: search result.
- Proves/teaches: how a Superteam bounty records submissions side-by-side: apps.json per entry with website/demo/github/docs/video links + logo/screenshots; "video — the single most useful thing for a reviewer if the app needs setup".
- TailScout use: even for a CLI agent, ship the same asset set: README with run instructions, sample output committed, demo video/GIF, screenshots of brief output.
- Gaps: none.

### 5.3 SolanaHub — Perps hackathon and Long Tail in December
- URL: https://solanahub.de/en/news/perps-hackathon-long-tail-dezember/
- Verified: search result (already cited for deadline in closing research; new value here is submission field list).
- Proves/teaches: required submission items enumerated: public GitHub repo, demo video ≤3 min, project name, role of CoinGecko API, how project uses Solana, team names on X.
- TailScout use: exact form-field checklist for submission day — prepare each item as a repo artifact now.
- Gaps: none.

---

## 6. Solana RPC free alternatives

### 6.1 Helius RPC rate limits & credits (official docs, llms.txt)
- URL: https://www.helius.dev/docs/api-reference/rpc/http/llms.txt
- Verified: search result, last_updated 2026-11-11.
- Proves/teaches: Free plan = 1,000,000 credits/month, 10 req/s; `getAccountInfo` and `getTokenLargestAccounts` cost 1 credit each; `getProgramAccounts` capped 5/s on free.
- TailScout use: free Helius key makes the G2 cross-check (getAccountInfo on mint + BondingCurve PDA) essentially free at TailScout volumes (50 tokens × ~3 calls = 150 credits/run). Requires account signup — user decision, not done here.
- Gaps: G2 (viable path), G4 (curve PDA read).

### 6.2 Scorplabs — Solana RPC Silent Failures: Empty Results, 403s, Quotas
- URL: https://trader.scorplabs.online/blog/solana-rpc-silent-failures-empty-results-403-quota
- Verified: search result, dated Oct 2026 observations.
- Proves/teaches: free endpoints refuse indexed methods per-method: `getTokenLargestAccounts` got 403 IndexNotAllowedOnFreePlan (Shyft), 403 "Indexed requests require a personal token" (publicnode), 429 (mainnet-beta, capped 40 req/10s per method); 1,245 calls failed on all 8 free endpoints in their stack on 22 Oct 2026; HTTP 200 can still be wrong (silent empty results).
- TailScout use: explains our own 429s and why RugCheck/GT remain primary for holders; RPC cross-check should use `getAccountInfo` (non-indexed, reliable) for authorities + curve flag, NOT getTokenLargestAccounts. Design rule: verify with a second source before trusting a 200.
- Gaps: G2 (method choice), G3-adjacent (free-tier fragility).

### 6.3 JadeGate solana-rpc skill — provider table
- URL: https://github.com/jadegate/jadegate/blob/HEAD/skills/solana-rpc/SKILL.md
- Verified: search result.
- Proves/teaches: provider free tiers compared (Helius, QuickNode limited, Shyft limited, Alchemy 300M CU/mo, public mainnet-beta "rate limited, unreliable"); getTokenLargestAccounts returns 20 largest token accounts.
- TailScout use: fallback endpoint list if Helius free is exhausted; Alchemy free tier is another candidate (user already has Alchemy connector for Elysium — Solana support would need checking).
- Gaps: G2.

---

## 7. RugCheck deeper

### 7.1 FluxRPC RugCheck API docs — Introduction + Token Report
- URLs: https://fluxrpc.com/docs/rugcheck and https://fluxrpc.com/docs/rugcheck/getTokenReport
- Verified: fetched 2026-12-04, loads. (FluxRPC hosts RugCheck's API docs.)
- Proves/teaches:
  - Score bands: raw `score` <1,000 = Good (normalised <~21); 1,000–5,000 = Warning (~21–40); >5,000 = Danger (>~40). `score_normalised` is a sigmoid map to 0–100, higher = riskier.
  - `risks[]` entries: name, value, description, score, level (warn/danger).
  - `knownAccounts`: special accounts detected — creator, pools, lockers.
  - `events[]`: mint/freeze authority + supply changes over time (statistical, not scored).
  - Insider networks: Trade Networks (wash trading) and Transfer Networks (fake holders, typically 0.5%+ to 100+ accounts); networks >2,000 accounts tracked but not returned.
  - **Paid API**: fresh (uncached) reports, WebSocket streaming, higher rate limits, bulk reports up to 255 tokens. Plans: Basic $40/mo 10 RPS, Business $100/mo 100 RPS, Pro $500/mo 500 RPS. Free API serves **cached** reports; most endpoints public without auth.
- TailScout use: official score bands replace the conflicting third-party bands (see 4.3); `events[]` gives authority-change history for memos; cached-free-tier fact means memos should timestamp RugCheck data and note possible staleness. Free-tier RPS is still not stated numerically — G3 narrowed but not fully closed: paid starts at 10 RPS, free is below that; keep 1s throttle + cache.
- Gaps: G3 (partially — free RPS still undocumented, but bulk endpoint exists only on paid; free bulk = sequential calls).

### 7.2 OpenClaw rugcheck skill (psychotechv4) — field guide
- URL: https://github.com/dvcrn/openclaw-skills-marketplace/blob/HEAD/plugins/psychotechv4--rugcheck/skills/rugcheck/SKILL.md
- Verified: search result.
- Proves/teaches: summary vs full report fields (`tokenMeta.mutable`, `creator`/`creatorBalance`, `lpLockedPct` in summary), red-flag checklist (mutable metadata, top-10 >50%, single holder >20%, LP 0%).
- TailScout use: confirms `report/summary` endpoint exists (lighter than full report — good for bulk briefs); mutable-metadata is another candidate rule. Note its score bands (0–30/30–60/60–100) conflict with official FluxRPC bands — trust 7.1.
- Gaps: G3 (summary endpoint reduces bulk cost).

### 7.3 Solana Compass — RugCheck project review
- URL: https://solanacompass.com/projects/rugcheck
- Verified: search result.
- Proves/teaches: locked liquidity weighs heavily in score; community votes don't affect score; API pricing snapshot Nov 2026; insider network types.
- TailScout use: explains why curve tokens (LP "100%") score well — locked-liquidity weight + curve counted as locked. Supports the memo caveat and the G4 fix (don't let RugCheck score speak for curve tokens).
- Gaps: G4 (score distortion explained), G3.

---

## Gap closure summary

| Gap | Status after this round | Key references |
|---|---|---|
| G1 Paid CG endpoints untested | Documentation closed (exact paths, plan gating, limits, attribution wording). Live test still requires Analyst key from Tally form. | 3.1, 3.2, 3.3, 3.4 |
| G2 GT authority cross-check | Method defined: RPC `getAccountInfo` on mint (authorities + Token-2022 extensions), Helius free tier viable (1 credit/call), avoid `getTokenLargestAccounts` on free endpoints. GoPlus + Jupiter as triangulation. Not yet executed (needs Helius key or throttled public RPC). | 1.1, 1.2, 1.5, 1.7, 6.1, 6.2 |
| G3 RugCheck bulk rate limits | Narrowed: free = cached reports, RPS undocumented but <10 (paid floor); bulk endpoint (255 tokens) is paid-only; `report/summary` is the cheap bulk path. Keep 1s throttle + cache; 50-token run ≈ 50 sequential calls, acceptable. | 7.1, 7.2, 4.1 |
| G4 pump.fun curve flag | **Closed on paper**: read BondingCurve PDA (`["bonding-curve", mint]`, program 6EF8…) `complete` flag via RPC; pre-migration there is no AMM LP, post-migration (PumpSwap since Mar 2025) LP is burned. DexScreener pair absence is a supporting signal. Implementation pending. | 2.1, 2.2, 2.4, 4.4 |

## Top 5 most valuable finds

1. **pump.fun BondingCurve PDA + `complete` flag (2.1)** — replaces the LP≥99.9% heuristic with ground truth; the single biggest correctness upgrade available.
2. **FluxRPC RugCheck docs (7.1)** — official score bands, cached-free-tier disclosure, paid bulk/rate structure; resolves conflicting third-party score interpretations.
3. **Helius free-tier credits (6.1) + RPC silent-failure field report (6.2)** — together they make the GT-authority cross-check practical and tell us which RPC methods to avoid.
4. **CoinGecko Endpoint Overview + holder-data gating (3.1, 3.2)** — exact Analyst-key surface (megafilter, top_holders, liquidity_events) to code against before the key arrives.
5. **Scorplabs rug-check API guide (4.1)** — the BONK-96 vs curve-token-1 inversion is ready-made evidence for TailScout's rules-not-scores design, and its four-call recipe matches TailScout's architecture.

## Unverified / caution notes
- CoinGecko plan numbers in 3.4 are third-party reads of the pricing page (Sep–Dec 2026); confirm at coingecko.com/en/api/pricing before quoting in submission.
- RugCheck free-tier RPS remains undocumented everywhere found; any "~60 req/min" figures in community skills are unverified.
- Emblem skill score bands (4.3) contradict official RugCheck docs — flagged, do not use.
- pump.fun graduation USD threshold (~$69k) is historically cited and moves with SOL price; the on-chain criterion is `real_token_reserves == 0`, not a dollar figure.
