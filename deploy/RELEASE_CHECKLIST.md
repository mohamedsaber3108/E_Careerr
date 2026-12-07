# Release checklist (spec 09 task 7, requirement 4.1)

Every phase release follows the same six steps: **backup, migrations, build, smoke, 24 h monitoring, report.**
The owner runs production deploys with the scripts and the step-by-step sheet in this folder (`DEPLOY_RUNBOOK.md`). This file is the gate list: tick every line for the phase, write the time next to it, and keep the filled copy with the phase report in `audit/`.

Rules for every phase:
- Deploy from the merged branch sha, with CI green on that sha (not on an older base).
- Do not use `deploy.sh` as it is: it hides pip, migrate and build errors. Use the numbered steps in `DEPLOY_RUNBOOK.md`.
- New features ship behind a flag that is OFF. Switching one on is a separate, audited step after the smoke checks.
- Payments stay off (`PAYMENTS_ENABLED` unset, `checkout` switch OFF).
- Never put a secret into this file, a ticket or a commit.

## Generic checklist (copy per release)

Release: `____`  Phase: `____`  Sha: `____`  Date: `____`  Operator: `____`

### 1. Before
- [ ] CI is green on the exact sha. Write the run link: `____`
- [ ] `git log origin/main..<sha>` reviewed; no runtime version bump in `package.json` or `requirements.txt` unless planned and noted.
- [ ] Phase report drafted in `audit/PHASE_NN_REPORT.md` with the migration list and the flags it adds.
- [ ] Maintenance window agreed. Staff told.
- [ ] `free -m` and `df -h /` on the server: at least 1 GB available RAM and 10% free disk. Free disk first if not (old `dist` folders).

### 2. Backup
- [ ] Previous sha saved: `git rev-parse HEAD` into `PREV_SHA.txt`.
- [ ] Database dump taken (`pg_dump -Fc`) and its size checked (not zero).
- [ ] Volume snapshot taken (cloud console).
- [ ] Current frontend `dist` folder name written down.
- [ ] Rollback command ready and the previous sha readable.

### 3. Migrations
- [ ] `python manage.py check --deploy` clean.
- [ ] `python manage.py migrate --plan` lists only the migrations in the phase table below. Anything else: stop.
- [ ] `python manage.py migrate --noinput` finished without error.
- [ ] `python manage.py makemigrations --check --dry-run` says "No changes detected".

### 4. Build and start
- [ ] `pip install -r requirements.txt` and `collectstatic` finished without error.
- [ ] Frontend built into a new dated folder (`NODE_OPTIONS=--max-old-space-size=1024 npm run build`), symlink switched only after success.
- [ ] `nginx -t` OK, nginx reloaded.
- [ ] App, websocket, Celery worker and Celery beat restarted; `systemctl status` shows all running.
- [ ] `journalctl` for the app and worker shows no traceback for 2 minutes.

### 5. Smoke (all must pass; the full table is in `DEPLOY_RUNBOOK.md` section 5)
- [ ] Health endpoint 200.
- [ ] Site loads in English and Arabic, no console errors.
- [ ] Candidate login, job list, job detail.
- [ ] Apply goes to the employer or ATS page, never to an aggregator.
- [ ] Staff login asks for the two-step code; `/admin/` opens (a new staff account is enrolled in the same sign-in flow); `/admin/console` redirects to `/admin/`; **System health** page is not red.
- [ ] The phase-specific checks below.
- [ ] If any check fails and cannot be fixed in 15 minutes: roll back (`DEPLOY_RUNBOOK.md` section 6).

### 6. 24 hours of monitoring
- [ ] +1 h: System health panel, Alerts list, app and worker logs.
- [ ] +4 h: same. Synthetic checks passing if enabled (`MONITORING_SYNTHETIC_ENABLED`).
- [ ] +12 h: same. Disk and memory trend (`df -h /`, `free -m`).
- [ ] +24 h: same. First scheduled security summary reviewed if enabled (`MONITORING_SECURITY_SUMMARY_ENABLED`). Every high or critical alert has an owner and a note.
- [ ] Error rate and slow requests compared with the day before.

