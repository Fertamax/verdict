"""Solana token vetting rules, pass / warn / fail with reasons.

Thresholds researched 2026-12-04. Sources:
- solcheck flag table (dev.to, "Build a 60-second Solana memecoin risk
  checker in Python with free APIs"): mint/freeze revoked; top-10 ex
  pools <=15% green / 15-30% yellow / >30% red; dev <=3% / 3-10% /
  >10%; LP locked >=90% / 50-90% / <50%; extra yellows: on pump.fun
  curve, liquidity < $10k after migration, buy/sell ratio > 8,
  age < 1h, serial launcher (>3 other tokens).
- j.tools "How to Spot a Solana Rug Pull (8 Checks)": mint authority
  None, freeze authority None, LP burned/locked, top-10 < 30% healthy
  (30-50% watch, 50%+ high risk), deployer history, real volume,
  metadata immutable, stage known. Three reds = walk away.
- Coinvote rug-pull checker: top-10 >= 30% (pools/burns excluded) is a
  red flag; LP < 90% locked/burned caution, < 50% high risk.

Elysium (BLIP) equivalents: liquidity/volume >= $1,000 floor, strict
all-criteria pass, EOA-not-contract checks. Solana replaces the EOA/
contract checks with mint/freeze authority (SPL mint account), and adds
LP burn/lock % (Raydium/pump.fun) which has no Elysium equivalent.

Field availability (spike-verified 2026-12-04):
- GeckoTerminal public token/info: mint_authority ("yes"/"no"? see
  note), freeze_authority, holders.distribution_percentage.top_10,
  developer_holding_percentage, gt_score, is_honeypot.
  NOTE: GT top_10 distribution may include pool/exchange accounts;
  it is treated as an upper bound (reason string says so) unless the
  RugCheck ex-pool figure below is available.
- LP locked % is NOT in GT public info. RugCheck (public API, keyless,
  verified 2026-12-04) provides per-market lp.lpLockedPct; the
  liquidity-weighted token figure comes from
  tailscout.rugcheck_client. The lp_locked rule uses it when present
  and returns "unknown" only when RugCheck is unavailable or the
  field is absent. Unknown is never silently treated as pass.
- Ex-pool top-10: RugCheck topHolders (owners) minus knownAccounts
  of type AMM/LOCKER/BURN and market accounts. When available the
  top10 rule verdict uses the ex-pool figure and reports both
  numbers; otherwise it falls back to the GT upper bound.

Gap-closing rules added 2026-12-04 (risk-references-2026-12-04.md):
- token2022_extensions (R5/R1): mint account via Solana RPC
  (tailscout.mint_client). FAIL on permanent delegate, transfer
  hook, pausable, non-transferable, default-frozen; transfer fee
  >0 bps WARN, >1000 bps (10%) FAIL, the 10% line is a PROPOSAL
  (sources say "near-total"/"very high" without a number).
- lp_lock_quality (R2): burned vs time-locked vs expiry from
  RugCheck lockers + per-market LP supply burn. PASS only if burned
  or earliest unlock > 90 days (90-day line is a PROPOSAL, sources
  say "meaningful duration"/"3+ months minimum"); FAIL if a material
  share (>25% of locked USD, PROPOSAL materiality) unlocks within
  7 days or already expired, or locked < 50%.
- insider_network (R3): RugCheck insiderNetworks currentHolding as
  % of supply. <=10% pass / 10-30% warn / >30% fail, PROPOSAL
  thresholds aligned with the top-10 bands (sources define network
  types, no holder-share cutoffs).
- mutable_metadata (R7): RugCheck tokenMeta.mutable, WARN when the
  update authority is live (supported as warn-level; BONK is the
  counterexample against FAIL).

Gap-closing round 2 (risk-references-round2-2026-12-04.md):
- wash_proxy: 24h volume / liquidity from GT pool data. WARN >50x
  (Birdeye flag line; MemeSonar penalty line), FAIL >200x (MemeSonar
  hard-warn line). Sourced thresholds. Wash flow is balanced, the
  opposite signature of buy_sell_ratio, this catches turnover
  inflation, not per-wallet churn.
- wash_churn (sampled, spike 2026-12-05): per-wallet buy-sell
  churn from the last-300 pool trades (GeckoTerminal public trades
  endpoint, keyless, 1 call; tailscout.trades_client). Gating
  metric is rapid round-trip share (same fee-payer wallet buys and
  sells within 5 minutes, volume-matched). Bands PASS <=35% /
  WARN 35-65% / FAIL >65% are PROPOSAL extreme-only lines: the
  2026-12-05 live spike measured BONK 23.9%, WIF 2.6%, BB84 1.9%
  rapid share at a 5-minute window (plain matched share was
  43-68% on the same pools, driven by arbitrage/scalping bots, so
  it is reported but never gated on). Minimum sample 30 trades /
  5 wallets / $50 sampled volume, else UNKNOWN. Labeled
  "sampled" everywhere; wallet = tx fee payer (GT
  tx_from_address).
- single_sided_pool: evaluated pool's per-side reserves from
  RugCheck markets[].lp baseUSD/quoteUSD (GT pool attrs carry no
  per-side reserves). FAIL when one side is 0 (LIBRA pattern, two
  independent write-ups) or <0.1% of combined USD (PROPOSAL
  near-zero line). UNKNOWN when the evaluated pool is not in
  RugCheck markets.
- lp_lock_permissions: RugCheck does NOT expose cancel/
  recipient-change permissions (locker entries carry only type +
  unlockDate + usdcLocked; verified live 2026-12-04), but the lock
  accounts themselves do. tailscout.locker_client reads them via
  Solana RPC (Jupiter Lock VestingEscrow cancel_mode /
  update_recipient_mode; Streamflow cancelable/transferable flags;
  layouts verified live 2026-12-05 against RugCheck unlockDate).
  Raydium AMM v4 locker entries are per-market LP-mint aggregates
  with no lock account, and Raydium Burn & Earn has no unlock
  instruction at all. Burned LP PASSes (no lock permissions
  apply). A lock its creator can cancel WARNs (PROPOSAL: a
  revocable lock is a weak lock; sources call creator-cancelable
  locks a much weaker guarantee but give no hard line). Cliff
  concentration (share of locker USD unlocking on a single date;
  >50% WARN, PROPOSAL line) still applies. Without locker-account
  data the rule reports UNKNOWN for permissions and surfaces
  locker types + cliff concentration instead.
- pool_provenance: pump.fun graduation (BondingCurve complete) or
  burned LP PASSes; a non-graduated pool with LP locked <90% WARNs
  (Dexsnipe: 68% of hand-opened pools fully withdrawn; Andy's trace:
  manual PumpSwap pools are the rug vehicle). Non-pump.fun tokens
  with LP >=90% but no burn evidence stay UNKNOWN, origin cannot
  be verified from curve stage alone.
- token2022_latent_authority: Token-2022 extensions in a benign
  current state but with a live set-authority (transfer hook with
  null programId, transfer fee 0 bps with fee authority) WARN,
  the dangerous state can be switched on later (Solana Compass
  pre-installed-at-0% pattern; BERN fee mutability). Active
  dangerous states are assessed by token2022_extensions, not here.
  DefaultAccountState needs no latent check: its update authority
  is the mint freeze authority, already covered by freeze_authority.
Still uncovered (honest gaps): lock permissions for locker
programs other than Jupiter Lock / Streamflow / Raydium (no
parser; reported unverifiable), bundle/dev-sold for launches
whose signature history exceeds the RPC reconstruction cap or
with no identified launchpad (pumpdata covers pump.fun; other
launchpads use RPC launch-window reconstruction, first-10s
window, not exact slot, accepted as a labeled proxy;
launchpad-coverage-2026-12-05.md), launch-buyer funding
clusters for pump.fun launches (pumpdata publishes no bundle
wallet list, verified live 2026-12-06; the same-funder rule
below reads top holders instead), and wallet ages/funders
beyond the bounded signature scan (reported unresolved, never
guessed).
Per-wallet wash churn was in this list until the 2026-12-05 spike
found the keyless GeckoTerminal trades endpoint (see wash_churn
above); it is a sampled signal, not a full-history wash audit.

Round-4 rules (risk-references-round4-2026-12-05.md; coverage map
against RugCheck risks, GoPlus Solana fields, Jupiter verification
criteria, DexScreener signals, Token-2022 extension catalog):
- token2022_extended_controls: confidential transfers (balances/
  amounts can be hidden; holder analytics blind to confidential
  balances), scaled-UI-amount with live multiplier authority
  (displayed balance can be rescaled), interest-bearing with live
  rate authority, mint close authority set. All WARN (issuer-
  control/display risks; regulated issuers use them for compliance,
  e.g. PYUSD/TSLAx verified live 2026-12-05); the hard honeypot
  extensions stay in token2022_extensions.
- single_holder: largest single non-pool holder (RugCheck
  topHolders ex-pool max; RugCheck "Single holder ownership"
  risk). PASS <=10% / WARN 10-25% / FAIL >25% (PROPOSAL bands;
  RugCheck cut-offs unpublished, danger observed at 93.6%).
- holder_count: total holders (GT holders.count, Jupiter
  holderCount, RugCheck totalHolders). FAIL <25 / WARN <200 /
  PASS >=200 (PROPOSAL; Jupiter's old verified criteria wanted
  500+ holders, Rug Radar scores 100+ mid-range). RugCheck 0 =
  unindexed, treated as unpublished.
- liquidity_ratio: total on-chain liquidity (Jupiter aggregate,
  evaluated-pool reserve as fallback) / (market cap or FDV).
  PASS >=5% / WARN 1-5% / FAIL <1% (PROPOSAL; DexScreener guides
  call 10-15% of mcap healthy for early memecoins, but multi-pool
  majors sit lower - BONK measured 3.5% total on 2026-12-05 - so
  the bands are set to catch paper-thin exits, not majors).
- lp_providers: RugCheck totalLPProviders ("Low amount of LP
  Providers" risk). FAIL ==1 / WARN 2-4 / PASS >=5 (PROPOSAL;
  one provider = one wallet can pull the pool). 0 or no markets
  = UNKNOWN (RugCheck reports 0 for unindexed/CLMM tokens, e.g.
  TSLAx 2026-12-05, so 0 cannot be read as "none").
- social_presence: any website/social link on GT token info
  (websites, twitter/telegram/discord handles) or DexScreener pair
  info. PASS when present, WARN when absent (PROPOSAL warn-only;
  Jupiter requires socials for verification, but many honest new
  tokens have none yet; presence is team-submitted, never an
  endorsement).
- sell_route: Jupiter swap quote for token -> SOL (keyless,
  verified live 2026-12-05). PASS when a route returns an output
  amount; WARN when NO_ROUTES_FOUND despite pool reserve >= $1k
  and not on the bonding curve (a token nobody can route a sell
  for is a honeypot-adjacent trap). A quote proves a route
  exists, not that a real transfer would succeed (transfer hooks
  are covered by token2022_extensions).
- ticker_collision: Jupiter token search by symbol; WARN when a
  DIFFERENT mint with the same symbol is Jupiter-verified
  (impersonation risk; ticker uniqueness is a Jupiter
  verification criterion). PASS when no verified namesake exists
  or this mint is the verified one.
Considered and rejected in round 4: Jupiter organicScore as a rule
input (black-box score, calculation undisclosed; same reason the
RugCheck score is not a rule), price-drop rules (volatility is
not a safety property), fresh-wallet holder share (no free
reliable source; per-holder wallet-age needs unbounded RPC
signature scans), GoPlus as a data source (keyless probe worked
2026-12-05 but fields duplicate RPC/RugCheck reads; kept as
reference only).

UNKNOWN-reduction round (2026-12-05, unknown-analysis-2026-12-05.md):
labeled fallbacks added where a second free source publishes the
field: Jupiter tokens audit (authority booleans, devBalancePercentage,
topHoldersPercentage, devMints for non-pump.fun creator history,
launchpad graduation for provenance), RugCheck creatorBalance /
token supply (dev_holding), DexScreener pair reserves
(single_sided_pool when RugCheck markets miss the pool). UNKNOWN
reasons now distinguish "not applicable to this token type" from
"checked, the source does not publish this".

Creator history (round 3, risk-references-round2 §2):
- creator_history: prior pump.fun launches of the PAYING wallet
  (tailscout.creator_client; pumpdata.fun /free/launch point-in-time
  record, RugCheck creatorTokens when populated, Solana RPC
  creation-tx payer + pumpdata deployer record as fallback).
  PASS 0-5 prior, WARN 6-19, FAIL 20+ (supported: MemeSonar
  2x-rate cliff 16.8% -> 1.4% at 20+; MantuaMetrics serial >=10
  with 83% rug behavior) or a prior rug flag (supported:
  MemeAssist blacklist practice). Live source found 2026-12-05:
  RugCheck report risks "Creator history of rugged tokens"
  (danger; RugCheck's classification of the creator-FIELD
  wallet's earlier tokens, cut-offs unpublished, rotation-blind;
  observed on 5 tokens by one serial creator whose 44 priors all
  sat at $1.0-2.0k mcap). Wording attributes the flag to
  RugCheck; absence is never read as clean. pumpdata outcomes
  (graduated/dead_next_day/24h multiples) and GT reserve-near-
  zero were probed and rejected as rug definitions: dead and
  rugged tokens end at the same ~$1-2k dust reserve, and a
  graduated-then-collapsed token may have been dumped by the
  market, not extracted by the dev. UNKNOWN when the payer/
  count is unresolvable (non-pump.fun tokens have no deployer
  record).

Launch bundle + dev exit (round 3, risk-references-round3):
- dev_already_sold: payer's current mint balance (Solana RPC
  getTokenAccountsByOwner) vs the payer's launch buy share
  (pumpdata bundle_at_creation, only when the payer is the top
  buyer or listed in bundle wallets). FAIL when >=90% of the
  launch buy is gone (sold or moved; PROPOSAL cut anchored on
  Digital Clarity "79% fully sold within 10s" + MemeSonar dev-sold
  6.6% vs 16.1% 2x-rate), WARN >=50% gone (PROPOSAL majority
  line). UNKNOWN when the launch buy or current balance is
  unresolvable. Transfers to another wallet read as sold; the
  reason says "sold or moved".
- bundle_still_held: launch-window (first 10s) buyers' current
  supply share (pumpdata launching_wallets_hold_now). FAIL >=25%
  (iLoveTool4 high-risk line, >=25% across 5+ wallets), WARN
  >=10% (PROPOSAL, inside iLoveTool4's 5-15% band, below
  SolBundler's >15% coordinated-launch line), PASS <10%.
  UNKNOWN for non-pump.fun tokens and while pumpdata reports the
  launch still settling.

Option A2 verdict aggregation (2026-12-05; backtest-2026-12-05.md,
verdict-calibration-2026-12-05.md, calibration-references-2026-12-05.md;
PROPOSAL until re-validated on fresh tokens): the old aggregation
(any FAIL = FAIL; PASS = 29/29 with zero unknowns) failed 70 of 70
sampled tokens and did not separate 10 known rugs from 12 survivors.
Now FAIL requires a trap-class (critical) rule to fail: mint/freeze
authority, dangerous Token-2022 extensions, single-sided pool, no
sell route, liquidity below floor, single_holder >25%, holder_count
<25 (age-gated), dev_already_sold (size-gated). PASS allows a budget
of <=2 soft fails, <=4 warns, <=3 counted unknowns; unknowns whose
reason says "not applicable" never count (RateKite-style). The LP
pair (lp_locked + lp_lock_quality) counts once. Demotions:
insider_network >100% is overlap accounting and warns; the
creator_history Jupiter devMints fallback caps at WARN; bundle
FAIL needs >=25% held AND concentrated (<=5 buyers or dev exited),
dispersed bundles warn (floor-keeping holder bases exist). PASS
copy reads "no trap-class flags found", never "safe". Patterns
adopted from calibration references: critical-vs-soft split
(RugCheck/GoPlus precedent), age conditioning (Jupiter holistic
model), cohort-split holder concentration (Nansen Token God Mode,
in holders_client), unknown-adds-nothing beyond budget (RateKite).
Fresh-wallet holder share (Bubblemaps) is NOT implemented: no
wallet-age field exists in the data already fetched, and it is
not fabricated.

Round-5 rules (2026-12-06, hidden-wallet signals; bounded RPC
reads in tailscout.wallet_cluster_client over the top
non-infrastructure holders):
- fresh_wallet_share (rule 30): supply share held by sampled
  top holders whose wallet's first on-chain transaction is
  within 7 days (24h reported too). Bounded signature paging
  (300 public / 1,000 Helius per wallet): genesis gives the
  true first time; an oldest-seen signature older than 7 days
  proves not-fresh; anything else is unresolved and counted.
  FAIL >50% fresh-7d share on a pool older than 7 days, WARN
  >30% (PROPOSAL bands; on a pool 7 days old or younger the
  fail line caps at WARN because new tokens attract new
  wallets by design). Soft rule, not trap-class: fresh wallets
  are a concentration smell, not a trap by themselves.
- same_funder_cluster (rule 31): sampled top holders grouped
  by first funder (largest lamport source in the wallet's
  earliest transactions, read only when genesis is inside the
  bound). FAIL when one non-exchange funder seeded >=3 sampled
  holders holding >40% of supply, WARN >20% or >=3 wallets
  over 10% (PROPOSAL). Curated exchange funders
  (tailscout.exchange_wallets) are excluded from the cluster
  figure and reported separately: exchange withdrawals fund
  many unrelated wallets. Soft rule, not trap-class.
Both rules report UNKNOWN with the resolution counts when
fewer than 5 sampled holders resolve, so a thin sample never
reads as a clean bill.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

PASS, WARN, FAIL, UNKNOWN = "pass", "warn", "fail", "unknown"

# Plain-English "what this means" note per rule, written for a
# non-technical reader: what the check looks at, why it matters, and
# what a pass/warn/fail implies. Surfaced in memos, briefs (warn/fail
# only) and the web Check panel. No jargon without an explanation.
RULE_NOTES = {
    "mint_authority": (
        "The mint authority is the permission to create new tokens out "
        "of thin air. If it is still active, the creator can print "
        "unlimited tokens and dilute everyone, so revoked is the only "
        "safe state."),
    "freeze_authority": (
        "The freeze authority lets the creator lock tokens in other "
        "people's wallets so they cannot be sold. If it is still "
        "active, your tokens can be frozen at any time."),
    "top10_holders": (
        "This measures how much of the supply the 10 biggest wallets "
        "control, not counting trading pools. If a few wallets hold a "
        "large share, they can crash the price by selling together."),
    "dev_holding": (
        "This is the share of supply the token creator's wallet still "
        "holds. A large dev holding means one person can dump on "
        "buyers whenever they choose."),
    "liquidity": (
        "Liquidity is the money sitting in the trading pool that lets "
        "people buy and sell. Very low liquidity means even a small "
        "sell can crash the price, and the pool can be drained in one "
        "move."),
    "pool_age": (
        "This is how long the trading pool has existed. Brand new "
        "pools have no track record, and most rugs happen in the "
        "first hour."),
    "buy_sell_ratio": (
        "This compares the number of buys to sells in the last 24 "
        "hours. Far more buys than sells can mean bots are faking "
        "demand to lure in real buyers."),
    "lp_locked": (
        "LP tokens are the receipts for the money in the pool. If "
        "they are locked or burned, the creator cannot pull the pool "
        "money out; if they are not, the creator can drain the pool "
        "at any time. Older, established tokens often keep "
        "liquidity unlocked in newer pool types, so on an old "
        "token a low lock figure is one signal among many, not a "
        "verdict by itself."),
    "token2022_extensions": (
        "Some tokens give the issuer a master key that can freeze or "
        "move tokens in any wallet. Regulated stablecoins use this "
        "for compliance, but on an unknown token it is a classic rug "
        "pattern."),
    "lp_lock_quality": (
        "Locking LP tokens is only as good as the lock itself. "
        "Burned LP can never be pulled, while a short lock that "
        "expires soon just delays the day the creator can drain the "
        "pool."),
    "insider_network": (
        "This looks for groups of wallets that appear to be "
        "controlled by the same person, for example wallets funded "
        "from one source. A large insider share means the token "
        "looks widely held but is really in few hands. Readings "
        "above 100 percent are an accounting overlap in the "
        "source, not a real share, so they warn instead of "
        "failing."),
    "mutable_metadata": (
        "Metadata is the token's name, symbol, and picture. If it "
        "can still be changed, the creator can rename or rebrand the "
        "token after you buy it, which scammers use to impersonate "
        "other projects."),
    "wash_proxy": (
        "This compares trading volume to the money in the pool. "
        "Volume many times larger than the pool usually means the "
        "same money is being traded back and forth to fake activity."),
    "wash_churn": (
        "This looks at the most recent trades in the pool and "
        "measures how much of the volume comes from wallets that "
        "buy and then quickly sell again, within minutes. Some of "
        "that is normal bot and arbitrage activity, so only extreme "
        "levels count against a token. It is a sample of recent "
        "trades, not the full history."),
    "single_sided_pool": (
        "A healthy pool holds both the token and the money to trade "
        "against it. If one side is empty, the pool is a shell that "
        "can be used to fake a price or trap buyers."),
    "lp_lock_permissions": (
        "Some lock services let the creator cancel the lock or "
        "change who receives the tokens at unlock. When that is "
        "possible, a lock is only a promise, so this reads the lock "
        "accounts on-chain where it can and stays unknown where "
        "the data does not show it."),
    "pool_provenance": (
        "This checks where the trading pool came from. Pools created "
        "by a launchpad graduation follow fixed rules, while "
        "hand-made pools are the usual vehicle for pulling the money "
        "out. Solana has many launchpads, not only pump.fun, so the "
        "launchpad is identified from the Jupiter token record when "
        "it names one."),
    "token2022_latent_authority": (
        "Some tokens ship with a dangerous feature switched off but "
        "with the switch still in the creator's hand. The feature "
        "looks harmless today and can be turned on later without "
        "warning."),
    "creator_history": (
        "This counts how many tokens the wallet that paid for this "
        "launch has created before. Serial launchers who churn out "
        "token after token rarely stick around for any of them. It "
        "also fails outright when RugCheck flags the creator wallet "
        "for a history of rugged tokens. For tokens launched on "
        "other launchpads, the paying wallet is resolved from the "
        "creation transaction and its pump.fun launch history is "
        "counted and labeled as such. When no launch record exists "
        "at all, a weaker mint-count signal is used and it can only "
        "warn, because protocol deployers also mint many tokens."),
    "dev_already_sold": (
        "This compares what the creator bought at launch with what "
        "they hold now. If almost all of a large launch buy is "
        "gone, the creator has already taken their profit and left "
        "buyers holding the risk. Selling a small launch buy is "
        "ordinary profit-taking, so small exits only warn. A fully "
        "exited dev cannot dump any more, so when the token has "
        "since distributed widely and kept trading (many holders, "
        "real liquidity, not re-concentrated), this warns instead "
        "of failing and the overall verdict is capped at warn; "
        "the same exit on a dead or thin token stays a fail, "
        "because launch-and-leave is also how rugs end. For "
        "launchpads other than pump.fun, the launch window is "
        "rebuilt from the creation transaction on-chain, and the "
        "creator figure is what they received in that window, "
        "whether by buying or by keeping an allocation."),
    "bundle_still_held": (
        "At launch, a group of wallets often buys in the first "
        "seconds, sometimes coordinated by the creator. If a few "
        "wallets still hold a large share, they can sell together "
        "and crash the price. If many wallets still hold, that "
        "spread-out base can also keep a floor under the price, "
        "so dispersed bundles warn instead of failing. For "
        "launchpads other than pump.fun, the first-seconds buyers "
        "are rebuilt from the creation transaction and the "
        "transactions right after it."),
    "token2022_extended_controls": (
        "Some tokens can hide balances, rescale the balance your "
        "wallet displays, or let the issuer close the token "
        "account. Regulated issuers use these for compliance, but "
        "on an unknown token they mean what you see may not be "
        "what you hold."),
    "single_holder": (
        "This is the share held by the single biggest wallet that "
        "is not a trading pool. One wallet with a large share can "
        "crash the price with a single sell, whatever the top-10 "
        "total looks like."),
    "holder_count": (
        "This counts how many wallets hold the token. A token held "
        "by only a handful of wallets has no real community behind "
        "it, and a few people control the whole market. A brand "
        "new token has not had time to gather holders, so very "
        "young pools warn instead of failing."),
    "liquidity_ratio": (
        "This compares the money in the trading pool with the "
        "token's total market value. If the pool holds only a tiny "
        "fraction of the value, the printed price is paper: a "
        "small sell can wipe it out."),
    "lp_providers": (
        "This counts how many wallets provide the money in the "
        "trading pool. If only one or two wallets provide it, "
        "those wallets can pull the pool and end trading whenever "
        "they choose."),
    "social_presence": (
        "This checks whether the token lists any website or social "
        "account. Links are submitted by the team and prove "
        "nothing by themselves, but a token with no public "
        "presence at all gives buyers no one to hold accountable."),
    "sell_route": (
        "This asks a major swap router for a real sell quote. If "
        "no route exists even though the pool holds money, "
        "buyers may be able to get in but not out, so that fails. "
        "A quote proves a route exists; it is not a test transfer."),
    "ticker_collision": (
        "Anyone can create a token with the same name and ticker "
        "as a famous one. If a different, verified token already "
        "uses this ticker, this one may be an impersonator riding "
        "on the original's name."),
    "fresh_wallet_share": (
        "This samples the biggest holders and checks how old "
        "their wallets are, from each wallet's first transaction "
        "on-chain. A token held mostly by brand-new wallets can "
        "look widely owned while really being one operator with "
        "many fresh addresses. New tokens attract new wallets "
        "naturally, so on a young pool this only warns. Wallets "
        "that could not be read within the scan limit are "
        "counted as unresolved, not as old."),
    "same_funder_cluster": (
        "This traces where the biggest holders' wallets got "
        "their first SOL. If several big holders were all funded "
        "by the same wallet, they are likely one operation "
        "wearing several addresses, and their combined share is "
        "the real concentration. Wallets funded by a known "
        "exchange are counted separately, because exchange "
        "withdrawals fund many unrelated people."),
}


@dataclass
class RuleResult:
    rule: str
    status: str
    reason: str
    note: str = ""


@dataclass
class Verdict:
    token: str
    results: list[RuleResult] = field(default_factory=list)
    # Set by evaluate() when the dev-exit refinement demoted a
    # dev_already_sold FAIL to WARN (dev fully exited but the
    # token demonstrably distributed since). While set, the
    # overall verdict is capped at WARN: a fully exited dev
    # cannot dump, but the launch-and-leave history stays on
    # the record (dev-exit-refinement-2026-12-05.md section 6).
    dev_exit_demoted: bool = False

    # Option A2 aggregation (backtest-2026-12-05.md section 6-7,
    # verdict-calibration-2026-12-05.md; PROPOSAL until re-validated
    # on fresh tokens): FAIL only when a trap-class (critical) rule
    # fails. Soft fails, warns and unknowns accumulate against a
    # PASS budget instead of each sinking the token. Unknowns whose
    # reason says "not applicable" never count against the budget
    # (RateKite-style: unknown adds nothing beyond the budget).
    # lp_locked + lp_lock_quality are one LP fact, counted once.
    CRITICAL_RULES = frozenset({
        "mint_authority", "freeze_authority", "token2022_extensions",
        "single_sided_pool", "sell_route", "liquidity",
        "single_holder", "holder_count", "dev_already_sold",
    })
    _LP_PAIR = ("lp_locked", "lp_lock_quality")
    _SEVERITY = {FAIL: 3, WARN: 2, UNKNOWN: 1, PASS: 0}

    def _effective_statuses(self) -> list[tuple[str, str, str]]:
        """(rule, status, reason) with the LP pair merged to one."""
        out: list[tuple[str, str, str]] = []
        lp_entries = []
        for r in self.results:
            if r.rule in self._LP_PAIR:
                lp_entries.append(r)
            else:
                out.append((r.rule, r.status, r.reason))
        if lp_entries:
            worst = max(lp_entries,
                        key=lambda r: self._SEVERITY.get(r.status, 0))
            out.append((worst.rule, worst.status, worst.reason))
        return out

    @property
    def critical_fails(self) -> list[str]:
        return [rule for rule, status, _ in self._effective_statuses()
                if status == FAIL and rule in self.CRITICAL_RULES]

    @property
    def overall(self) -> str:
        eff = self._effective_statuses()
        if any(status == FAIL and rule in self.CRITICAL_RULES
               for rule, status, _ in eff):
            return FAIL
        soft_fails = sum(1 for rule, status, _ in eff
                         if status == FAIL
                         and rule not in self.CRITICAL_RULES)
        warns = sum(1 for _, status, _ in eff if status == WARN)
        unknowns = sum(1 for _, status, reason in eff
                       if status == UNKNOWN
                       and "not applicable" not in reason.lower())
        # PASS budget (PROPOSAL): at most 2 soft fails, 4 warns,
        # 3 counted unknowns. PASS means "no trap-class flags
        # found", never "safe"; every rule result stays visible.
        if soft_fails <= 2 and warns <= 4 and unknowns <= 3:
            # Verdict ceiling: a demoted dev-exit (dev fully
            # exited, token distributed since) caps the overall
            # verdict at WARN, so a launch-and-leave history can
            # never read as a clean PASS.
            return WARN if self.dev_exit_demoted else PASS
        return WARN

    def to_dict(self) -> dict:
        return {
            "token": self.token,
            "verdict": self.overall,
            "critical_fails": self.critical_fails,
            "dev_exit_demoted": self.dev_exit_demoted,
            "rules": [
                {"rule": r.rule, "status": r.status, "reason": r.reason,
                 "note": r.note}
                for r in self.results
            ],
        }


def _unknown(rule: str, category: str, detail: str,
             resolve: str) -> RuleResult:
    """Build an UNKNOWN result with a detailed explanation.

    Every unknown must say why it is unknown and what data would
    resolve it, so an unknown never reads as a careless label.
    Categories: "not applicable", "not published by <source>",
    "insufficient data", "source unavailable". The reason format
    is "<category>: <detail>. What would resolve this: <resolve>".
    """
    return RuleResult(
        rule, UNKNOWN,
        f"{category}: {detail}. What would resolve this: {resolve}")


def _f(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _authority_revoked(value) -> bool | None:
    """GT info encodes authority as 'yes'/'no' strings or null.

    'yes' = authority still active (USDC spike: mint_authority='yes').
    None/null = revoked. Returns True if revoked, False if active,
    None if the field is missing/unparseable.
    """
    if value is None:
        return True
    if isinstance(value, bool):
        return not value
    s = str(value).strip().lower()
    if s in ("yes", "true", "active"):
        return False
    if s in ("no", "false", "none", "revoked", ""):
        return True
    return None


def _rc(rugcheck, key: str):
    """Read a field from a RugCheckData object or a plain dict."""
    if rugcheck is None:
        return None
    if isinstance(rugcheck, dict):
        return rugcheck.get(key)
    return getattr(rugcheck, key, None)


def _mf(mint, key: str):
    """Read a field from a MintData object or a plain dict."""
    return _rc(mint, key)


def evaluate(pool: dict, info: dict, now: datetime | None = None,
             rugcheck=None, mint=None, curve_stage: str | None = None,
             dex_id: str | None = None, creator=None,
             launch=None, dexscreener=None, jupiter=None,
             trades=None, locker=None, sell_quote=None,
             ticker_matches=None, cluster=None) -> Verdict:
    """Apply all rules.

    `pool` = pool attributes, `info` = token/info attributes,
    `rugcheck` = RugCheckData (or dict with lp_locked_pct /
    top10_ex_pool_pct / top10_raw_pct / burned_pct / lockers fields /
    insider_total_pct / metadata_mutable / market_pubkeys /
    single_sided_pools / near_single_sided_pools / cliff_share_pct /
    locker_types) or None when unavailable,
    `mint` = MintData (or dict with program / extension fields) or
    None when the mint account was not fetched,
    `curve_stage` = pump.fun BondingCurve stage (on_curve /
    graduated / not_pumpfun / unknown) or None when not checked,
    `dex_id` = GT dex relationship id (e.g. "pumpswap", "raydium")
    or None,
    `creator` = CreatorData (or dict with payer_wallet /
    creator_wallet / prior_launches / prior_graduations /
    prior_rug / prior_rug_source / source / note)
    or None when creator history was not fetched,
    `launch` = LaunchData (or dict with is_pumpfun_launch / settling /
    bundle_buyers_first_10s / bundle_supply_share_pct /
    launching_hold_now_pct / dev_initial_share_pct / dev_current_pct /
    source / note) or None when launch data was not fetched,
    `dexscreener` = DexScreenerPool (or dict with base_usd / quote_usd
    for the evaluated pool) or None; fallback per-side reserves for
    single_sided_pool when RugCheck markets miss the pool,
    `jupiter` = JupiterToken (or dict with mint_authority_disabled /
    freeze_authority_disabled / top_holders_pct / dev_balance_pct /
    dev_mints / launchpad / graduated_pool) or None; labeled
    fallbacks only, never overrides a primary source,
    `trades` = ChurnData (or dict with sample_n / unique_wallets /
    total_volume_usd / window_span_min / both_sides_share_pct /
    matched_share_pct / rapid_share_pct / rapid_window_min) or None
    when the sampled pool trades were not fetched,
    `locker` = LockerData (or dict with locks_total / locks_active /
    locks_cancelled / locks_expired / locks_unverified / aggregates /
    any_creator_cancelable / any_recipient_cancelable /
    any_recipient_changeable / all_verified_non_cancelable) or None
    when lock accounts were not read; on-chain cancel/recipient
    permissions for lp_lock_permissions,
    `sell_quote` = dict with routable / out_amount / error_code
    (Jupiter swap quote token -> SOL) or None when not fetched,
    `ticker_matches` = list of dicts with id / symbol / is_verified
    (Jupiter token search by symbol) or None when not fetched,
    `cluster` = ClusterData (or dict with sampled_holders /
    sampled_share_pct / age_resolved / fresh_7d_share_pct /
    fresh_24h_share_pct / funder_resolved /
    largest_funder_share_pct / largest_funder_wallets /
    exchange_funded_share_pct / source) or None when the
    bounded wallet-cluster sample was not fetched.
    """
    now = now or datetime.now(timezone.utc)
    token = info.get("address") or pool.get("address") or "?"
    v = Verdict(token=token)

    # 1-2. Mint / freeze authority (SPL mint account; solcheck + j.tools #1,#2)
    for key, label in (("mint_authority", "mint authority"),
                       ("freeze_authority", "freeze authority")):
        revoked = _authority_revoked(info.get(key)) if key in info else None
        src = ""
        if revoked is None:
            # Jupiter audit fallback (verified live 2026-12-05).
            jup = _rc(jupiter, f"{key}_disabled")
            if isinstance(jup, bool):
                revoked = jup
                src = " (Jupiter audit)"
        if revoked is True:
            v.results.append(RuleResult(key, PASS, f"{label} revoked{src}"))
        elif revoked is False:
            v.results.append(RuleResult(key, FAIL, f"{label} ACTIVE (dev can {'print tokens' if key == 'mint_authority' else 'freeze wallets'}){src}"))
        else:
            v.results.append(_unknown(
                key, "not published by GeckoTerminal or Jupiter",
                f"the {label} field is missing from both the "
                "GeckoTerminal token info and the Jupiter audit, so "
                "whether the authority was revoked cannot be read",
                f"the {label} field from either source, or a direct "
                "read of the mint account on Solana RPC"))

    # 3. Top-10 holder concentration (solcheck: <=15 pass, 15-30 warn, >30 fail)
    # Prefer RugCheck ex-pool figure; fall back to GT upper bound.
    dist = (info.get("holders") or {}).get("distribution_percentage") or {}
    gt_top10 = _f(dist.get("top_10"))
    rc_ex = _f(_rc(rugcheck, "top10_ex_pool_pct"))
    rc_raw = _f(_rc(rugcheck, "top10_raw_pct"))
    if rc_ex is not None:
        # Presentation (FUD review #3): the ex-pool figure alone
        # misleads when the top wallets carry no labels, because
        # free data cannot separate exchange custody from
        # individual holders. When RugCheck tags some top-10
        # wallets as infrastructure, lead with the share outside
        # labeled infrastructure; when nothing is labeled, say
        # so in the reason itself. Banding still uses rc_ex.
        cohorts = _rc(rugcheck, "top10_cohorts")
        ex_infra = _f(_rc(rugcheck, "top10_ex_infra_pct"))
        labeled = _f(_rc(rugcheck, "top10_labeled_pct"))
        if isinstance(cohorts, dict) and cohorts and labeled:
            both = (f"top-10 holders outside labeled infrastructure "
                    f"{ex_infra:.1f}% (ex-pool {rc_ex:.1f}%; "
                    f"{labeled:.1f}% in labeled pool/locker/burn/"
                    f"exchange wallets; RugCheck owners)")
        elif isinstance(cohorts, dict) and cohorts:
            both = (f"top-10 holders {rc_ex:.1f}% in unlabeled "
                    f"wallets (free data cannot separate exchange "
                    f"custody from individual holders; soft rule "
                    f"for this reason; RugCheck owners)")
        else:
            both = f"top-10 ex-pool {rc_ex:.1f}% (RugCheck owners)"
        if gt_top10 is not None:
            both += f"; GT {gt_top10:.1f}% incl. pools (upper bound)"
        elif rc_raw is not None:
            both += f"; RugCheck raw {rc_raw:.1f}%"
        if rc_ex > 30:
            v.results.append(RuleResult("top10_holders", FAIL, f"{both} (>30%)"))
        elif rc_ex > 15:
            v.results.append(RuleResult("top10_holders", WARN, f"{both} (15-30%)"))
        else:
            v.results.append(RuleResult("top10_holders", PASS, f"{both} (<=15%)"))
    elif gt_top10 is None:
        jup_top10 = _f(_rc(jupiter, "top_holders_pct"))
        if jup_top10 is None:
            v.results.append(_unknown(
                "top10_holders",
                "not published by GeckoTerminal, RugCheck or Jupiter",
                "no holder distribution figure is available from any "
                "of the three sources, so the share held by the 10 "
                "biggest wallets cannot be measured",
                "a top-10 holder percentage from RugCheck holder "
                "data, GeckoTerminal token info, or the Jupiter "
                "audit"))
        elif jup_top10 > 30:
            v.results.append(RuleResult("top10_holders", FAIL, f"top-10 holders {jup_top10:.1f}% (>30%; Jupiter audit, may include pools)"))
        elif jup_top10 > 15:
            v.results.append(RuleResult("top10_holders", WARN, f"top-10 holders {jup_top10:.1f}% (15-30%; Jupiter audit, may include pools)"))
        else:
            v.results.append(RuleResult("top10_holders", PASS, f"top-10 holders {jup_top10:.1f}% (<=15%; Jupiter audit, may include pools)"))
    elif gt_top10 > 30:
        v.results.append(RuleResult("top10_holders", FAIL, f"top-10 holders {gt_top10:.1f}% (>30%; GT figure may include pools)"))
    elif gt_top10 > 15:
        v.results.append(RuleResult("top10_holders", WARN, f"top-10 holders {gt_top10:.1f}% (15-30%; GT figure may include pools)"))
    else:
        v.results.append(RuleResult("top10_holders", PASS, f"top-10 holders {gt_top10:.1f}% (<=15%; GT figure may include pools)"))

    # 4. Developer holding (solcheck: <=3 pass, 3-10 warn, >10 fail)
    dev = _f(info.get("developer_holding_percentage"))
    dev_src = ""
    if dev is None:
        # RugCheck creatorBalance / token supply (verified live
        # 2026-12-05 against Jupiter audit on BONK, exact match),
        # then Jupiter audit devBalancePercentage.
        dev = _f(_rc(rugcheck, "creator_balance_pct"))
        dev_src = " (RugCheck creator balance)"
    if dev is None:
        dev = _f(_rc(jupiter, "dev_balance_pct"))
        dev_src = " (Jupiter audit)"
    if dev is None:
        v.results.append(_unknown(
            "dev_holding",
            "not published by GeckoTerminal, RugCheck or Jupiter",
            "none of the three sources publishes the creator "
            "wallet's current share, so how much the dev still "
            "holds cannot be measured",
            "a developer holding percentage from GeckoTerminal "
            "token info, the RugCheck creator balance, or the "
            "Jupiter audit"))
    elif dev > 10:
        v.results.append(RuleResult("dev_holding", FAIL, f"dev holds {dev:.1f}% (>10%){dev_src}"))
    elif dev > 3:
        v.results.append(RuleResult("dev_holding", WARN, f"dev holds {dev:.1f}% (3-10%){dev_src}"))
    else:
        v.results.append(RuleResult("dev_holding", PASS, f"dev holds {dev:.1f}% (<=3%){dev_src}"))

    # 5. Liquidity floor (solcheck yellow < $10k post-migration; Elysium floor $1k)
    reserve = _f(pool.get("reserve_in_usd"))
    if reserve is None:
        v.results.append(_unknown(
            "liquidity", "not published by GeckoTerminal",
            "the pool record carries no reserve_in_usd figure, so "
            "the dollar size of the trading pool cannot be read",
            "a reserve_in_usd value on the GeckoTerminal pool "
            "record"))
    elif reserve < 1000:
        v.results.append(RuleResult("liquidity", FAIL, f"liquidity ${reserve:,.0f} (< $1,000 floor)"))
    elif reserve < 10000:
        v.results.append(RuleResult("liquidity", WARN, f"liquidity ${reserve:,.0f} (< $10,000)"))
    else:
        v.results.append(RuleResult("liquidity", PASS, f"liquidity ${reserve:,.0f}"))

    # 6. Pool age (solcheck yellow < 1h)
    created_raw = pool.get("pool_created_at")
    age_h = None
    if created_raw:
        try:
            created = datetime.fromisoformat(str(created_raw).replace("Z", "+00:00"))
            age_h = (now - created).total_seconds() / 3600
        except ValueError:
            age_h = None
    if age_h is None:
        v.results.append(_unknown(
            "pool_age", "not published by GeckoTerminal",
            "the pool record has no readable pool_created_at "
            "timestamp, so how long the pool has existed cannot "
            "be computed",
            "a valid pool_created_at timestamp on the "
            "GeckoTerminal pool record"))
    elif age_h < 1:
        v.results.append(RuleResult("pool_age", WARN, f"pool age {age_h:.1f}h (< 1h)"))
    else:
        v.results.append(RuleResult("pool_age", PASS, f"pool age {age_h:.1f}h"))

    # 7. Buy/sell ratio h24 (solcheck yellow > 8: possible wash/bots)
    tx = (pool.get("transactions") or {}).get("h24") or {}
    buys, sells = _f(tx.get("buys")), _f(tx.get("sells"))
    if buys is None or sells is None or sells == 0:
        v.results.append(_unknown(
            "buy_sell_ratio", "insufficient data",
            "the 24-hour buy and sell counts are missing or the "
            "sell count is zero, so a buy to sell ratio cannot "
            "be computed (a token with no sells yet has no ratio, "
            "which is different from a healthy one)",
            "24-hour transaction counts with at least one sell, "
            "from the GeckoTerminal pool record"))
    else:
        ratio = buys / sells
        if ratio > 8:
            v.results.append(RuleResult("buy_sell_ratio", WARN, f"buy/sell ratio {ratio:.1f} (> 8, possible wash)"))
        else:
            v.results.append(RuleResult("buy_sell_ratio", PASS, f"buy/sell ratio {ratio:.1f}"))

    # 8. LP locked %, RugCheck liquidity-weighted figure when present
    # (solcheck: >=90 pass, 50-90 warn, <50 fail). GT has no LP-lock field.
    lp = _f(_rc(rugcheck, "lp_locked_pct"))
    lp_source = "RugCheck"
    if lp is None:
        lp = _f(info.get("lp_locked_percentage"))
        lp_source = "token info"
    if lp is None:
        markets_n = _rc(rugcheck, "markets_count")
        if rugcheck is not None and markets_n == 0:
            lp_reason = ("not published by RugCheck: RugCheck lists "
                         "no markets for this token and GeckoTerminal "
                         "has no LP-lock field, so the locked share "
                         "cannot be read. What would resolve this: "
                         "RugCheck market data for this token, or an "
                         "LP-lock figure in the token info")
        elif rugcheck is None:
            lp_reason = ("source unavailable: the RugCheck fetch "
                         "failed and GeckoTerminal has no LP-lock "
                         "field, so the locked share cannot be read. "
                         "What would resolve this: a successful "
                         "RugCheck report for this token")
        else:
            lp_reason = ("not published by RugCheck: the RugCheck "
                         "markets carry no LP-lock figure and "
                         "GeckoTerminal has no LP-lock field, so the "
                         "locked share cannot be read. What would "
                         "resolve this: an LP-lock figure on a "
                         "RugCheck market or in the token info")
        v.results.append(RuleResult("lp_locked", UNKNOWN, lp_reason))
    elif lp < 50:
        # Age-aware wording only (bands unchanged): established
        # tokens commonly keep liquidity unlocked in CLMM and
        # protocol pools that lock figures do not count, so on an
        # old pool this reads as one soft signal among 31.
        age_ctx = ("; established pools commonly hold liquidity "
                   "unlocked in CLMM/protocol pools, so read this "
                   "as one soft signal with lp_lock_quality"
                   if age_h is not None and age_h >= 720 else "")
        v.results.append(RuleResult("lp_locked", FAIL, f"LP locked {lp:.1f}% (<50%; {lp_source}){age_ctx}"))
    elif lp < 90:
        age_ctx = ("; established pools commonly hold liquidity "
                   "unlocked in CLMM/protocol pools, so read this "
                   "as one soft signal with lp_lock_quality"
                   if age_h is not None and age_h >= 720 else "")
        v.results.append(RuleResult("lp_locked", WARN, f"LP locked {lp:.1f}% (50-90%; {lp_source}){age_ctx}"))
    else:
        v.results.append(RuleResult("lp_locked", PASS, f"LP locked {lp:.1f}% (>=90%; {lp_source})"))

    # 9. Token-2022 extensions (R5/R1), mint account via Solana RPC.
    program = _mf(mint, "program")
    if mint is None or program is None:
        v.results.append(_unknown(
            "token2022_extensions", "source unavailable",
            "the mint account was not fetched (Solana RPC "
            "unavailable or the check ran with --no-rpc), so the "
            "token program and its extensions cannot be read",
            "a successful Solana RPC read of the mint account"))
    elif program == "spl-token":
        v.results.append(RuleResult(
            "token2022_extensions", PASS,
            "classic SPL Token mint (no Token-2022 extensions; Solana RPC)"))
    elif program != "token-2022":
        v.results.append(_unknown(
            "token2022_extensions", "insufficient data",
            f"the mint is owned by program {program}, which is "
            "neither the classic SPL Token program nor Token-2022, "
            "so the extension checks cannot be applied",
            "a mint owned by the SPL Token or Token-2022 program, "
            "or support for this token program"))
    else:
        fails: list[str] = []
        if _mf(mint, "permanent_delegate"):
            fails.append("permanent delegate set (can move/burn holder tokens)")
        if _mf(mint, "transfer_hook_program"):
            fails.append("transfer hook program set (sells can be blocked)")
        if _mf(mint, "pausable"):
            fails.append("pausable" + (" and currently paused"
                                       if _mf(mint, "paused") else
                                       " (authority can pause transfers)"))
        if _mf(mint, "non_transferable"):
            fails.append("non-transferable (permanent honeypot)")
        if _mf(mint, "default_account_state") == "frozen":
            fails.append("default account state frozen (new accounts frozen)")
        fee_bps = _mf(mint, "transfer_fee_bps")
        fee_bps = int(fee_bps) if isinstance(fee_bps, (int, float)) else None
        if fee_bps is not None and fee_bps > 1000:
            fails.append(f"transfer fee {fee_bps} bps (>10% PROPOSAL line)")
        exts = ", ".join(_mf(mint, "extensions") or []) or "none listed"
        if fails:
            v.results.append(RuleResult(
                "token2022_extensions", FAIL,
                "Token-2022 dangerous extension(s): " + "; ".join(fails)
                + f" (extensions: {exts}; Solana RPC)"))
        elif fee_bps:
            v.results.append(RuleResult(
                "token2022_extensions", WARN,
                f"Token-2022 transfer fee {fee_bps} bps "
                f"({fee_bps / 100:.2f}%; extensions: {exts}; Solana RPC)"))
        else:
            v.results.append(RuleResult(
                "token2022_extensions", PASS,
                f"Token-2022 mint, no dangerous extensions "
                f"(extensions: {exts}; Solana RPC)"))

    # 10. LP lock quality (R2), burned vs time-locked vs expiry.
    # PASS: burned, or locked >=90% with earliest unlock >90 days
    # (PROPOSAL line). FAIL: locked <50%, or >25% of locked USD
    # (PROPOSAL materiality) expired / unlocking within 7 days.
    burned = _f(_rc(rugcheck, "burned_pct"))
    locked_usd = _f(_rc(rugcheck, "locked_usd")) or 0.0
    soon_usd = _f(_rc(rugcheck, "soon_unlock_usd")) or 0.0
    expired_usd = _f(_rc(rugcheck, "expired_lock_usd")) or 0.0
    lockers_present = bool(_rc(rugcheck, "lockers_present"))
    earliest_ts = _rc(rugcheck, "earliest_unlock_ts")
    earliest_days = None
    if isinstance(earliest_ts, (int, float)) and earliest_ts > 0:
        earliest_days = (earliest_ts - now.timestamp()) / 86400
    if lp is None:
        v.results.append(_unknown(
            "lp_lock_quality", "not published by RugCheck",
            "the LP locked percentage itself is missing, so the "
            "quality of the lock (burned, time-locked, or expired) "
            "cannot be assessed",
            "RugCheck LP lock data for this token, the same "
            "figure the lp_locked rule needs"))
    elif lp < 50:
        v.results.append(RuleResult(
            "lp_lock_quality", FAIL,
            f"LP locked {lp:.1f}% (<50%), no meaningful lock"))
    elif locked_usd > 0 and soon_usd / locked_usd > 0.25:
        v.results.append(RuleResult(
            "lp_lock_quality", FAIL,
            f"${soon_usd:,.0f} of ${locked_usd:,.0f} locked LP already "
            f"expired or unlocking within 7 days "
            f"({soon_usd / locked_usd * 100:.0f}% > 25% PROPOSAL materiality; "
            "RugCheck lockers)"))
    elif not lockers_present and burned is None:
        v.results.append(_unknown(
            "lp_lock_quality", "not published by RugCheck",
            "an LP lock percentage exists but RugCheck publishes "
            "no locker or burn breakdown for this token, so "
            "whether the lock is burned, time-locked, or already "
            "expired cannot be verified",
            "RugCheck locker records or a burned-LP percentage "
            "for this token"))
    elif lp >= 90 and burned is not None and burned >= 0.9 * lp:
        v.results.append(RuleResult(
            "lp_lock_quality", PASS,
            f"LP burned {burned:.1f}% of supply vs locked {lp:.1f}% "
            "(burned = permanent; RugCheck)"))
    elif (lp >= 90 and earliest_days is not None and earliest_days > 90
          and expired_usd == 0):
        v.results.append(RuleResult(
            "lp_lock_quality", PASS,
            f"LP locked {lp:.1f}%, earliest unlock in {earliest_days:.0f} days "
            "(>90-day PROPOSAL line; RugCheck lockers)"))
    elif earliest_days is not None and earliest_days <= 90:
        v.results.append(RuleResult(
            "lp_lock_quality", WARN,
            f"LP locked {lp:.1f}% but earliest unlock in "
            f"{max(earliest_days, 0):.0f} days (<=90-day PROPOSAL line; "
            "RugCheck lockers)"))
    elif expired_usd > 0:
        v.results.append(RuleResult(
            "lp_lock_quality", WARN,
            f"LP locked {lp:.1f}% but ${expired_usd:,.0f} of locks already "
            "expired (unlockable now; RugCheck lockers)"))
    else:
        v.results.append(RuleResult(
            "lp_lock_quality", WARN,
            f"LP locked {lp:.1f}% but lock mechanism unverified "
            "(no burn evidence, no future unlock recorded; RugCheck)"))

    # 11. Insider/cluster networks (R3), RugCheck insiderNetworks
    # currentHolding as % of supply. Bands are PROPOSAL thresholds.
    insider = _f(_rc(rugcheck, "insider_total_pct"))
    if insider is None:
        v.results.append(_unknown(
            "insider_network", "not published by RugCheck",
            "the RugCheck report carries no insider network "
            "figure for this token, so clustered-wallet holdings "
            "cannot be measured",
            "an insiderNetworks figure in the RugCheck report "
            "for this token"))
    elif insider > 100:
        # Above 100% cannot be a share of supply: RugCheck network
        # accounting overlaps (majors read 116-478% in the
        # 2026-12-05 backtest). Demoted to WARN (Option A2): an
        # impossible percentage must not FAIL a token.
        v.results.append(RuleResult(
            "insider_network", WARN,
            f"insider networks read {insider:.1f}% of supply "
            "(>100%: RugCheck network accounting overlaps, read as "
            "heavy clustering, not a literal share; demoted to "
            "warn, PROPOSAL; RugCheck)"))
    elif insider > 30:
        v.results.append(RuleResult(
            "insider_network", FAIL,
            f"insider networks hold {insider:.1f}% of supply "
            "(>30% PROPOSAL line; RugCheck)"))
    elif insider > 10:
        v.results.append(RuleResult(
            "insider_network", WARN,
            f"insider networks hold {insider:.1f}% of supply "
            "(10-30% PROPOSAL band; RugCheck)"))
    else:
        v.results.append(RuleResult(
            "insider_network", PASS,
            f"insider networks hold {insider:.1f}% of supply "
            "(<=10% PROPOSAL line; RugCheck)"))

    # 12. Mutable metadata (R7), RugCheck tokenMeta.mutable.
    mutable = _rc(rugcheck, "metadata_mutable")
    if not isinstance(mutable, bool):
        v.results.append(_unknown(
            "mutable_metadata", "not published by RugCheck",
            "the RugCheck report has no tokenMeta section for "
            "this token, so whether the name, symbol, and image "
            "can still be changed cannot be read",
            "a tokenMeta mutability flag in the RugCheck report "
            "for this token"))
    elif mutable:
        v.results.append(RuleResult(
            "mutable_metadata", WARN,
            "metadata mutable (update authority live, name/symbol/image "
            "can be rewritten; RugCheck)"))
    else:
        v.results.append(RuleResult(
            "mutable_metadata", PASS,
            "metadata immutable (RugCheck)"))

    # 13. Wash proxy (round 2): 24h volume / liquidity turnover.
    # WARN >50x (Birdeye flag; MemeSonar penalty), FAIL >200x
    # (MemeSonar hard-warn). GT pool attrs already fetched.
    vol_raw = pool.get("volume_usd")
    vol_h24 = _f(vol_raw.get("h24")) if isinstance(vol_raw, dict) else _f(vol_raw)
    if vol_h24 is None or reserve is None or reserve <= 0:
        v.results.append(_unknown(
            "wash_proxy", "insufficient data",
            "the 24-hour volume or the pool liquidity figure is "
            "missing or zero, so the volume-to-liquidity turnover "
            "cannot be computed",
            "a 24-hour volume figure and a positive pool reserve "
            "from the GeckoTerminal pool record"))
    else:
        turnover = vol_h24 / reserve
        partial = " (pool <24h: partial window)" if age_h is not None and age_h < 24 else ""
        if turnover > 200:
            v.results.append(RuleResult(
                "wash_proxy", FAIL,
                f"24h volume/liquidity {turnover:.0f}x (>200x hard-warn line; "
                f"wash-turnover inflation{partial}; GeckoTerminal)"))
        elif turnover > 50:
            v.results.append(RuleResult(
                "wash_proxy", WARN,
                f"24h volume/liquidity {turnover:.0f}x (>50x flag line; "
                f"possible wash turnover{partial}; GeckoTerminal)"))
        else:
            v.results.append(RuleResult(
                "wash_proxy", PASS,
                f"24h volume/liquidity {turnover:.1f}x (<=50x; GeckoTerminal)"))

    # 14. Single-sided pool (round 2): per-side reserves of the
    # evaluated pool from RugCheck markets[].lp baseUSD/quoteUSD.
    pool_addr = pool.get("address")
    single = _rc(rugcheck, "single_sided_pools") or []
    near = _rc(rugcheck, "near_single_sided_pools") or []
    market_pubkeys = _rc(rugcheck, "market_pubkeys") or []
    if (rugcheck is None or not pool_addr) and dexscreener is None:
        v.results.append(_unknown(
            "single_sided_pool",
            "not published by RugCheck or DexScreener",
            "RugCheck markets are missing and no DexScreener "
            "pair was fetched, so the reserves on each side of "
            "the pool cannot be read",
            "per-side reserve figures from RugCheck markets or "
            "a matching DexScreener pair"))
    elif pool_addr in single:
        v.results.append(RuleResult(
            "single_sided_pool", FAIL,
            "evaluated pool holds no reserve on one side (single-sided; "
            "LIBRA pattern; RugCheck markets)"))
    elif pool_addr in near:
        v.results.append(RuleResult(
            "single_sided_pool", FAIL,
            "evaluated pool one side <0.1% of combined reserve "
            "(near-single-sided, PROPOSAL near-zero line; RugCheck markets)"))
    elif pool_addr in market_pubkeys:
        v.results.append(RuleResult(
            "single_sided_pool", PASS,
            "both pool sides hold reserves (RugCheck markets)"))
    elif (_f(_rc(dexscreener, "base_usd")) is not None
          and _f(_rc(dexscreener, "quote_usd")) is not None):
        # DexScreener fallback (verified live 2026-12-05): exact
        # pair match by pool address. Only an exactly-zero side
        # FAILs here; CLMM pools can sit near-zero on one side by
        # design, so the near-zero test stays RugCheck-only.
        ds_base = _f(_rc(dexscreener, "base_usd"))
        ds_quote = _f(_rc(dexscreener, "quote_usd"))
        if ds_base == 0 or ds_quote == 0:
            v.results.append(RuleResult(
                "single_sided_pool", FAIL,
                "evaluated pool holds no reserve on one side "
                f"(base ${ds_base:,.0f} / quote ${ds_quote:,.0f}; "
                "DexScreener pair reserves)"))
        else:
            v.results.append(RuleResult(
                "single_sided_pool", PASS,
                f"both pool sides hold reserves (base ${ds_base:,.0f} / "
                f"quote ${ds_quote:,.0f}; DexScreener pair reserves, "
                "RugCheck markets do not cover this pool)"))
    else:
        v.results.append(_unknown(
            "single_sided_pool",
            "not published by RugCheck or DexScreener",
            "the evaluated pool is not listed in RugCheck "
            "markets and no DexScreener pair matches its "
            "address, so the reserves on each side cannot be "
            "verified",
            "RugCheck market coverage of this pool, or a "
            "DexScreener pair with the same pool address"))

    # Shared burned-cover test (mirrors lp_lock_quality PASS logic):
    # burned LP has no lock permissions and no pull provenance risk.
    burned_cover = (lp is not None and lp >= 90 and burned is not None
                    and burned >= 0.9 * lp)

    # 15. LP lock permissions: RugCheck does NOT expose cancel/
    # recipient-change permissions, but the lock accounts do.
    # tailscout.locker_client reads them via Solana RPC (Jupiter
    # Lock / Streamflow layouts verified live 2026-12-05). Without
    # locker-account data, report UNKNOWN honestly and surface
    # locker types + cliff concentration instead. A creator-
    # cancelable lock WARNs (PROPOSAL: a revocable lock is a weak
    # lock; no source gives a hard FAIL line).
    cliff = _f(_rc(rugcheck, "cliff_share_pct"))
    locker_types = _rc(rugcheck, "locker_types") or []
    types_txt = ", ".join(str(t) for t in locker_types) or "none listed"
    lk_total = _rc(locker, "locks_total")
    lk_total = int(lk_total) if isinstance(lk_total, (int, float)) else 0
    lk_active = _rc(locker, "locks_active")
    lk_active = int(lk_active) if isinstance(lk_active, (int, float)) else 0
    lk_cancelled = _rc(locker, "locks_cancelled")
    lk_cancelled = (int(lk_cancelled)
                    if isinstance(lk_cancelled, (int, float)) else 0)
    lk_expired = _rc(locker, "locks_expired")
    lk_expired = (int(lk_expired)
                  if isinstance(lk_expired, (int, float)) else 0)
    lk_done = lk_cancelled + lk_expired
    lk_unverified = _rc(locker, "locks_unverified")
    lk_unverified = (int(lk_unverified)
                     if isinstance(lk_unverified, (int, float)) else 0)
    lk_aggregates = _rc(locker, "aggregates")
    lk_aggregates = (int(lk_aggregates)
                     if isinstance(lk_aggregates, (int, float)) else 0)
    if burned_cover:
        v.results.append(RuleResult(
            "lp_lock_permissions", PASS,
            f"LP burned {burned:.1f}%, no lock permissions apply (RugCheck)"))
    elif locker is not None and lk_total > 0:
        recip_note = ("; recipient can be changed on at least one lock"
                      if _rc(locker, "any_recipient_changeable") else "")
        cancelled_note = (f"; {lk_done} listed lock(s) already "
                          "cancelled or fully unlocked on-chain and "
                          "excluded" if lk_done else "")
        if _rc(locker, "any_creator_cancelable"):
            v.results.append(RuleResult(
                "lp_lock_permissions", WARN,
                f"a lock can be cancelled by its creator "
                f"({lk_active} active lock(s) read on-chain; cancelling "
                f"returns unvested LP to the creator, so the lock is "
                f"revocable, PROPOSAL weak-lock line{recip_note}"
                f"{cancelled_note}; Solana RPC locker accounts)"))
        elif _rc(locker, "any_recipient_cancelable"):
            v.results.append(RuleResult(
                "lp_lock_permissions", WARN,
                f"a lock can be cancelled by its recipient "
                f"({lk_active} active lock(s) read on-chain; cancelling "
                f"returns unvested LP to the creator, so the lock is "
                f"revocable, PROPOSAL weak-lock line{recip_note}"
                f"{cancelled_note}; Solana RPC locker accounts)"))
        elif cliff is not None and cliff > 50 and lk_active > 0:
            v.results.append(RuleResult(
                "lp_lock_permissions", WARN,
                f"{cliff:.0f}% of locked USD unlocks on a single date "
                f"(cliff, >50% PROPOSAL line); permissions read "
                f"on-chain: no active lock is cancelable"
                f"{recip_note}{cancelled_note} "
                "(Solana RPC locker accounts)"))
        elif _rc(locker, "all_verified_non_cancelable"):
            v.results.append(RuleResult(
                "lp_lock_permissions", PASS,
                f"no active lock can be cancelled ({lk_active} lock(s) "
                f"read on-chain{recip_note}{cancelled_note}; "
                "Solana RPC locker accounts)"))
        elif lk_active == 0 and lk_done > 0 and lk_unverified == 0:
            v.results.append(_unknown(
                "lp_lock_permissions", "insufficient data",
                "every listed lock is already cancelled or fully "
                "unlocked on-chain, so there is no active lock "
                "whose cancel or recipient-change permissions "
                "could be assessed (Solana RPC locker accounts "
                "were read)",
                "an active lock account for this token, or a "
                "future lock that is still in force"))
        else:
            v.results.append(_unknown(
                "lp_lock_permissions", "insufficient data",
                f"lock permissions were verified for {lk_active} "
                f"active lock(s) on-chain, but {lk_unverified} "
                f"lock(s) could not be read (unknown locker "
                f"program, closed account, or layout guard "
                f"failed), so permissions cannot be fully "
                f"verified{cancelled_note}",
                "readable lock accounts for every listed lock, "
                "from a supported locker program layout"))
    elif locker is not None and lk_aggregates > 0:
        v.results.append(_unknown(
            "lp_lock_permissions", "not applicable",
            "the Raydium locker entries for this token are "
            "per-market LP aggregates keyed by the LP mint, and "
            "no lock account exists on-chain to read, so there "
            "are no lock permissions to verify (Solana RPC "
            "locker accounts were checked)",
            "nothing: this lock type has no permission flags; "
            "the lock percentage itself is covered by the "
            "lp_locked and lp_lock_quality rules"))
    elif lockers_present:
        if cliff is not None and cliff > 50:
            v.results.append(RuleResult(
                "lp_lock_permissions", WARN,
                f"{cliff:.0f}% of locked USD unlocks on a single date "
                f"(cliff, >50% PROPOSAL line); checked RugCheck lockers: "
                f"cancel/recipient-change permissions are not published "
                f"by the source (locker types: {types_txt})"))
        else:
            cliff_txt = f"{cliff:.0f}%" if cliff is not None else "unknown"
            v.results.append(_unknown(
                "lp_lock_permissions", "not published by RugCheck",
                f"the RugCheck lockers were checked (types: "
                f"{types_txt}; cliff share {cliff_txt}), but "
                f"cancel and recipient-change permissions are "
                f"not published by the source, so whether the "
                f"lock can be revoked cannot be verified from "
                f"public data",
                "readable on-chain lock accounts (Jupiter Lock "
                "or Streamflow layouts) for this token"))
    else:
        v.results.append(_unknown(
            "lp_lock_permissions", "not published by RugCheck",
            "no locker data is published for this token, so "
            "whether any LP lock can be cancelled or have its "
            "recipient changed cannot be verified",
            "locker records in the RugCheck report, or readable "
            "on-chain lock accounts"))

    # 16. Pool provenance (round 2): launchpad graduation vs manual.
    if curve_stage == "graduated":
        v.results.append(RuleResult(
            "pool_provenance", PASS,
            "pump.fun graduation (BondingCurve complete=true; migration "
            "burns LP; Solana RPC)"))
    elif burned_cover:
        v.results.append(RuleResult(
            "pool_provenance", PASS,
            f"LP burned {burned:.1f}% (graduation-equivalent; RugCheck)"))
    elif _rc(jupiter, "launchpad") and _rc(jupiter, "graduated_pool"):
        v.results.append(RuleResult(
            "pool_provenance", PASS,
            f"launchpad graduation ({_rc(jupiter, 'launchpad')}; "
            "Jupiter token record)"))
    elif curve_stage == "on_curve":
        v.results.append(_unknown(
            "pool_provenance", "not applicable",
            "the token is still on the pump.fun bonding curve, "
            "so no AMM trading pool exists yet and there is no "
            "pool origin to assess",
            "the token graduating from the bonding curve, after "
            "which the created pool can be checked"))
    elif curve_stage == "not_pumpfun" and _rc(jupiter, "launchpad") \
            and str(_rc(jupiter, "launchpad")).strip().lower() \
            not in ("pump.fun", "pumpfun", "pump"):
        # Non-pump.fun launchpad identified by Jupiter (2026-12-05
        # launchpad coverage): provenance is the launchpad, but no
        # graduation is recorded, so this never PASSes on the name
        # alone; the LP figure decides warn vs unknown.
        lp_name = _rc(jupiter, "launchpad")
        if lp is not None and lp < 90:
            v.results.append(RuleResult(
                "pool_provenance", WARN,
                f"{lp_name} launch (Jupiter token record), no "
                f"graduation recorded and LP locked {lp:.1f}% "
                f"(<90%), manual-pool risk (Dexsnipe: 68% of "
                f"hand-opened pools fully withdrawn)"))
        elif lp is not None:
            v.results.append(_unknown(
                "pool_provenance", "insufficient data",
                f"the token launched on {lp_name} (Jupiter token "
                f"record) and its LP is locked {lp:.1f}%, but no "
                f"graduation from that launchpad is recorded",
                "a graduation record for this token (Jupiter "
                "graduatedPool) or an on-chain migration event"))
        else:
            v.results.append(_unknown(
                "pool_provenance", "insufficient data",
                f"the token launched on {lp_name} (Jupiter token "
                f"record), but graduation and LP data are missing",
                "a graduation record for this token (Jupiter "
                "graduatedPool) or RugCheck LP figures"))
    elif curve_stage == "not_pumpfun" and lp is not None and lp < 90:
        v.results.append(RuleResult(
            "pool_provenance", WARN,
            f"no launchpad-graduation provenance (dex: {dex_id or 'unknown'}) "
            f"and LP locked {lp:.1f}% (<90%), manual-pool risk "
            "(Dexsnipe: 68% of hand-opened pools fully withdrawn)"))
    elif curve_stage == "not_pumpfun" and lp is not None:
        v.results.append(_unknown(
            "pool_provenance", "insufficient data",
            f"the token is not a pump.fun graduation and its "
            f"LP is locked {lp:.1f}%, but no source records "
            f"whether the pool came from a launchpad graduation "
            f"or was opened by hand",
            "a launchpad record for this token (Jupiter token "
            "record) or a graduation event on-chain"))
    else:
        v.results.append(_unknown(
            "pool_provenance", "insufficient data",
            "the bonding-curve stage and the LP lock figure "
            "are both missing, so where the pool came from "
            "cannot be determined",
            "a curve-stage read from Solana RPC or an LP lock "
            "figure from RugCheck"))

    # 17. Token-2022 latent authorities (round 2): benign current
    # state + live set-authority = dangerous state can be switched
    # on later. Active dangerous states belong to rule 9.
    if mint is None or program is None:
        v.results.append(_unknown(
            "token2022_latent_authority", "source unavailable",
            "the mint account was not fetched (Solana RPC "
            "unavailable or the check ran with --no-rpc), so "
            "switched-off dangerous features with a live "
            "authority cannot be read",
            "a successful Solana RPC read of the mint account"))
    elif program == "spl-token":
        v.results.append(RuleResult(
            "token2022_latent_authority", PASS,
            "classic SPL Token mint (no Token-2022 extensions; Solana RPC)"))
    elif program != "token-2022":
        v.results.append(_unknown(
            "token2022_latent_authority", "insufficient data",
            f"the mint is owned by program {program}, which is "
            "neither the classic SPL Token program nor "
            "Token-2022, so latent-authority checks cannot be "
            "applied",
            "a mint owned by the SPL Token or Token-2022 "
            "program, or support for this token program"))
    else:
        ext_names = _mf(mint, "extensions") or []
        latents: list[str] = []
        if ("transferHook" in ext_names
                and not _mf(mint, "transfer_hook_program")
                and _mf(mint, "transfer_hook_authority")):
            latents.append(
                "transfer hook installed with null programId but live "
                "authority (hook program can be set later)")
        fee_bps_lat = _mf(mint, "transfer_fee_bps")
        fee_bps_lat = int(fee_bps_lat) if isinstance(fee_bps_lat, (int, float)) else None
        if ("transferFeeConfig" in ext_names and fee_bps_lat == 0
                and _mf(mint, "transfer_fee_authority")):
            latents.append(
                "transfer fee 0 bps but live set-authority "
                "(fee can be raised later)")
        if latents:
            v.results.append(RuleResult(
                "token2022_latent_authority", WARN,
                "latent Token-2022 authority: " + "; ".join(latents)
                + " (Solana RPC)"))
        else:
            v.results.append(RuleResult(
                "token2022_latent_authority", PASS,
                "no latent (benign-state) Token-2022 authorities "
                "(Solana RPC)"))

    # 18. Creator history (round 3): prior launches of the PAYING
    # wallet. PASS 0-5, WARN 6-19, FAIL 20+ or prior confirmed rug.
    payer = _rc(creator, "payer_wallet")
    payer_short = (f"{payer[:4]}…{payer[-4:]}"
                   if isinstance(payer, str) and len(payer) > 9
                   else (payer or "unknown payer"))
    prior_raw = _rc(creator, "prior_launches")
    prior = (int(prior_raw) if isinstance(prior_raw, (int, float))
             and not isinstance(prior_raw, bool) else None)
    prior_rug = _rc(creator, "prior_rug")
    creator_src = _rc(creator, "source") or "creator history"
    grads = _rc(creator, "prior_graduations")
    grads_txt = (f", {int(grads)} graduated"
                 if isinstance(grads, (int, float))
                 and not isinstance(grads, bool) else "")
    if creator is None:
        v.results.append(_unknown(
            "creator_history", "source unavailable",
            "creator history was not fetched (the check ran "
            "with --no-creator or the creator client is "
            "absent), so the paying wallet's prior launches "
            "were not counted",
            "a creator-history fetch from pumpdata or "
            "RugCheck for this token"))
    elif prior_rug is True:
        rug_src = _rc(creator, "prior_rug_source")
        if isinstance(rug_src, str) and rug_src.startswith("rugcheck"):
            creator_wallet = _rc(creator, "creator_wallet")
            creator_short = (f"{creator_wallet[:4]}…{creator_wallet[-4:]}"
                             if isinstance(creator_wallet, str)
                             and len(creator_wallet) > 9
                             else payer_short)
            v.results.append(RuleResult(
                "creator_history", FAIL,
                f"RugCheck flags creator history of rugged tokens "
                f"for creator {creator_short} (danger risk in the "
                f"RugCheck report; creator-field keyed, RugCheck "
                f"does not publish its rugged-classification "
                f"cut-offs; {rug_src})"))
        else:
            v.results.append(RuleResult(
                "creator_history", FAIL,
                f"payer {payer_short} has a prior confirmed rug "
                f"({creator_src})"))
    elif prior is None:
        dev_mints = _rc(jupiter, "dev_mints")
        dev_mints = (int(dev_mints) if isinstance(dev_mints, (int, float))
                     and not isinstance(dev_mints, bool) else None)
        if dev_mints is not None:
            # Jupiter audit fallback for non-pump.fun tokens:
            # devMints counts tokens minted by the dev wallet, NOT
            # pump.fun launches. Same bands as a PROPOSAL
            # extrapolation, labeled so the metric is never
            # confused with the pump.fun launch count.
            jup_label = (f"dev wallet has minted {dev_mints} tokens "
                         "(Jupiter audit devMints; not a pump.fun "
                         "launch count, bands are a PROPOSAL "
                         "extrapolation)")
            if dev_mints >= 20:
                # Option A2: the Jupiter devMints fallback must not
                # FAIL established non-pump.fun tokens (backtest
                # false positive: ORCA protocol deployer at 29).
                # Capped at WARN on this path; FAIL stays on the
                # pumpdata launch-count path and the RugCheck
                # rug-history flag.
                v.results.append(RuleResult(
                    "creator_history", WARN,
                    f"{jup_label} (>=20 serial-launcher band, capped "
                    "at warn: devMints also counts protocol deployer "
                    "mints, PROPOSAL)"))
            elif dev_mints >= 6:
                v.results.append(RuleResult(
                    "creator_history", WARN,
                    f"{jup_label} (6-19 repeat-launcher band)"))
            else:
                v.results.append(RuleResult(
                    "creator_history", PASS,
                    f"{jup_label} (0-5 band)"))
        else:
            note = _rc(creator, "note")
            lp_name = _rc(jupiter, "launchpad")
            lp_txt = (f" for launchpad {lp_name}"
                      if lp_name else "")
            v.results.append(_unknown(
                "creator_history", "not applicable",
                f"no launch record{lp_txt} and Jupiter publishes "
                f"no dev-mint count for this token, so the paying "
                f"wallet's launch history cannot be counted "
                f"(payer {payer_short}; {creator_src}"
                f"{'; ' + note if note else ''})",
                "a launch record for this token (pumpdata for "
                "pump.fun, RPC payer resolution for other "
                "launchpads), or a Jupiter audit dev-mint count"))
    elif prior >= 20:
        v.results.append(RuleResult(
            "creator_history", FAIL,
            f"payer {payer_short}: {prior} prior pump.fun launches"
            f"{grads_txt} (>=20 serial-launcher line; {creator_src})"))
    elif prior >= 6:
        v.results.append(RuleResult(
            "creator_history", WARN,
            f"payer {payer_short}: {prior} prior pump.fun launches"
            f"{grads_txt} (6-19 repeat-launcher band; {creator_src})"))
    else:
        v.results.append(RuleResult(
            "creator_history", PASS,
            f"payer {payer_short}: {prior} prior pump.fun launches"
            f"{grads_txt} (0-5; {creator_src})"))

    # 19-20. Launch bundle + dev exit (round 3). Shared launch gate:
    # no launch record = honest UNKNOWN for both. Records come from
    # pumpdata (pump.fun) or RPC launch-window reconstruction
    # (other launchpads identified by Jupiter, 2026-12-05).
    launch_src = _rc(launch, "source") or "launch record"
    is_launch = _rc(launch, "is_pumpfun_launch")
    record_kind = _rc(launch, "launch_record_kind")
    has_record = is_launch is True or record_kind == "rpc-window"
    settling = _rc(launch, "settling") is True
    launch_note = _rc(launch, "note")
    launchpad_name = _rc(launch, "launchpad") or _rc(jupiter, "launchpad")

    def _launch_gate(rule_name: str) -> bool:
        """Append UNKNOWN and return False when launch data unusable."""
        if launch is None:
            v.results.append(_unknown(
                rule_name, "source unavailable",
                "launch data was not fetched (the check ran "
                "with --no-launch or the launch client is "
                "absent), so launch-window buying cannot be "
                "assessed",
                "a launch-record fetch for this token (pumpdata "
                "for pump.fun, RPC launch-window reconstruction "
                "for other launchpads)"))
            return False
        if not has_record:
            if launchpad_name and str(launchpad_name).strip().lower() \
                    not in ("pump.fun", "pumpfun", "pump"):
                detail = (
                    f"launchpad {launchpad_name} is not covered "
                    f"by a launch data source for this token "
                    f"(pumpdata covers pump.fun launches; RPC "
                    f"launch-window reconstruction was unavailable) "
                    f"({launch_src}"
                    f"{'; ' + launch_note if launch_note else ''})")
                resolve = (
                    "a successful RPC launch-window reconstruction "
                    "(creation transaction within the signature "
                    "cap), or a launch-data source for "
                    f"{launchpad_name}")
            else:
                detail = (
                    "no launchpad is identified for this token "
                    "and it has no pump.fun launch record; tokens "
                    "launched before launchpad records existed "
                    "(for example direct Raydium launches from "
                    "2021) have no launch record on any launchpad "
                    f"({launch_src}"
                    f"{'; ' + launch_note if launch_note else ''})")
                resolve = (
                    "nothing for a token launched before "
                    "launchpad records; for a newer token, a "
                    "launchpad identification (Jupiter token "
                    "record) plus a launch-window record; the "
                    "other rules still apply")
            v.results.append(_unknown(
                rule_name, "not applicable", detail, resolve))
            return False
        if settling:
            v.results.append(_unknown(
                rule_name, "insufficient data",
                "the launch data is still settling because "
                "the first buyers are still moving, so the "
                f"launch-window figures are not final yet "
                f"({launch_src})",
                "re-checking after the launch window settles, "
                "when the launch record reports final figures"))
            return False
        return True

    # 19. Dev already sold: payer current balance vs launch buy.
    # Size gate (Option A2, PROPOSAL): FAIL only when the initial
    # launch share was material (>=10%) and >=90% is gone; a small
    # launch buy fully sold is ordinary profit-taking, WARN max.
    dev_sold_status = None
    if _launch_gate("dev_already_sold"):
        initial = _f(_rc(launch, "dev_initial_share_pct"))
        current = _f(_rc(launch, "dev_current_pct"))
        # On the RPC reconstruction path the initial figure is the
        # payer's net received in the launch window (a buy or a
        # retained creation allocation), not a recorded buy.
        dev_initial_txt = (
            f"dev received {initial:.1f}% in the launch window "
            f"(buy or retained allocation)"
            if record_kind == "rpc-window" and initial is not None
            else f"dev bought {initial:.1f}% at launch"
            if initial is not None else "")
        if initial is None:
            v.results.append(_unknown(
                "dev_already_sold", "insufficient data",
                "the dev's launch buy cannot be identified "
                "because the paying wallet is not the top "
                "buyer and does not appear in the bundle "
                f"wallet list ({launch_src}), so there is no "
                "launch share to compare against",
                "a launch record that identifies the paying "
                "wallet's buy in the launch window"))
        elif current is None:
            v.results.append(_unknown(
                "dev_already_sold", "source unavailable",
                f"the {dev_initial_txt}, but "
                f"the paying wallet's current balance could "
                f"not be read ({launch_src}), so how much was "
                f"sold cannot be computed",
                "a successful Solana RPC balance read for the "
                "paying wallet"))
        elif initial <= 0:
            zero_txt = ("dev received nothing in the launch window "
                        "(0% net)"
                        if record_kind == "rpc-window"
                        else "dev made no launch buy "
                             "(0% in bundle record)")
            v.results.append(RuleResult(
                "dev_already_sold", PASS,
                f"{zero_txt}, currently holds {current:.1f}% "
                f"({launch_src})"))
        else:
            gone = max(0.0, 1.0 - current / initial) * 100.0
            if gone >= 90 and initial >= 10:
                v.results.append(RuleResult(
                    "dev_already_sold", FAIL,
                    f"{dev_initial_txt}, now holds "
                    f"{current:.2f}% ({gone:.0f}% sold or moved; "
                    f">=90% gone of a >=10% initial share, PROPOSAL "
                    f"size-gated near-full-exit line; {launch_src})"))
            elif gone >= 90:
                v.results.append(RuleResult(
                    "dev_already_sold", WARN,
                    f"{dev_initial_txt}, now holds "
                    f"{current:.2f}% ({gone:.0f}% sold or moved; "
                    f"near-full exit but initial share under the 10% "
                    f"PROPOSAL size gate, capped at warn; {launch_src})"))
            elif gone >= 50:
                v.results.append(RuleResult(
                    "dev_already_sold", WARN,
                    f"{dev_initial_txt}, now holds "
                    f"{current:.2f}% ({gone:.0f}% sold or moved; "
                    f">=50% PROPOSAL majority-exit line; {launch_src})"))
            else:
                v.results.append(RuleResult(
                    "dev_already_sold", PASS,
                    f"{dev_initial_txt}, still holds "
                    f"{current:.2f}% ({gone:.0f}% sold or moved; "
                    f"{launch_src})"))
        dev_sold_status = v.results[-1].status

    # 20. Bundle still held: launch-window buyers' current share.
    # Context-aware (Option A2, PROPOSAL; calibration doc section
    # 5): FAIL only when >=25% is still held AND concentrated
    # (<=5 launch buyers, or the dev has fully exited a material
    # launch buy). A dispersed bundle still holding is a holder
    # base that can keep a floor, so it WARNs instead of failing.
    if _launch_gate("bundle_still_held"):
        hold_now = _f(_rc(launch, "launching_hold_now_pct"))
        at_creation = _f(_rc(launch, "bundle_supply_share_pct"))
        buyers = _rc(launch, "bundle_buyers_first_10s")
        buyers_n = (int(buyers) if isinstance(buyers, (int, float))
                    and not isinstance(buyers, bool) else None)
        buyers_txt = (f"{buyers_n} buyers in first 10s"
                      if buyers_n is not None else "buyers unknown")
        creation_txt = (f", took {at_creation:.1f}% at creation"
                        if at_creation is not None else "")
        dev_exited = dev_sold_status == FAIL
        concentrated = ((buyers_n is not None and buyers_n <= 5)
                        or dev_exited)
        if hold_now is None:
            v.results.append(_unknown(
                "bundle_still_held", "source unavailable",
                "the launching wallets' current combined "
                f"holding could not be read ({launch_src}), "
                "so how much of the launch bundle is still "
                "held cannot be computed",
                "a launch record with the launching wallets' "
                "current holding (pumpdata, or RPC balances for "
                "the reconstructed launch window)"))
        elif hold_now >= 25 and concentrated:
            why = ("dev has exited" if dev_exited
                   else f"only {buyers_n} launch buyers")
            v.results.append(RuleResult(
                "bundle_still_held", FAIL,
                f"launch-window buyers ({buyers_txt}{creation_txt}) "
                f"still hold {hold_now:.1f}% of supply, concentrated "
                f"({why}; >=25% held in few hands, PROPOSAL "
                f"supply-control line; {launch_src})"))
        elif hold_now >= 10:
            if buyers_n is not None and buyers_n >= 10 and not dev_exited:
                ctx = ("dispersed across many launch buyers; a "
                       "spread-out holder base can keep a floor, "
                       "so this warns instead of failing")
            elif hold_now >= 25:
                ctx = ("above the 25% line but not concentrated "
                       "(buyer count above 5 and dev not fully "
                       "exited), so this warns instead of failing")
            else:
                ctx = ">=10% PROPOSAL line"
            v.results.append(RuleResult(
                "bundle_still_held", WARN,
                f"launch-window buyers ({buyers_txt}{creation_txt}) "
                f"still hold {hold_now:.1f}% of supply "
                f"({ctx}; {launch_src})"))
        else:
            v.results.append(RuleResult(
                "bundle_still_held", PASS,
                f"launch-window buyers ({buyers_txt}{creation_txt}) "
                f"still hold {hold_now:.1f}% of supply "
                f"(<10%; {launch_src})"))

    # 21. Wash churn (sampled): per-wallet rapid round trips in the
    # last-300 pool trades (GeckoTerminal public trades, keyless,
    # 1 call; tailscout.trades_client). Gating metric is rapid
    # round-trip share (same fee-payer wallet buys and sells within
    # the rapid window, volume-matched). Bands PASS <=35% / WARN
    # 35-65% / FAIL >65% are PROPOSAL extreme-only lines calibrated
    # on the 2026-12-05 live spike (BONK 23.9%, WIF 2.6%, BB84
    # 1.9% at a 5-minute window): arbitrage/scalping bots churn on
    # healthy pools too, so only extreme churn counts. Plain
    # matched share (43-68% on those same pools) is reported for
    # context but never gated on.
    churn_n = _rc(trades, "sample_n")
    churn_n = (int(churn_n) if isinstance(churn_n, (int, float))
               and not isinstance(churn_n, bool) else None)
    churn_wallets = _rc(trades, "unique_wallets")
    churn_wallets = (int(churn_wallets)
                     if isinstance(churn_wallets, (int, float))
                     and not isinstance(churn_wallets, bool) else None)
    churn_vol = _f(_rc(trades, "total_volume_usd"))
    rapid = _f(_rc(trades, "rapid_share_pct"))
    if trades is None:
        v.results.append(_unknown(
            "wash_churn", "source unavailable",
            "the sampled pool trades were not fetched (the "
            "check ran with --no-trades or the trades client "
            "is absent), so per-wallet rapid round trips "
            "cannot be measured",
            "a sampled-trades fetch from GeckoTerminal for "
            "this pool"))
    elif (churn_n is None or churn_n < 30 or churn_wallets is None
          or churn_wallets < 5 or churn_vol is None or churn_vol < 50
          or rapid is None):
        v.results.append(_unknown(
            "wash_churn", "insufficient data",
            (f"the trade sample is too small to judge churn "
             f"(sampled {churn_n if churn_n is not None else '?'} "
             f"trades, {churn_wallets if churn_wallets is not None else '?'} "
             f"wallets, ${churn_vol:,.0f} volume; the minimum "
             f"sample is 30 trades, 5 wallets, and $50 of "
             f"volume, because a handful of trades cannot "
             f"distinguish bots from normal trading; "
             f"GeckoTerminal sampled trades)"
             if churn_vol is not None else
             "the sampled trades carry no usable volume "
             "figures, so churn cannot be measured "
             "(GeckoTerminal sampled trades)"),
            "more trading activity in this pool, so a later "
            "check can sample at least 30 trades from at "
            "least 5 wallets"))
    else:
        matched = _f(_rc(trades, "matched_share_pct"))
        both = _f(_rc(trades, "both_sides_share_pct"))
        span = _f(_rc(trades, "window_span_min"))
        win = _f(_rc(trades, "rapid_window_min")) or 5.0
        ctx = (f"matched round-trip {matched:.0f}%"
               if matched is not None else "matched n/a")
        if both is not None:
            ctx += f", both-sides {both:.0f}%"
        span_txt = (f" over {span:.0f} min" if span is not None else "")
        base = (f"sampled rapid churn {rapid:.1f}% (same wallet buys "
                f"and sells within {win:.0f} min; {ctx}; sample: "
                f"{churn_n} trades, {churn_wallets} wallets, "
                f"${churn_vol:,.0f}{span_txt}; wallet = tx fee payer; "
                f"GeckoTerminal sampled trades)")
        if rapid > 65:
            v.results.append(RuleResult(
                "wash_churn", FAIL,
                f"{base} (>65% PROPOSAL extreme-churn line)"))
        elif rapid > 35:
            v.results.append(RuleResult(
                "wash_churn", WARN,
                f"{base} (>35% PROPOSAL line; bots/arbitrage also "
                "churn, read with wash_proxy)"))
        else:
            v.results.append(RuleResult(
                "wash_churn", PASS,
                f"{base} (<=35% PROPOSAL line)"))

    # 22. Token-2022 extended issuer controls (round 4): display/
    # privacy/close controls that are WARN-level, distinct from the
    # hard honeypot extensions in rule 9. Verified live 2026-12-05
    # on PYUSD (confidential + mint close authority) and TSLAx
    # (scaled UI amount + confidential).
    if mint is None or program is None:
        v.results.append(_unknown(
            "token2022_extended_controls", "source unavailable",
            "the mint account was not fetched (Solana RPC "
            "unavailable or the check ran with --no-rpc), so "
            "issuer controls such as confidential transfers "
            "or a mint close authority cannot be read",
            "a successful Solana RPC read of the mint account"))
    elif program == "spl-token":
        v.results.append(RuleResult(
            "token2022_extended_controls", PASS,
            "classic SPL Token mint (no Token-2022 extensions; Solana RPC)"))
    elif program != "token-2022":
        v.results.append(_unknown(
            "token2022_extended_controls", "insufficient data",
            f"the mint is owned by program {program}, which "
            "is neither the classic SPL Token program nor "
            "Token-2022, so issuer-control checks cannot be "
            "applied",
            "a mint owned by the SPL Token or Token-2022 "
            "program, or support for this token program"))
    else:
        controls: list[str] = []
        if _mf(mint, "confidential_transfer"):
            controls.append(
                "confidential transfers enabled (balances/amounts can "
                "be hidden; holder analytics cannot see confidential "
                "balances)")
        if _mf(mint, "scaled_ui_authority"):
            controls.append(
                f"scaled UI amount with live multiplier authority "
                f"(multiplier {_mf(mint, 'scaled_ui_multiplier')}; "
                "displayed balances can be rescaled)")
        if _mf(mint, "interest_bearing") and _mf(mint, "interest_rate_authority"):
            controls.append(
                "interest-bearing with live rate authority (displayed "
                "balance growth rate can be changed)")
        if _mf(mint, "mint_close_authority"):
            controls.append(
                "mint close authority set (issuer can close the mint "
                "account)")
        if controls:
            v.results.append(RuleResult(
                "token2022_extended_controls", WARN,
                "Token-2022 issuer control(s): " + "; ".join(controls)
                + " (Solana RPC)"))
        else:
            v.results.append(RuleResult(
                "token2022_extended_controls", PASS,
                "no confidential/scaled/interest/close controls "
                "(Solana RPC)"))

    # 23. Single largest non-pool holder (round 4; RugCheck
    # "Single holder ownership" risk). PROPOSAL bands.
    top1 = _f(_rc(rugcheck, "top1_ex_pool_pct"))
    if top1 is None:
        v.results.append(_unknown(
            "single_holder", "not published by RugCheck",
            "the RugCheck topHolders list is missing, or "
            "every listed account is a trading pool, so the "
            "largest single non-pool holder cannot be "
            "identified",
            "a RugCheck topHolders list with at least one "
            "non-pool account"))
    elif top1 > 25:
        v.results.append(RuleResult(
            "single_holder", FAIL,
            f"largest single non-pool holder {top1:.1f}% (>25% "
            "PROPOSAL line; RugCheck topHolders ex-pool)"))
    elif top1 > 10:
        v.results.append(RuleResult(
            "single_holder", WARN,
            f"largest single non-pool holder {top1:.1f}% (10-25% "
            "PROPOSAL band; RugCheck topHolders ex-pool)"))
    else:
        v.results.append(RuleResult(
            "single_holder", PASS,
            f"largest single non-pool holder {top1:.1f}% (<=10% "
            "PROPOSAL line; RugCheck topHolders ex-pool)"))

    # 24. Holder count (round 4). GT holders.count first, then
    # Jupiter holderCount, then RugCheck totalHolders (>0 only;
    # RugCheck reports 0 for unindexed tokens). PROPOSAL bands.
    holders_n = None
    holders_src = ""
    gt_holders = (info.get("holders") or {}).get("count")
    if isinstance(gt_holders, (int, float)) and not isinstance(gt_holders, bool):
        holders_n, holders_src = int(gt_holders), "GeckoTerminal"
    if holders_n is None:
        jup_holders = _rc(jupiter, "holder_count")
        if isinstance(jup_holders, (int, float)) and not isinstance(jup_holders, bool):
            holders_n, holders_src = int(jup_holders), "Jupiter"
    if holders_n is None:
        rc_holders = _rc(rugcheck, "total_holders")
        if isinstance(rc_holders, (int, float)) and not isinstance(rc_holders, bool) and rc_holders > 0:
            holders_n, holders_src = int(rc_holders), "RugCheck"
    if holders_n is None:
        v.results.append(_unknown(
            "holder_count",
            "not published by GeckoTerminal, Jupiter or RugCheck",
            "none of the three sources publishes a holder "
            "count for this token (RugCheck reports zero for "
            "unindexed tokens, which means unpublished, not "
            "zero holders), so the size of the holder base "
            "cannot be measured",
            "a holder count from GeckoTerminal token info, "
            "the Jupiter token record, or RugCheck"))
    elif holders_n < 25:
        # Age gate (Option A2, PROPOSAL; Jupiter-style age
        # conditioning): a pool under 24h old cannot have grown a
        # holder base yet, so the fail line warns instead. Dead
        # tokens with old pools still fail.
        if age_h is not None and age_h < 24:
            v.results.append(RuleResult(
                "holder_count", WARN,
                f"{holders_n} holders (<25 PROPOSAL line, but pool "
                f"age {age_h:.1f}h is under the 24h age gate, so "
                f"this warns instead of failing; {holders_src})"))
        else:
            v.results.append(RuleResult(
                "holder_count", FAIL,
                f"{holders_n} holders (<25 PROPOSAL line; {holders_src})"))
    elif holders_n < 200:
        v.results.append(RuleResult(
            "holder_count", WARN,
            f"{holders_n} holders (<200 PROPOSAL line; {holders_src})"))
    else:
        v.results.append(RuleResult(
            "holder_count", PASS,
            f"{holders_n:,} holders (>=200; {holders_src})"))

    # 25. Liquidity ratio (round 4): total on-chain liquidity vs
    # market value. Jupiter's aggregate across pools is preferred
    # (a major like BONK spreads liquidity over many pools; one
    # pool alone reads 0.1% while the total reads 3.5%, verified
    # live 2026-12-05); evaluated-pool reserve is the fallback.
    mcap = _f(pool.get("market_cap_usd")) or _f(pool.get("fdv_usd"))
    total_liq = _f(_rc(jupiter, "total_liquidity_usd"))
    liq_used = total_liq if total_liq is not None else reserve
    liq_src = ("Jupiter total liquidity" if total_liq is not None
               else "evaluated pool reserve; GeckoTerminal")
    if liq_used is None or mcap is None or mcap <= 0:
        v.results.append(_unknown(
            "liquidity_ratio", "insufficient data",
            "the market cap or fully diluted value, or the "
            "liquidity figure itself, is missing, so "
            "liquidity as a share of market value cannot be "
            "computed",
            "a market cap or FDV figure plus a liquidity "
            "figure, from GeckoTerminal or Jupiter"))
    else:
        ratio_pct = liq_used / mcap * 100.0
        if ratio_pct < 1:
            v.results.append(RuleResult(
                "liquidity_ratio", FAIL,
                f"liquidity is {ratio_pct:.1f}% of market value "
                f"(<1% PROPOSAL line; {liq_src})"))
        elif ratio_pct < 5:
            v.results.append(RuleResult(
                "liquidity_ratio", WARN,
                f"liquidity is {ratio_pct:.1f}% of market value "
                f"(1-5% PROPOSAL band; {liq_src})"))
        else:
            v.results.append(RuleResult(
                "liquidity_ratio", PASS,
                f"liquidity is {ratio_pct:.1f}% of market value "
                f"(>=5%; {liq_src})"))

    # 26. LP providers (round 4; RugCheck totalLPProviders,
    # "Low amount of LP Providers" risk). PROPOSAL bands.
    lp_providers = _rc(rugcheck, "total_lp_providers")
    lp_providers = (int(lp_providers)
                    if isinstance(lp_providers, (int, float))
                    and not isinstance(lp_providers, bool) else None)
    if rugcheck is None or lp_providers is None:
        v.results.append(_unknown(
            "lp_providers", "not published by RugCheck",
            "the RugCheck report carries no LP provider "
            "count for this token, so how many wallets "
            "supply the pool cannot be measured",
            "a totalLPProviders figure in the RugCheck "
            "report for this token"))
    elif _rc(rugcheck, "markets_count") == 0 or lp_providers == 0:
        v.results.append(_unknown(
            "lp_providers", "not published by RugCheck",
            "RugCheck reports no LP providers for this token "
            "because the token is unindexed or trades in "
            "CLMM pools that RugCheck does not count, so the "
            "published zero is not a usable count (checked, "
            "the source publishes none)",
            "RugCheck market indexing of this token's pools, "
            "which would publish a real provider count"))
    elif lp_providers == 1:
        v.results.append(RuleResult(
            "lp_providers", FAIL,
            "1 LP provider (PROPOSAL line; one wallet can pull "
            "the pool; RugCheck)"))
    elif lp_providers < 5:
        v.results.append(RuleResult(
            "lp_providers", WARN,
            f"{lp_providers} LP providers (2-4 PROPOSAL band; RugCheck)"))
    else:
        v.results.append(RuleResult(
            "lp_providers", PASS,
            f"{lp_providers} LP providers (>=5; RugCheck)"))

    # 27. Social presence (round 4, warn-only PROPOSAL): any
    # website/social link on GT token info or DexScreener pair info.
    gt_links = []
    for key in ("websites",):
        val = info.get(key)
        if isinstance(val, list):
            gt_links += [str(x) for x in val if x]
    for key in ("twitter_handle", "telegram_handle", "discord_url",
                "farcaster_url", "zora_url"):
        val = info.get(key)
        if isinstance(val, str) and val.strip():
            gt_links.append(val)
    ds_links = ((_rc(dexscreener, "websites_count") or 0)
                + (_rc(dexscreener, "socials_count") or 0))
    info_fetched = bool(info)
    if gt_links or ds_links:
        srcs = []
        if gt_links:
            srcs.append(f"{len(gt_links)} link(s) on token info")
        if ds_links:
            srcs.append(f"{ds_links} link(s) on DexScreener profile")
        v.results.append(RuleResult(
            "social_presence", PASS,
            "public links present (" + "; ".join(srcs)
            + "; team-submitted, not an endorsement)"))
    elif info_fetched or dexscreener is not None:
        v.results.append(RuleResult(
            "social_presence", WARN,
            "no website or social links published (token info and "
            "DexScreener profile checked; PROPOSAL warn-only)"))
    else:
        v.results.append(_unknown(
            "social_presence", "source unavailable",
            "neither the GeckoTerminal token info nor a "
            "DexScreener profile could be fetched, so "
            "whether the token lists any website or social "
            "account cannot be checked",
            "a successful token-info fetch from "
            "GeckoTerminal or DexScreener"))

    # 28. Sell route (round 4): Jupiter swap quote token -> SOL.
    # PASS = route exists; WARN = NO_ROUTES_FOUND despite real pool
    # reserve and not on the bonding curve. A quote is not a
    # simulated transfer.
    if sell_quote is None:
        v.results.append(_unknown(
            "sell_route", "source unavailable",
            "no Jupiter sell quote was fetched, so whether "
            "a swap route from this token to SOL exists "
            "cannot be checked",
            "a successful Jupiter quote request for this "
            "token"))
    elif _rc(sell_quote, "routable") is True:
        v.results.append(RuleResult(
            "sell_route", PASS,
            "Jupiter returns a sell route to SOL (quote only, not a "
            "simulated transfer; Jupiter quote API)"))
    elif curve_stage == "on_curve":
        v.results.append(_unknown(
            "sell_route", "not applicable",
            "the token is still on the pump.fun bonding "
            "curve, and Jupiter does not route bonding-curve "
            "sells, so the absence of a Jupiter route says "
            "nothing about sellability here",
            "the token graduating to an AMM pool, after "
            "which Jupiter routing can be checked"))
    elif reserve is not None and reserve >= 1000:
        # Option A2 critical class: no sell route despite real
        # reserve is a trap (buyers can get in but not out), so
        # this FAILs instead of warning.
        v.results.append(RuleResult(
            "sell_route", FAIL,
            f"no Jupiter sell route found despite ${reserve:,.0f} "
            "pool reserve (NO_ROUTES_FOUND; buyers may not be able "
            "to exit via aggregators; Jupiter quote API)"))
    else:
        v.results.append(_unknown(
            "sell_route", "insufficient data",
            "Jupiter returned no sell route, but the pool "
            "reserve is below $1,000 or itself unknown, and "
            "thin pools are often unroutable for size "
            "reasons alone, so this cannot be read as a "
            "sell trap (Jupiter quote API)",
            "a pool reserve of at least $1,000, which would "
            "make a missing route meaningful, or a route "
            "appearing in a later quote"))

    # 29. Ticker collision (round 4): a different Jupiter-verified
    # mint with the same symbol = impersonation risk.
    symbol = info.get("symbol")
    if ticker_matches is None or not symbol:
        v.results.append(_unknown(
            "ticker_collision", "source unavailable",
            "the Jupiter token search by symbol was not "
            "fetched, or the token's symbol itself is "
            "unknown, so whether a verified token already "
            "uses this ticker cannot be checked",
            "a Jupiter token search for this symbol, plus "
            "the symbol from the token info"))
    else:
        namesakes = [m for m in ticker_matches
                     if isinstance(m, dict)
                     and str(m.get("symbol") or "").lower() == str(symbol).lower()
                     and m.get("id") and m.get("id") != token]
        verified_namesakes = [m for m in namesakes
                              if m.get("is_verified") is True]
        self_verified = any(
            isinstance(m, dict) and m.get("id") == token
            and m.get("is_verified") is True for m in ticker_matches)
        if verified_namesakes and not self_verified:
            v.results.append(RuleResult(
                "ticker_collision", WARN,
                f"ticker {symbol} is already used by a Jupiter-"
                f"verified token ({verified_namesakes[0].get('id')}); "
                "this mint is not the verified one (impersonation "
                "risk; Jupiter token search)"))
        elif self_verified:
            v.results.append(RuleResult(
                "ticker_collision", PASS,
                f"this mint is the Jupiter-verified {symbol} "
                "(Jupiter token search)"))
        else:
            v.results.append(RuleResult(
                "ticker_collision", PASS,
                f"no Jupiter-verified token shares ticker {symbol} "
                "(Jupiter token search)"))

    # 30-31. Hidden-wallet signals (round 5, 2026-12-06): bounded
    # wallet-age + first-funder sampling over the top
    # non-infrastructure holders (tailscout.wallet_cluster_client).
    # Both are soft rules (not trap-class): they count against the
    # PASS budget, never sink a token alone. Fewer than 5 resolved
    # sampled holders = UNKNOWN with the counts stated.
    cluster_src = _rc(cluster, "source") or "wallet cluster sample"
    sampled_n = _rc(cluster, "sampled_holders")
    sampled_n = (int(sampled_n) if isinstance(sampled_n, (int, float))
                 and not isinstance(sampled_n, bool) else None)
    sampled_share = _f(_rc(cluster, "sampled_share_pct"))
    age_resolved = _rc(cluster, "age_resolved")
    age_resolved = (int(age_resolved)
                    if isinstance(age_resolved, (int, float))
                    and not isinstance(age_resolved, bool) else None)
    fresh7 = _f(_rc(cluster, "fresh_7d_share_pct"))
    fresh24 = _f(_rc(cluster, "fresh_24h_share_pct"))
    funder_resolved = _rc(cluster, "funder_resolved")
    funder_resolved = (int(funder_resolved)
                       if isinstance(funder_resolved, (int, float))
                       and not isinstance(funder_resolved, bool) else None)
    funder_share = _f(_rc(cluster, "largest_funder_share_pct"))
    funder_wallets = _rc(cluster, "largest_funder_wallets")
    funder_wallets = (int(funder_wallets)
                      if isinstance(funder_wallets, (int, float))
                      and not isinstance(funder_wallets, bool) else None)
    exch_funded = _f(_rc(cluster, "exchange_funded_share_pct"))

    def _cluster_gate(rule_name: str, resolved, resolved_label: str) -> bool:
        if cluster is None:
            v.results.append(_unknown(
                rule_name, "source unavailable",
                "the bounded wallet-cluster sample was not "
                "fetched (the check ran with --no-cluster or "
                "the cluster client is absent), so holder "
                "wallet ages and funders were not read",
                "a wallet-cluster sample fetch (bounded Solana "
                "RPC signature reads over the top holders)"))
            return False
        if resolved is None or resolved < 5:
            v.results.append(_unknown(
                rule_name, "insufficient data",
                f"only {resolved if resolved is not None else 0} "
                f"of {sampled_n if sampled_n is not None else 0} "
                f"sampled top holders had a resolved "
                f"{resolved_label} within the bounded signature "
                f"scan (minimum 5), so the figure would rest on "
                f"too thin a sample ({cluster_src})",
                "more sampled holders resolving inside the scan "
                "bound, from a later check or a deeper RPC "
                "endpoint"))
            return False
        return True

    # 30. Fresh-wallet share: supply share of sampled top holders
    # whose wallet first transacted within 7 days (PROPOSAL bands).
    if _cluster_gate("fresh_wallet_share", age_resolved, "wallet age"):
        fresh24_txt = (f", {fresh24:.1f}% within 24h"
                       if fresh24 is not None else "")
        sample_txt = (f"sample: {age_resolved} of {sampled_n} top "
                      f"holders resolved"
                      + (f", holding {sampled_share:.1f}% of supply"
                         if sampled_share is not None else ""))
        if fresh7 is None:
            v.results.append(_unknown(
                "fresh_wallet_share", "insufficient data",
                f"wallet ages resolved for {age_resolved} sampled "
                f"holders but no fresh share could be computed "
                f"({cluster_src})",
                "holder supply shares for the resolved wallets, "
                "from the holders data"))
        elif fresh7 > 50 and age_h is not None and age_h > 168:
            v.results.append(RuleResult(
                "fresh_wallet_share", FAIL,
                f"{fresh7:.1f}% of supply sits in sampled top "
                f"holders whose wallets are under 7 days old"
                f"{fresh24_txt} on a pool {age_h:.0f}h old "
                f"(>50% PROPOSAL line; {sample_txt}; {cluster_src})"))
        elif fresh7 > 50:
            v.results.append(RuleResult(
                "fresh_wallet_share", WARN,
                f"{fresh7:.1f}% of supply sits in sampled top "
                f"holders whose wallets are under 7 days old"
                f"{fresh24_txt}, but the pool is "
                f"{age_h:.1f}h old (7 days or younger), and new "
                f"tokens attract new wallets, so this caps at "
                f"warn (PROPOSAL age cap; {sample_txt}; "
                f"{cluster_src})"
                if age_h is not None else
                f"{fresh7:.1f}% of supply sits in sampled top "
                f"holders whose wallets are under 7 days old"
                f"{fresh24_txt} (>50% PROPOSAL line, pool age "
                f"unknown so capped at warn; {sample_txt}; "
                f"{cluster_src})"))
        elif fresh7 > 30:
            v.results.append(RuleResult(
                "fresh_wallet_share", WARN,
                f"{fresh7:.1f}% of supply sits in sampled top "
                f"holders whose wallets are under 7 days old"
                f"{fresh24_txt} (30-50% PROPOSAL band; "
                f"{sample_txt}; {cluster_src})"))
        else:
            v.results.append(RuleResult(
                "fresh_wallet_share", PASS,
                f"{fresh7:.1f}% of supply sits in sampled top "
                f"holders whose wallets are under 7 days old"
                f"{fresh24_txt} (<=30% PROPOSAL line; "
                f"{sample_txt}; {cluster_src})"))

    # 31. Same-funder cluster: largest non-exchange first-funder
    # group among sampled top holders (PROPOSAL bands).
    if _cluster_gate("same_funder_cluster", funder_resolved,
                     "first funder"):
        exch_txt = (f"; {exch_funded:.1f}% of supply in sampled "
                    f"holders was funded by a curated exchange "
                    f"wallet (counted separately, not a cluster)"
                    if exch_funded else "")
        if funder_share is None or funder_wallets is None:
            v.results.append(_unknown(
                "same_funder_cluster", "insufficient data",
                f"first funders resolved for {funder_resolved} "
                f"sampled holders but no cluster share could be "
                f"computed ({cluster_src})",
                "holder supply shares for the resolved wallets, "
                "from the holders data"))
        elif funder_share > 40 and funder_wallets >= 3:
            v.results.append(RuleResult(
                "same_funder_cluster", FAIL,
                f"{funder_wallets} sampled top holders holding "
                f"{funder_share:.1f}% of supply share one first "
                f"funder (non-exchange; >40% across >=3 wallets, "
                f"PROPOSAL coordinated-cluster line{exch_txt}; "
                f"{cluster_src})"))
        elif funder_share > 20 or (funder_wallets >= 3
                                   and funder_share > 10):
            v.results.append(RuleResult(
                "same_funder_cluster", WARN,
                f"{funder_wallets} sampled top holder(s) holding "
                f"{funder_share:.1f}% of supply share one first "
                f"funder (non-exchange; PROPOSAL warn band"
                f"{exch_txt}; {cluster_src})"))
        else:
            v.results.append(RuleResult(
                "same_funder_cluster", PASS,
                f"largest shared first funder covers "
                f"{funder_wallets} sampled top holder(s) holding "
                f"{funder_share:.1f}% of supply (non-exchange; "
                f"<=20% PROPOSAL line{exch_txt}; {cluster_src})"))

    # Dev-exit refinement (dev-exit-refinement-2026-12-05.md,
    # PROPOSAL): a size-gated dev_already_sold FAIL demotes to
    # WARN when the token demonstrably distributed and kept
    # running after the exit. All conditions must hold, from
    # data already fetched: at least 1,000 holders, at least
    # $50,000 liquidity, pool at least 24h old, top-10 ex-pool
    # at most 30%, no critical single-holder fail, and the
    # launch bundle not FAIL. A fully exited dev cannot dump;
    # the same exit pattern on a dead or re-concentrated token
    # stays FAIL (backtest rugs CAR, AnthropicAI and HEHE each
    # fail at least two conditions). Demotion also caps the
    # overall verdict at WARN (see Verdict.overall).
    _by_rule = {r.rule: r for r in v.results}
    _dev = _by_rule.get("dev_already_sold")
    if _dev is not None and _dev.status == FAIL:
        _single = _by_rule.get("single_holder")
        _bundle = _by_rule.get("bundle_still_held")
        if (holders_n is not None and holders_n >= 1000
                and liq_used is not None and liq_used >= 50000
                and age_h is not None and age_h >= 24
                and rc_ex is not None and rc_ex <= 30
                and (_single is None or _single.status != FAIL)
                and (_bundle is None or _bundle.status != FAIL)):
            _dev.status = WARN
            _dev.reason += (
                "; demoted from fail: dev fully exited, token "
                "distributed since (holders, liquidity and age "
                "checks pass; PROPOSAL dev-exit refinement, "
                "overall verdict capped at warn)")
            v.dev_exit_demoted = True

    # Attach the plain-English note for each rule (RULE_NOTES).
    # Unknowns get one extra sentence so the label never reads
    # as careless: it is an open gap with a stated reason, and
    # the reason says what data would close it.
    for r in v.results:
        r.note = RULE_NOTES.get(r.rule, "")
        if r.status == UNKNOWN:
            r.note = (r.note + " This check could not be "
                      "completed for this token, so it counts "
                      "as an open gap, not as a pass. The "
                      "reason states why the data is missing "
                      "and what would resolve it.").strip()

    return v
