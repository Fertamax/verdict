# Hosting research: live Verdict backend (2026-12-04)

Goal: host `web/server.py` (Python stdlib, keyless) so public checks are real-time.
Constraints: no credit card, no money spent, long-running HTTP server, GitHub deploy.

## Gaps

- G1: Which free hosts run a long-lived Python process without a credit card?
- G2: Sleep behavior and wake time (judges must not wait minutes).
- G3: Outbound internet to GeckoTerminal, RugCheck, Solana RPC, pumpdata.
- G4: SQLite history persistence.
- G5: Signup path (existing GitHub account enough, or new account needed).

## Candidates (verified 2026-12-04)

### Render (CHOSEN)
- Official docs fetched live: https://render.com/docs/free (200, "Deploy for Free").
- Free web services: Python supported, no credit card for free instances (suspends instead of billing without a payment method).
- Spins down after 15 min idle; wakes in about one minute with a loading page.
- 750 free instance hours per workspace per month; spun-down time does not consume hours.
- Ephemeral filesystem: local SQLite history is lost on spin-down and redeploy. Accepted: history becomes per-wake session data; checks themselves stay live.
- GitHub deploy supported (Blueprint via render.yaml, or manual web service).
- Verdict: best fit. Config added to repo: render.yaml + Procfile, health check /api/health.
- Blocked on: Render account signup (user step, GitHub OAuth).

### Railway (runner-up)
- Official docs: https://docs.railway.com/pricing/free-plan
- Free plan $0, no credit card, $5 usage/month per docs page (some reviews say $1/month after trial; conflicting, unverified which applies to new accounts).
- Services sleep after 5 to 10 minutes idle. 0.5 GB RAM, 1 volume 0.5 GB (SQLite could persist).
- Trial verification depends on GitHub account age/activity; limited trial restricts outbound network.
- Verdict: viable backup; credit math unclear, sleep faster than Render.

### Koyeb (rejected)
- Older sources said no card; two 2026 sources (checked Sep-Nov 2026) say a card is now required with a $29 pre-authorization hold.
- Verdict: violates no-card constraint. Do not use unless card policy changes.

### Fly.io (rejected)
- Official docs: https://docs.fly.io/about/free-plan (updated 2026-11-22).
- No card: one-time $1 credit, expires in 7 days. Card unlocks $5/month.
- Verdict: not a permanent free host without a card.

### Hugging Face Spaces (rejected)
- Docker Spaces on free cpu-basic now require PRO subscription (402 Payment Required, noted 2026-09-17 in a public repo). Only static Spaces are free.
- Verdict: cannot run our server free.

### PythonAnywhere (rejected)
- Free Beginner: 1 web app, no card, always-on. But WSGI only (our server is http.server, would need an adapter) and outbound internet is allowlist-only, so GeckoTerminal/RugCheck/RPC calls likely blocked.
- Verdict: poor fit for an API-calling backend.

### Glitch, Replit (rejected)
- Glitch shut down hosting (2025). Replit free deployments are limited and sleep aggressively; not verified further because Render already fits.

## Local spike (verified live 2026-12-04)

- `HOST=0.0.0.0 PORT=8799 python3 web/server.py` started clean.
- GET /api/health returned {"ok": true, "service": "verdict-web"}.
- GET /api/check for BONK returned a live 20-rule verdict (11 pass, 2 warn, 3 fail, 4 unknown) with no API key.
- server.py already reads PORT and HOST from env (line 530-531). No code change needed.

## What remains (user step)

Render signup needs the user's own account (GitHub OAuth). Exact phone steps are in the parent report. After signup, deploy from the Fertamax/verdict repo using render.yaml, then the parent wires verdict-watch.pages.dev to the live API and removes the demo banner only after live verification.

## Free-tier mitigations (built 2026-12-04)

1. **History reset**: on boot, `web/server.py` seeds an empty checks
   table from `sample_output/web_2026-12-04/history.json` (real
   2026-12-04 live-run checks), labeled `source="seed"`. Covered by
   `tests/test_server.py`; smoke-tested end to end (fresh DB boots
   with QEPE, q/acc, PQC, QI, BB84, groyper, Bonk rows).
2. **Sleep**: the Check panel shows "Server is waking up, first check
   can take a minute." when a check fetch runs past 5 seconds.
   Keep-alive: an external ping to `/api/health` every 10 minutes
   keeps the service awake inside the 750 free hours per month.
   Documented only for now; the parent enables the ping after
   deploy, once the URL exists. No cron points at a URL that does
   not exist yet.
3. **Keyless vs keyed**: the client reads `COINGECKO_API_KEY` and
   `COINGECKO_PLAN` from the real environment (verified by test;
   `.env` never overrides real env). To run keyed on Render, the
   user pastes those two variables into the Render dashboard
   (service, Environment tab): `COINGECKO_API_KEY` = the Analyst
   key, `COINGECKO_PLAN` = `pro`. The key is never in chat, code,
   or this repo. Until then the hosted service runs keyless on the
   GeckoTerminal public API with the same 20 rules.

## References

1. Render free docs (official, verified 2026-12-04): https://render.com/docs/free
2. Fly.io free plan docs (official, verified 2026-12-04): https://docs.fly.io/about/free-plan
3. Railway free plan docs (official): https://docs.railway.com/pricing/free-plan
4. Render free-tier comparison (vendor article): https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026
5. State of Free Hosting 2026 (secondary, verified Sep-Dec 2026): https://snapdeploy.dev/state-of-free-hosting
6. HF Docker Spaces PRO requirement note (public repo, 2026-09-17): https://github.com/andrewbaysidemp-hash/digit-detection-api/commit/608b230d2897a55a72067808b868546bc3a29993
