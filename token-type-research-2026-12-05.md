# Token-type classification research (2026-12-05)

Question: can free data tell a fundamental project token from a meme
and from a community token, well enough to show a "token type"
panel in Verdict? Research only. Nothing implemented.

## Signal inventory (sources Verdict already fetches, plus free APIs)

| Signal | Source | Cost | Notes |
| --- | --- | --- | --- |
| Jupiter tags | lite-api.jup.ag tokens v2 search (already fetched) | keyless | Tags seen live: `meme`, `defi`, `stable`, `community`, `verified`, `strict`, `launchpad`, `unknown`, `token-2022`. Jupiter assigns them; fresh tokens are all `unknown`. |
| Jupiter organicScore | same payload (already parsed, currently unused by rules) | keyless | 0 for fresh tokens, 70 to 100 for established ones. Black box; round 4 already rejected it as a rule input. Usable only as a labeled context figure. |
| Jupiter launchpad | same payload (already used) | keyless | pump.fun / letsbonk / raydium-launchlab / met-dbc / stonkfun. Launchpad birth is a strong meme prior, not proof. |
| CoinGecko categories | api.coingecko.com /coins/{platform}/contract/{mint} | keyless, rate-limited; Analyst key also works | Categories seen live: "Decentralized Exchange (DEX)", "DeFi", "Meme", "Dog-Themed", "Solana Meme". Only for listed coins. |
| CoinGecko links | same payload | keyless | homepage, whitepaper, forum, chat, twitter. Listed coins only. |
| GT token info | api.geckoterminal.com tokens/{mint}/info (already fetched) | keyless | description, websites, twitter/telegram/discord handles, gt_score. Description is free text written by the creator or copied from listings. |
| DexScreener pair info | api.dexscreener.com (already fetched) | keyless | websites + socials + header image. Enhanced info is paid by the token team, so presence signals spend, not substance. |
| RugCheck | already fetched | keyless | tokenProgram, risks, creatorTokens. No type signal. |
| On-chain facts Verdict computes | existing engine | free | pool age, holder count, liquidity, top-10 concentration, creator history, bundle state. Behavior, not intent. |

## Live test on a labeled sample (2026-12-05, all mints verified)

### Fundamental: RAY, JUP, PYTH, ORCA

- Jupiter tags: all four carry `defi` + `verified` + `strict` +
  `community`. None carries `meme`.
- CoinGecko categories (RAY): DEX, DeFi, AMM, Yield Farming,
  Launchpad. No meme category.
