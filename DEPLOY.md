# E-Career deploy: release 1218

Use this file and `deploy/deploy-1218.sh` only. Releases 1216 and 1217 were never deployed; 1218 contains all of them. Do not run the 1216 or 1217 scripts.

## What this release contains

Verified, merged into `development`, with green required CI and the review judges' accept:

- Spec 11 tasks 1-4: Rashid baseline, emotion vocabulary, reaction tables and admin, and the reaction service (consent, user choices, caps, cooldowns, seasons, A/B). The switch `rashid_reactions` has no row yet and is OFF; all seeded rules are inactive. Nothing reacts until task 5 (delivery) and an admin turn it on.
- Spec 13 tasks 1-9: model price list, prompt-cache accounting, AI cost centre and margin per plan, plan and user-daily budgets, batch AI (`ai_batch_jobs` OFF), cost levers (`ai_semantic_cache`, `ai_auto_route` OFF), spend anomaly and plan-margin alerts with admin thresholds, the owner cockpit on the admin home (today and 30-day tiles and a live "Waiting for you" list), audit tests for every write on the AI page, and `audit/PHASE_13_REPORT.md`.
- Spec 14 Part A: dedup fix, watch-only plan limits, archived root docs, frontend smoke tests, one matching interface.
- Issue 188: AI-11 name masking recall (a fourth token after "بنت", English honorifics).
- Issue 187: SEC-28 secondary tool arguments must be stated by the user after a tainted read.
- Research docs and the Rasheed reference/add-on.

Not built yet: spec 11 tasks 5-21, spec 12, spec 14 Part B, 27 matrix rows. See `PROGRESS.md`.

New database objects (additive): AI batch jobs, semantic cache entries and hits, three alert-threshold columns on the AI gateway config. `intelligence` 0014 changes the cache `embedding` column from JSON to encrypted text; 0013 and 0014 ship together here, so no deployed database has cache rows. No table is removed or renamed. The deploy script stops if the migration plan contains a delete or rename.

New scheduled jobs (Celery beat): `check-ai-cost-alerts` (hourly), `check-ai-margin-alerts` (daily 03:50 UTC), `purge-ai-semantic-cache` (daily 03:10), `poll-ai-batches` (every 10 min, a no-op while batch AI is OFF), `purge-rashid-reaction-log` (daily 03:25).

Live today: `0336805` (from the owner handover; the agent does not contact the server). After this release the live commit is the merge commit of the 1218 release PR.

## Before you run anything

1. Check that the 1218 release PR is merged into `main` (the agent tells you the PR number and the full commit). Do not deploy from a branch that has not passed CI.
2. You need your normal SSH access to `usam-backend` as `ubuntu`.
3. No new ports, DNS records, security-group rules, nginx changes or package changes are needed.
4. Existing required env names in `/var/www/usam/backend/.env`: `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`, `FIELD_ENCRYPTION_KEY`. The semantic cache encrypts with `FIELD_ENCRYPTION_KEY`; never change that key.
5. The script adds these defaults only if they are missing:
   - `AI_DEGRADE_MAX_TOKENS=256`
   - `AI_COST_EGP_PER_USD=0` (0 means the margin shows "Unknown" for EGP plans; set the real rate when you know it)
6. Optional: `SES_SNS_TOPIC_ARN` before any SES email campaign. Voice stays OFF. Payments stay OFF. Plan limits stay OFF. Prompt caching, batch AI, the semantic cache, auto route, Rashid reactions and the weekly digest stay OFF.
7. Add your e-mail to the on-call contacts in the admin (Monitoring, on-call contacts). The new spend and margin alerts are e-mailed only to people on that list.

## Commands

### 1. SSH to the server

```bash
ssh ubuntu@jobs.usamif.com
```

### 2. Download the checked script, then back up and check

This changes nothing live. It makes a Postgres dump, a code tarball, a media tarball and an nginx backup under `/var/backups/usam-YYYYMMDD-HHMM`, and refuses to continue if the release is not merged, the disk is low, an env name is missing, or a mock/payment switch is on.