### 7. Report
- [ ] `audit/PHASE_NN_REPORT.md` updated: what shipped, migrations, tests with real numbers, how to verify, rollback, owner decisions.
- [ ] Release note: sha, time, who, flags switched on (each with a reason), problems and what was done.
- [ ] `audit/PROGRESS.md` updated after the merge.

## Per-phase table

Migration numbers are read from the code on `development` at 7c3a59b. Check them against `migrate --plan` before deploying.

| Phase | What ships | Migrations (all additive) | Flags and env (default OFF unless noted) | Phase-specific smoke checks |
|---|---|---|---|---|
| 00 audit | Docs, discovery, one fix (F-001) | none | none | Health, login |
| 01 admin foundation | Permission gate, custom roles, staff MFA with step-up, approvals, alerts, exports, kill switches, Django admin at `/admin/` (old `/admin/console` redirects there) | accounts 0006, 0007; core 0010 to 0015 | `FIELD_ENCRYPTION_KEY` (required), `MFA_PEPPER` (required), `ADMIN_MFA_REQUIRED` (ON in production), `EXPORT_ROOT` (creatable, not under media), 8 kill switches seeded ON, `checkout` OFF | **Enrol every staff account right after migrate**, step-up on a role change, export refused above the threshold without approval, a switch OFF returns 403 `feature_disabled` |
| 01b AI model and key | One AI gateway, AI Model and API Key screen | intelligence 0002 | Gateway OFF until a Super Admin turns it on | Add key in console, press Test, key never shown again, gateway toggle audited |
| 02 direct apply links | `can_apply_direct`, direct-apply report, posting-presence stage, employer resolver, status mapping, re-verification, metrics | jobs 0017 (more only if the phase adds them) | `VERIFICATION_POSTING_PRESENCE_ENABLED`, `SCRAPER_EMPLOYER_RESOLVER_ENABLED`, `VERIFICATION_REVERIFY_ENABLED` (+ `_STALE_HOURS`, `_BATCH_SIZE`) | Apply button only on jobs with a verified direct link; run `manage.py direct_apply_report` and compare with the baseline; a flag switched on one at a time, 1 hour apart |
| 03 scraping expansion | Connectors, robots gate, JSON-LD, near-duplicate detection, board import | jobs 0018 | Source gate and per-source switches | One source `run_now`, jobs arrive, robots respected, no host above its limit |
| 04 candidate and company admin | Admin screens for candidates and companies | per phase report | per phase report | Open each screen with a role that holds the permission and one that does not |
| 05 Rashid brain | Rashid memory and tools | per phase report | `rashid` switch | One conversation end to end; AI output stays draft until approved |
| 06 job page and easy apply | Job page, easy apply | per phase report | per phase report | Apply flow on one job, Arabic and English |
| 07 pricing, entitlements, payments | Entitlements, pricing admin; payments stay off | per phase report | `PAYMENTS_ENABLED` unset, `checkout` OFF | Plan limits enforced; checkout refused |
| 08 tracking and win-back | Event taxonomy, ingestion, win-back | per phase report | consent-gated events | Event arrives only after consent |
| 09 monitoring, security, voice | Synthetic checks, security summary, system health panel, runbooks, cookie JWT, CI chain | monitoring 0003 (0004 only if added) | `MONITORING_SYNTHETIC_ENABLED`, `MONITORING_SECURITY_SUMMARY_ENABLED` (+ `_HOURS` equal to the beat interval, 6) | System health panel loads; one synthetic run recorded; force one failing check and see ONE alert, not many; summary alert text readable |
| 10 go-live completeness | Gaps found by the final audit | per phase report | per phase report | Full journey per role, Arabic and English, mobile |

"Per phase report" means the numbers do not exist until the phase is built. Fill the row from the phase report's Migrations section before the release.

## Rollback in one line
Repoint the frontend symlink to the old `dist`, return the code to `PREV_SHA.txt`, restart the services. Migrations are additive, so the old code runs on the new schema; do not restore the dump unless data was damaged and the owner agrees. Details: `DEPLOY_RUNBOOK.md` section 6.