- GT description: product text ("Raydium is an automated market
  maker...", "Pyth Network is a decentralised oracle network...").
- Websites + full socials on GT and DexScreener. gt_score 72 to 95.
- Organic score 74 to 97. Holders 92k to 835k. Launchpad: none.

### Meme: BONK, WIF, Fartcoin, POPCAT

- Jupiter tags: all four carry `meme` + `verified` + `strict` +
  `community`. Fartcoin also `launchpad` (pump.fun).
- CoinGecko categories (BONK): Meme, Dog-Themed, Solana Meme.
- GT description: meme text ("Bonk is a dog-themed memecoin...",
  "Fartcoin is a meme-driven cryptocurrency...").
- Websites and socials present for all four (meme teams run real
  websites; BONK, WIF, POPCAT all have them). gt_score 56 to 90.
- Organic score 78 to 88. Holders 142k to 1.02M.

### Community / CTO: Pois (trending, pump.fun, poiscto.com)

- Jupiter tags: `unknown` + `launchpad`. No `meme`, no `defi`.
- GT: website poiscto.com, twitter handle present, description
  empty. Organic 76, holders 6,133.
- Nothing in free data says "community takeover". The CTO claim
  lives in the website name and social posts only.

### Fresh pump.fun memes (6 from GT new pools)

- Jupiter tags: `unknown` (+ `token-2022`). Organic 0. Holders 1
  to 31. GT description mostly empty, gt_score None.
- DexScreener: no pair info at all (0 to 1 pairs, no websites).
- One impostor found in the sample: a token named QRL carrying
  the real Quantum Resistant Ledger website (theqrl.org) and a
  copied product description. Website and description signals
  were fully faked by copy-paste.

### Stablecoin control: USDC

- Jupiter tags: `stable` + `verified` + `strict`. Organic 100.
  GT description: "fully collateralized US dollar stablecoin".
  DexScreener: no websites, no socials.

## Does a simple transparent scoring separate the classes?

Yes for established tokens, no for fresh ones. Honest summary:

1. **Established tokens separate cleanly on vendor tags alone.**
   Jupiter `meme` vs `defi` and CoinGecko "Meme" vs "DeFi"
   categories agreed on all 8 labeled established tokens. This is
   the strongest signal, and it is also the most borrowed: we
   would be republishing Jupiter and CoinGecko judgments.
2. **Websites and socials do not separate.** Every established
   meme in the sample has a website and socials. Presence of a
   website says "someone spent an hour", nothing more.
3. **Description text separates established tokens** (product
   text vs meme text) but is creator-written and copyable, as
   the QRL impostor proved in the same sample.
4. **Fresh tokens do not separate at all.** Everything reads
   `unknown`, organic 0, no description, no DexScreener info.
   The only honest label for a minutes-old token is "too new to
   classify", with launchpad birth as context.
5. **Community tokens have no free-data fingerprint.** Pois
   (CTO) looks identical to any other pump.fun token in every
   fetched field. Holder growth and social activity would be
   the signal, and neither is in free data we fetch today.
6. **On-chain behavior adds weak priors only.** Launchpad birth
   plus fast holder growth plus no website leans meme; no
   launchpad plus years of age plus deep liquidity leans
   project. Priors, never proof.

## Design proposal (not implemented)

### Labels

- "Project signals found" (never "legitimate project")
- "Looks like a meme token"
- "Community token signals" (only when a CTO or community claim
  is present in a listed source; expect this to fire rarely)
- "Stablecoin" (from Jupiter `stable` tag or CoinGecko category)
- "Too new to classify" (default for launchpad tokens under a
  proposed age and holder threshold)
- "Unclear" (everything else)

### Signals and proposed weights (PROPOSAL, transparent points)

- Jupiter tag `meme`: +3 meme. Tag `defi`: +3 project. Tag
  `stable`: stablecoin. Tag `community`: +1 community (weak;
  it appears on almost every established token).
- CoinGecko category containing "Meme": +3 meme. Category in a
  published project list (DEX, DeFi, Oracle, Infrastructure,
  Gaming, AI): +3 project.
- Description keyword match (published word lists: "memecoin",
  "meme" vs "protocol", "exchange", "oracle", "platform"): +1.
- Launchpad birth: +1 meme prior. Pool age over 180 days: +1
  project prior.
- Website present: +0. Recorded and shown, never scored (the
  QRL impostor is the reason).
- A label needs a margin of 2+ points over the runner-up,
  otherwise "Unclear". Every point shown with its source.

### Wording rules

- Always "looks like" / "signals found", never "is a real
  project" and never "is legitimate".
- The panel lists the exact signals that fired, each with its
  source (Jupiter tag, CoinGecko category, GT description,
  on-chain fact).
- A standing line: "Token type describes what a token looks
  like, not whether it is safe. A meme can be honest and a
  project token can still trap you. The 29 rules above decide
  the verdict."
- Type never feeds the verdict. It is context next to the
  verdict, like the holders panel.

### Failure modes (state them in the UI)

- Fake websites and copied descriptions (QRL impostor, seen
  live). Mitigation: website scores zero; description is one
  weak point and loses to vendor tags.
- Paid categories and paid DexScreener info: presence can be
  bought. Mitigation: DexScreener info not scored at all.
- Vendor tag errors: Jupiter and CoinGecko tags are human and
  algorithmic judgments; a project token can be tagged meme.
  Mitigation: show both sources; disagreement means "Unclear".
- Fresh tokens: everything unknown. Mitigation: "Too new to
  classify" is the default, not a guess.
- Community tokens: no reliable free signal. Mitigation: the
  label fires only on an explicit sourced claim; absence of the
  label means nothing.
- Ticker impostors: a fresh token copying a famous name gets
  the famous token's description but not its tags, age, or
  holders. Mitigation: ticker_collision rule already exists;
  type panel must read the mint's own data only.

### Display

- Web Check panel: a "Token type" card under the verdict,
  above Top holders. Label, one line of reasoning, signal list.
- Memo: a short "## Token type" section with the same signals.
- Brief: one word next to the symbol (project / meme / new).
- History: store the label with the check.

### Effort estimate

- Data: Jupiter tags and GT fields already fetched; CoinGecko
  categories need one new keyless call (rate-limited; cache per
  mint; keyless failure means the signal is absent, honestly).
- Code: one classifier module, memo/web rendering, tests.
  Roughly half a day of build plus validation on the labeled
  sample and the 50-token multi-launchpad scan.
- Risk to existing system: none if type stays out of the
  verdict math, as proposed.

## Recommendation

Worth building, with the wording discipline above. The honest
value is narrow but real: for established tokens it answers
"what is this thing" in one line with sources; for fresh
trenches tokens it mostly says "too new to classify", which is
itself useful information next to a FAIL or WARN. Do not let it
touch the verdict.