```bash
if git -C /var/www/usam fetch -q origin ecareer/release-1218 && git -C /var/www/usam show FETCH_HEAD:deploy/deploy-1218.sh > /tmp/deploy-1218.sh && echo "3c7248cc5bcf7665a54d0ddfde55de7123d0f2ff4d8a70f3b220d4ae22937fc8  /tmp/deploy-1218.sh" | sha256sum -c -; then
  bash /tmp/deploy-1218.sh part1
else
  echo "STOP: the deploy file did not download or its sha256 does not match."
fi
```

### 3. Deploy

This checks out the merged `main` commit, installs Python packages, checks the migration plan, runs migrations, builds the frontend, runs `collectstatic` and `check --deploy`, reloads nginx and restarts `usam`, `daphne-usam`, `celery-usam` and `celery-beat-usam`. If a step fails, it undoes itself.

```bash
if [ -f /var/backups/usam-deploy-1218.state ]; then
  bash /tmp/deploy-1218.sh part2
else
  echo "STOP: run part 1 first."
fi
```

### 4. Live checks

This runs the HTTP checks, confirms `/health/` reports the deployed commit, prints the feature-flag states, and fails if any of the three cost levers or the Rashid reactions switch is ON.

```bash
if [ -f /var/backups/usam-deploy-1218.state ]; then
  bash /tmp/deploy-1218.sh part3
else
  echo "STOP: run part 1 first."
fi
```

### 5. Quick check from anywhere

```bash
curl -s https://jobs.usamif.com/health/
```

`git_sha` must be the merge commit of the 1218 release PR.

## Rollback

```bash
if [ -f /var/backups/usam-deploy-1218.state ]; then
  bash /tmp/deploy-1218.sh undo
else
  echo "STOP: no deploy state found; nothing to undo."
fi
```

This restores the previous code, Python packages, frontend build, nginx file and services. The new database tables and columns stay because the release is additive and the old code ignores them. The backup directory and the database dump path are printed at the end of part 1 and stored in `/var/backups/usam-deploy-1218.state`.

Restore the database only if data is damaged. It overwrites everything written since the backup:

```bash
pg_restore --clean --if-exists -d <database> /var/backups/usam-YYYYMMDD-HHMM/db.dump
```

Replace `<database>` with the database name from the Django settings. The deploy script prints the dump path; it never prints the database password.

## After the deploy

Look first at the admin home: the "Waiting for you" list shows what only you can settle (key, dollar rate, on-call contact, payments, plan limits). Then, optionally and one at a time, turn on a cost lever in "AI Model & API Key", section "Cost levers", with a reason. Lowest risk first: prompt caching, then batch for job summaries, then the semantic cache; auto route last because it can change answer quality. Watch the cost centre for a day between steps. Switching a lever OFF takes effect at once.

Do not turn on `rashid_reactions` yet: the screen that shows the reactions (spec 11 task 5) is not built. Before you ever turn it on, run this once inside a transaction on the production database, and expect a one-row answer: `SELECT pg_advisory_xact_lock(9066675961857);` (the service skips the lock and logs `rashid_lock_failed` if it fails; it has never run on a live PostgreSQL).

## What the owner must do by hand

- Rotate `SECRET_KEY`, then restart services and reboot the server.
- Deactivate the old AWS key that was once in `backend/.env` (key id only, no secret in chat).
- Add your e-mail to the on-call contacts (alerts reach you only that way).
- Set `SES_SNS_TOPIC_ARN` before email campaigns.
- Set `AI_COST_EGP_PER_USD` before using the margin estimates for EGP plans.
- Review hard-stop AI budgets: model routes that used to cost 0 now count real money.
- Approve prices before turning on `entitlements_enforced`; use `entitlements_shadow` first.
- Send one test weekly digest and one job alert in Arabic and English before enabling those sends.
- Confirm the 4 Bedrock model prices in the admin price list.
- Free disk space on the server (it was about 85% full).
