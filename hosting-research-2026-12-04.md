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

## Round 2: no-card alternatives (2026-12-04, after Render card wall)

Render signup hit an "Add Card" wall ($1 temporary authorization) despite the
free docs. The user has no card, so Render is out. Candidates re-verified live
from official docs on 2026-12-04:

### Railway (NEW CHOSEN)
- Official docs fetched live 2026-12-04: https://docs.railway.com/pricing/free-plan
- Free plan: $0, no credit card, $5 of resource usage each month (docs page;
  several Nov 2026 reviews say $1/month after trial, conflicting with the docs
  page. Either way the trial covers the hackathon window).
- New accounts: 30-day Trial, one-time $5 grant, no card, services do NOT sleep
  during trial, 1 GB RAM, 5 services per project. Submission deadline 16 Dec and
  winners 22 Dec 2026 both fit inside one trial.
- Free plan after trial: services sleep after 5 to 10 minutes without outbound
  traffic, wake on next request; 0.5 GB RAM, 1 vCPU, 1 volume 0.5 GB (SQLite can
  persist on the volume), *.up.railway.app domain. $5 covers 500 MB RAM around
  the clock per the docs table; our server footprint is far smaller.
- Zero refactor: runs web/server.py as-is from the GitHub repo (Nixpacks detects
  Python; start command HOST=0.0.0.0 python3 web/server.py).
- Risks: (a) Trial verification depends on GitHub account age/activity; a
  Limited Trial restricts outbound network access, which would break our
  GeckoTerminal/RugCheck/RPC calls. The Fertamax GitHub account is years old
  with recent activity, so Full Trial is likely but not guaranteed.
  (b) One Oct 2026 review said new signups were paused after Railway's
  21 Oct 2026 env-var security incident; the live docs page (2026-12-04) still
  describes signup via Login, so pause status is unverified until attempted.
  (c) Do not store the CoinGecko key on Railway given that incident; keyless
  mode is fine.
- Verdict: best no-card path. Signup is a user step (GitHub login at railway.com).

### Vercel Hobby (runner-up, needs refactor)
- Hobby: $0, no credit card (multiple 2026 sources citing vercel.com docs),
  signup via GitHub. Official limits page fetched live 2026-12-04
  (https://vercel.com/docs/functions/limitations): Hobby max duration 300s
  default and maximum, memory 2 GB. Python runtime official docs
  (https://vercel.com/docs/functions/runtimes/python, updated 2026-08-12):
  ASGI/WSGI entrypoint (app variable) or legacy /api directory handlers.
- Refactor needed: our single Handler(BaseHTTPRequestHandler) in web/server.py
  routes all GET paths. Move to one api/index.py handler (or WSGI app) importing
  the tailscout package, vercel.json rewrites for /api/*. SQLite must move to
  /tmp (only writable path); per-instance ephemeral, seed-on-boot already
  implemented. In-memory caches become per-instance. Add CORS headers if the
  frontend stays on Cloudflare Pages, or serve frontend from the same Vercel
  project. Estimated effort: 1 to 2 hours including tests.
- Cold starts a few seconds; check duration 5 to 8s fits easily in 300s.
- Hobby terms: personal/non-commercial use only. A hackathon demo is arguably
  non-commercial, but prize money is a gray area.
- Verdict: permanent free and solid, but refactor + terms gray area put it
  behind Railway.

### Hugging Face Spaces (rejected for this user)
- Official Spaces overview (fetched via search 2026-12-04): "Static Spaces are
  free for everyone. Gradio and Docker Spaces run on compute and require a paid
  plan to create: PRO for personal accounts... Free personal accounts in good
  standing can still host up to 2 Gradio Spaces running on ZeroGPU."
- ZeroGPU free hosting requires a verified email and account older than 30 days.
  A brand-new HF account would be prompted for PRO ($9/month). The user has no
  HF account, so this path is blocked for at least 30 days.
- Gradio is FastAPI-based and can mount custom JSON routes with CORS, so the
  tech fit exists, but the account-age gate kills it now.
- Verdict: rejected.

### Cloudflare Workers Python (rejected)
- Python Workers went GA in Sep 2026 (Pyodide/WebAssembly, FastAPI/Flask via
  adapters). But Pyodide has no raw sockets: our clients use urllib.request
  (coingecko_client, rugcheck_client, pumpfun_client, etc.), which would need a
  rewrite to the JS fetch FFI. Threading is non-functional in the Wasm VM (our
  server uses a DB lock and ThreadingHTTPServer; the Workers model replaces the
  server anyway). sqlite3 would be in-memory only.
- Verdict: feasible only with a significant HTTP-layer rewrite. Not worth it
  while Railway needs zero changes.

### Deno Deploy / Netlify Functions (rejected)
- Neither offers a Python runtime (JS/TS, plus Go on Netlify). Would require a
  full rewrite of the 20-rule engine. Rejected.

### Cloudflare Tunnel from our VM (emergency fallback only)
- cloudflared is not installed on the VM; a quick tunnel
  (trycloudflare.com) needs no account and no card, but the URL is random and
  changes on every restart. Past VM replacements killed systemd units, which
  would silently change the public URL and break the frontend config.
- A named tunnel needs a domain on the user's Cloudflare account; the only
  domain is blipscan.xyz, and pointing a Verdict subdomain at it would publicly
  link BLIP and Verdict, which the user does not want.
- Verdict: last-resort fallback for a judging-day emergency, not a plan.

## References

1. Render free docs (official, verified 2026-12-04): https://render.com/docs/free
2. Fly.io free plan docs (official, verified 2026-12-04): https://docs.fly.io/about/free-plan
3. Railway free plan docs (official): https://docs.railway.com/pricing/free-plan
4. Render free-tier comparison (vendor article): https://render.com/articles/platforms-with-a-real-free-tier-for-developers-in-2026
5. State of Free Hosting 2026 (secondary, verified Sep-Dec 2026): https://snapdeploy.dev/state-of-free-hosting
6. HF Docker Spaces PRO requirement note (public repo, 2026-09-17): https://github.com/andrewbaysidemp-hash/digit-detection-api/commit/608b230d2897a55a72067808b868546bc3a29993
7. Railway Free Plan docs (official, fetched live 2026-12-04): https://docs.railway.com/pricing/free-plan
8. Vercel Python runtime docs (official, updated 2026-08-12): https://vercel.com/docs/functions/runtimes/python
9. Vercel Functions limits (official, updated 2026-08-24): https://vercel.com/docs/functions/limitations
10. HF Spaces overview (official): https://huggingface.co/docs/hub/main/en/spaces-overview
11. Cloudflare Python Workers GA (blog + notes, Sep-Dec 2026): http://blog.cloudflare.com/python-workers?ref=dailydev%2F
