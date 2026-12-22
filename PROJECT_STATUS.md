# ASVA: project status (22 Dec 2026)

## What it is

ASVA collects money for Indian wholesale shops that use TallyPrime. A connector on the shop PC sends Tally data
(bills, receipts, outstanding) to the ASVA server, which sends customers WhatsApp bills and payment reminders,
gives the owner a daily summary, and runs an owner phone app, a salesman app and a Windows desktop app.
Tally Voice (separate private repo `LakshyaBetala/tally-voice`) is the voice add-on and uses this server for
AI relay, voice passes, logs and voice-command quotas.

## Architecture

```
Shop PC: tally_agent/ (connector, reads Tally XML :9000) ──HTTP──> app/routers/tally.py (/tally/import, /tally/sync)
         desktop/ (Electron app, owner dashboard)        ──HTTP──> app/ (FastAPI, one uvicorn worker, APScheduler inside)
Phone:   /m owner app, /s salesman app (web + Android TWA apps in android/)       │
                                                                                   ├─ Supabase Postgres (service key; every
Tally Voice PCs ── voice relay / voice pass / logs ──> app/routers/mobile.py       │   query must filter business_id)
                                                                                   ├─ WhatsApp: wa_service/ (OpenWA) or
Cloudflare (app.tryasva.com) -> GCP VM "asva-vps", systemd unit asva-backend       │   Meta Cloud API (cloud_api.py)
                                                                                   └─ Gemini (OCR, voice, order AI)
```
Website: separate repo `LakshyaBetala/asva_website` (static, Vercel).
Routers in `app/routers/` stay thin; logic in `app/services/`. Read CLAUDE.md for the hard-won Tally XML facts.

## Completed and live

- Tally sync (import + daily sync, FIFO receipts), WhatsApp bills and reminders, owner summary, bot commands.
- Plans, quotas and add-ons (migrations 066, 067, 075); voice commands a month + refills.
- Owner phone app `/m`; salesman app `/s` with owner-set permissions (dues, collect, bills, rates; migration 076).
- Android apps (Trusted Web Activity): `ASVA.apk` (owner) and `ASVA-Sales.apk` (salesman), served at
  `/download/...`; `/.well-known/assetlinks.json` live; tested full-screen on an emulator (21 Dec).
- Voice for Tally Voice: relay, voice pass (15 min tokens, cut off when unpaid/removed/out of commands).
- Team bills (073, 074), email reminders (072).

## Partially completed

- **Uncommitted work-in-progress** (now on branch `handover/2026-12-22`, commit c3ad7fe, unreviewed):
  order desk, phone bills, rate book, trade vocabulary, voice routes, billing service, migrations 069-071.
- **Production = main dc0275c (deployed 22 Dec 2026, 07:47 server time).** The 8 live-only files were older
  than main, so main replaced them; the old copies stay in `docs/live-snapshot-2026-12-22/` and in the VM backup
  `~/asva-backup-20261222-074729.tgz`.
- New price lists are on the live server but sold only after mail (Amazon SES) is set up.
- `phone-first` branch (self sign-up in WhatsApp, phone WhatsApp linking, redesign): 5 local commits, now pushed;
  51 files behind `order-desk`, not ported.
- Website: 5 commits of new prices not on the live site (pushed to `handover/2026-12-22` there, not to `main`).

## Known bugs and limitations

- `migrations/068_order_desk.sql` was edited after being applied on production; production has the old version.
- Migrations 068-076 are all applied on production (070 and 071 on 22 Dec).
- CLAUDE.md says deploy = Railway / local laptop: out of date. Production is the GCP VM (deploy/GCP_RUNBOOK.md).
- Cloudflare caches `/logo.png` for 4 h, so logo changes show late.
- Google Cloud free trial ends about 18 Jan 2027; if billing is not upgraded by ~10 Jan, the VM stops.
- Android signing key lives only on the owner's laptop (`C:\Users\laksh\asva-android-keys`, outside git); if lost,
  the apps can never be updated. Play Store listing needs the owner's developer account.
- pyflakes: 41 findings (unused imports, duplicate defs in tally_agent/tally_xml.py), no undefined names.

## Deployment status

- Production: `server-asva@asva-vps:/home/server-asva/asva`, `systemctl restart asva-backend`, behind Cloudflare.
- 22 Dec 2026: deployed a `git archive` of main dc0275c (app, tally_agent, migrations, requirements.txt),
  backup first, health check with automatic rollback. Health OK after 4 s; /m, /s, both APKs, assetlinks 200.
- Deploy from a `git archive` of a pushed commit, never from a working tree. `deploy/push_release.sh` zips the
  working tree: do not use it.
- Migrations are run by hand (psql with SUPABASE_DB_URL), then `notify pgrst, 'reload schema'`.

## Testing status (22 Dec 2026, tree of `handover/2026-12-22`)

| Check | Result |
|---|---|
| `pytest test_*.py tests` | 1,861 passed, 2 skipped, 3 warnings |
| `compileall app tally_agent` | OK |
| pyflakes | 41 findings, none undefined names |
| Android build | built 21 Dec (Gradle 8.14.3, JDK 17); not rebuilt today |
| Desktop (Electron) build | not run today |
