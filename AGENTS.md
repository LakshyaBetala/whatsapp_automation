# AGENTS.md: rules for every coding agent (Codex, Claude Code) on ASVA

Read PROJECT_STATUS.md, ENGINEERING_PLAN.md and CLAUDE.md (architecture and Tally XML facts; its deploy
section is out of date: production is the GCP VM, see deploy/GCP_RUNBOOK.md).

## Repository structure

```
app/                FastAPI backend
  routers/          thin HTTP layer (tally.py = connector contract, mobile.py = owner app + voice, team.py = salesman)
  services/         business logic (whatsapp.py, bot.py, orders.py, billing.py, plans.py, ...)
  jobs/             scheduled jobs (reminder sweep, EOD digest, ...); scheduler.py runs them in-process
  static/           logo, favicons
tally_agent/        Windows connector next to Tally (reads Tally XML on :9000, posts to /tally/*)
desktop/            Electron owner app (npm start / npm run dist)
android/            TWA apps: flavors owner (/m) and sales (/s); signing key outside git
wa_service/         Node WhatsApp transport (OpenWA)
migrations/         SQL, applied by hand in order
deploy/             GCP runbook and scripts (remote.env is secret and git-ignored)
docs/               plans, audits, live-snapshot-2026-12-22/
test_*.py, tests/   pytest
```

## Setup and build

```
python -m venv .venv; .venv/Scripts/python -m pip install -r requirements.txt
copy .env.example .env            # fill in locally; never commit
.venv/Scripts/python -m uvicorn app.main:app --reload      # http://localhost:8000/docs (boots without credentials)
cd desktop && npm install && npm start
cd android && gradle assembleOwnerRelease assembleSalesRelease   # JDK 17, needs ../../asva-android-keys
```

## Tests (must pass before every commit)

```
.venv/Scripts/python -m pytest -q -p no:cacheprovider test_*.py tests
```
Baseline 22 Dec: 1,861 passed, 2 skipped. A fix adds one test that fails without it.

## Coding conventions

- Routers thin, logic in services. Every Supabase query filters by `business_id` (service key bypasses RLS).
- Enums in app/models.py mirror Postgres enums; change both. Tally connector contract: change both sides.
- No module-import-time code that needs live credentials (the app must boot with none).
- User-facing copy: plain English, no em or en dashes, no emoji, no uppercase eyebrows/labels.
- Smallest complete change; comment only the why.

## Security rules

- Never commit or print: `.env`, `deploy/remote.env`, Supabase/Gemini/Meta/Google keys, tokens (redact
  `token=`), `*.jks`, `keystore.properties`, customer data, shop logs (`logs/`).
- Never read production shop data except aggregate/schema checks; shop voice logs only to debug that shop.
- Tests and agents never send real WhatsApp messages or mails.
- Do not touch real shops' Tally data; tests use fakes.

## Deploying and production (owner approval required every time)

- No deploy, migration or app publish without the owner's explicit yes for that action.
- Until ENGINEERING_PLAN A1/A5 are done: copy single files with a dated backup on the server, then
  `systemctl restart asva-backend` only; never `deploy/push_release.sh`.
- Migrations: psql with SUPABASE_DB_URL, then `notify pgrst, 'reload schema'`; record which are applied in
  PROJECT_STATUS.md.

## Branching and pull requests

- **`main` is the one branch** (22 Dec 2026: order-desk, phone-first, voice-asva-routes, the Codex PRs and the
  handover work are all merged into it). `order-desk` is kept equal to `main` only so older branches still
  resolve; do not open PRs into it.
- Work on `feature/<topic>` or `fix/<topic>` from `main`, PR back into `main`. CI (`.github/workflows/tests.yml`)
  runs pytest on pushes and PRs to `main`. A push to `main` does NOT deploy anything.
- No force pushes, no rewriting shared history, no merging your own PR without a second agent's review for
  changes in routers/tally.py, services/whatsapp.py, services/plans.py or migrations.
- PR description: what changed, tests run (counts), whether a migration or deploy is needed.
- Note: phone-first's own salesman router and migration 072_salesmen.sql were intentionally NOT merged
  (the Team app /s with migrations 073-076 replaces them).
