---
title: "My token scanner failed every token, including the good ones. Calibration fixed it."
published: false
description: "How I built Verdict, a Solana token due diligence agent with 31 fixed rules, and what a backtest against 10 known rugs taught me about the difference between strictness and signal."
tags: solana, web3, opensource, hackathon
---

Most token checkers give you a score and ask you to trust it. I wanted the opposite. Verdict is a Solana token due diligence agent I built for the Superteam Earn Long Tail hackathon, and it works from 31 fixed, published rules. Every rule returns pass, warn, fail, or unknown, with a reason and a source label. The engine is deterministic, so the same data always produces the same verdict, and anyone can audit why a token got the result it got.

The interesting part was not writing the rules. It was discovering that my first way of combining them was useless, and fixing that with a backtest.

## The first version failed everything

My first aggregation was simple and strict. If any rule failed, the verdict was FAIL. PASS required every rule to pass with zero unknowns. The engine then had 29 rules, so PASS meant 29 out of 29.

Then I ran it on 70 tokens, a mix of majors, trending tokens, and new pools. The result was 0 PASS, 0 WARN, and 70 FAIL. A re-run a few hours later gave 0 PASS, 4 WARN, and 66 FAIL. Even BONK and USDC failed. A scanner that fails everything tells you nothing. It just trains you to ignore it.

The problem was not mainly the thresholds. It was the aggregation. With 29 rules, the chance that every one lands on pass is tiny. Some rules are not applicable to a given token, for example launch rules on a token that never launched on pump.fun, and those read unknown by design. Unknown blocked PASS too. So an ordinary token could pass 28 rules, fail one soft check, and get the same verdict as an obvious trap.

## A backtest that separated nothing

To find out whether the rules themselves had signal, I built two sets and ran the live engine on both. One was 10 known rugs and scams, including LIBRA, HAWK, MELANIA, and ENRON, each mint verified live and backed by public reporting. The other was 12 long lived survivors, including BONK, WIF, JUP, RAY, USDC, and USDT.

Under the old logic, all 22 tokens failed, rugs and survivors alike. The average fail count was 3.4 for the rugs and 3.75 for the survivors. Counting fails separated nothing. That was the real lesson. The separation, where it existed, lived in which rules failed, not in how many.

## Strictness is not signal

Reading the per rule results side by side showed three groups.

Some rules carried real signal. A single non-pool wallet holding more than 25 percent of supply was the best discriminator. The rugs that failed it sat at 30 to 60 percent in one wallet, while survivors mostly clustered in the 10 to 25 percent warn band. Holder count, the liquidity floor, a single sided pool, and a creator who bought a large share at launch and sold nearly all of it also pointed the right way.

Some rules were strictness dressed up as signal. LP lock percentage was the clearest case. It failed 6 of the 12 survivors and only 4 of the 10 rugs, because established tokens hold most liquidity in pools that do not count as locked. Worse, I had two LP rules describing the same fact, so one observation produced two fails. Top 10 holder concentration failed all 12 survivors, partly because exchange custody wallets count as ordinary holders and inflate the figure on majors. These checks still say something inside fresh pool screening, where they were designed to work, but as hard gates on every token they were noise.

And one rule was simply broken on majors. Insider network share read 116 to 478 percent on several survivors. A share of supply cannot exceed 100 percent. That number is overlapping cluster accounting from the data source, not a literal share, and letting an impossible percentage fail a token is worse than useless.

## FAIL is now reserved for traps

The fix was to split the rules into two classes. FAIL is now reserved for trap-class signals, the checks that describe a token built to take your money or leave you unable to exit. That list covers an active mint or freeze authority, dangerous Token-2022 extensions, a single sided pool, no sell route despite real reserve, liquidity under the floor, one wallet over 25 percent of supply, almost no holders on an older pool, and a creator who bought at least 10 percent at launch and exited at least 90 percent of it.

Everything else is a soft fail. PASS requires no trap-class fail and a small published budget of soft fails, warnings, and counted unknowns. Unknowns that mean not applicable do not count against the budget. The two LP rules now count once. Insider readings above 100 percent are demoted to warn, with the overlap explained in the reason text.

The wording matters as much as the math. PASS means no trap-class flags found within the budget. It never means safe. All 31 rule results stay visible whatever the verdict, so a PASS with two soft fails shows those fails instead of hiding them behind a green badge. Missing data stays unknown, never invented and never treated as a pass.

## What the backtest says after the fix

Under the refined aggregation, the same backtest gives 10 of 10 known rugs FAIL, with no rug reaching WARN or PASS. The survivors come out at 4 FAIL, 7 WARN, and 1 PASS, and those fails are explainable rather than random. USDC and USDT keep mint and freeze authority by design as regulated stablecoins, which the rules correctly flag. On the original 70 token sample, the new logic gives 16 PASS, 16 WARN, and 38 FAIL, a spectrum you can act on instead of a wall of red.

I want to be honest about what this does and does not prove. The backtest reads current on-chain state, so a collapsed token shows post-collapse signals, drained liquidity and vanished holders, not the signals it showed at launch. It measures whether the engine separates known bad from known good today, not whether it would have caught the rug in its first minutes. The trap-class list was also shaped using this same backtest, so the separation is partly in-sample, and 22 tokens is a small sample. It needs validation on fresh tokens before anyone should trust it.

## How it runs

Data comes from the CoinGecko Onchain API, with the GeckoTerminal public API as the no-key fallback, plus RugCheck for LP lock and holder data, Solana RPC for mint accounts and launch stage, and Jupiter for sell route and exit depth quotes. The exit depth readout shows what selling a few fixed sizes would cost in price impact, because a token you cannot exit is a trap even if every other rule looks clean. There is a compare mode for up to four tokens, a watchlist that records verdict changes, and an MCP server so other agents can call the same engine. Every key figure links back to its source, each result opens with a plain pre-trade warning, and a copyable audit summary carries the verdict and its reasons into a chat. The test suite is at 578 tests.

One practical limit: the live backend does not use a paid CoinGecko key, so a first check on a cold start can be slow, up to about 90 seconds in the worst case. Cached repeats are instant.

Verdict does not trade and does not move funds. It filters common, cheap to check traps and shows its work. The live app is at https://verdict-watch.pages.dev, the code is at https://github.com/Fertamax/verdict, and a short demo is at https://youtu.be/Lpp8Ya2UWkk.

The lesson is simple. A strict system is not the same as a discriminating one. If your checker fails the good cases as often as the bad ones, you do not have a safety tool. You have a red light that is always on, and nobody stops for those.
