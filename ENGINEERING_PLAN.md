# ASVA: engineering plan (from 22 Dec 2026)

P0 = do first, P1 = next two weeks, P2 = later. Each task on its own branch with a PR into `main`.

## P0

### A1. Reconcile production with git (deadline 24 Dec)
- 22 Dec finding: every live-only line is an OLDER version of a line `main` has; production has no fix that
  `main` lacks. Deploying `main` (from `git archive`, not the working tree) closes A1. Schema: 068 and 069 are
  fully applied; 070 and 071 are the only migrations missing.
- Diff the 8 files in `docs/live-snapshot-2026-12-22/` against the branch; merge production-only fixes into the
  branch versions; delete the snapshot folder in the same PR.
- Accept: for every file under app/, tally_agent/, migrations/, the server content equals a commit (line endings
  ignored); full test suite passes.

### A2. Review the work-in-progress commit c3ad7fe (deadline 24 Dec, parallel with A1 except shared files)
- Order desk, phone bills, rate book, trade, voice routes. Decide keep / fix / drop per module.
- Accept: each module has tests that pass; nothing in it sends WhatsApp or mail in tests; every DB query filters
  by business_id; migrations 070/071 reviewed (not applied until the owner says so).

### A3. Google Cloud billing before the trial ends (owner action, deadline 10 Jan 2027)
- Accept: billing account upgraded; VM still running after 18 Jan.

## P1

### A4. Mail (Amazon SES) for the new price lists (deadline 31 Dec)
- Accept: SES domain verified, one test mail to the owner only; then new prices can be sold and the website
  price commits can go to `main` (owner's yes).

### A5. One deploy path (deadline 3 Jan, after A1)
- Replace single-file hot-fixes with a scripted deploy from a git commit: back up, copy, restart, health check.
- Accept: deploy of a tagged commit, `/health` OK, rollback tested once on a copy.

### A6. Android apps: Play Store readiness (deadline 10 Jan)
- Real-phone test of `/m` and `/s` full screen, salesman link flow; store listing assets; owner's developer account.
- Accept: both apps install from Play internal testing on a real phone.

### A7. Port `phone-first` (deadline 15 Jan, after A2)
- Self sign-up in WhatsApp, phone WhatsApp linking, redesign. Branch is 51 files behind.
- Accept: ported onto `order-desk` in small PRs, suite passes, no regressions in /m.

## P2

- A8. WhatsApp integration for Tally Voice shops with controlled access (cut off unpaid shops everywhere, not only voice).
- A9. Update CLAUDE.md deployment section to the GCP VM.
- A10. Clean pyflakes findings in tally_agent/tally_xml.py (duplicate definitions).

## Dependencies

A1 -> A5. A2 -> A7. A4 -> website price release. A3 is the owner's account action.

## Safe in parallel

- A1 and A2 (coordinate on mobile.py, license.py, bot.py, whatsapp.py, tally_agent/*: touched by both).
- A4, A6, A9, A10 are independent of each other and of A1/A2.
