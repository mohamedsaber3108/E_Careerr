# E-Career deploy: release 1217

Use this file and `deploy/deploy-1217.sh` only. Release 1216 was never deployed; 1217 contains all of it. Do not run the 1216 script.

## What this release contains

Verified, merged into `development`, with green required CI:

- Spec 11 tasks 1-3: Rashid baseline, emotion vocabulary, reaction tables and admin (rules seeded OFF).
- Spec 13 task 1: model price list and activation guard.
- Spec 13 task 2: prompt-cache token accounting (switch OFF).
- Spec 13 task 3: AI cost centre, daily cost table, estimated margin per plan.
- Spec 13 task 4: plan and user-daily budgets, cheaper-answer degrade, AR/EN limit notes.
- Spec 13 task 5 (PR 212): provider batch path for non-urgent AI work. Switch `ai_batch_jobs` seeded OFF.
- Spec 13 task 6 (PR 214): cost-lever panel, per-user semantic answer cache, auto route to the cheapest text model, per-task max tokens. Switches `ai_semantic_cache` and `ai_auto_route` seeded OFF.
- Spec 14 Part A: dedup fix, watch-only plan limits, archived root docs, frontend smoke tests, one matching interface.
- Research docs and the Rasheed reference/add-on.

Not built yet: spec 13 tasks 7-9, spec 11 tasks 4-21, spec 12, spec 14 Part B, 27 matrix rows. See `PROGRESS.md`.

New database tables (additive only): AI batch jobs, semantic cache entries and hits. No table is removed or renamed. The deploy script stops if the migration plan contains a delete or rename.

Live today: `0336805` (from the owner handover; the agent does not contact the server). After this release the live commit is the merge commit of the 1217 release PR.

## Before you run anything

1. Check that the 1217 release PR is merged into `main` (the agent tells you the PR number and the full commit). Do not deploy from a branch that has not passed CI.
2. You need your normal SSH access to `usam-backend` as `ubuntu`.
3. No new ports, DNS records, security-group rules, nginx changes or package changes are needed.
4. Existing required env names in `/var/www/usam/backend/.env`: `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`, `FIELD_ENCRYPTION_KEY`. The semantic cache encrypts with `FIELD_ENCRYPTION_KEY`; never change that key.
5. The script adds these defaults only if they are missing:
   - `AI_DEGRADE_MAX_TOKENS=256`
   - `AI_COST_EGP_PER_USD=0` (0 means the margin page shows "Unknown" for EGP plans; set the real rate when you know it)
6. Optional: `SES_SNS_TOPIC_ARN` before any SES email campaign. Voice stays OFF. Payments stay OFF. Plan limits stay OFF. Prompt caching, batch AI, the semantic cache, auto route and the weekly digest stay OFF.

## Commands

### 1. SSH to the server

```bash
ssh ubuntu@jobs.usamif.com
```

### 2. Download the checked script, then back up and check

This changes nothing live. It makes a Postgres dump, a code tarball, a media tarball and an nginx backup under `/var/backups/usam-YYYYMMDD-HHMM`, and refuses to continue if the release is not merged, the disk is low, an env name is missing, or a mock/payment switch is on.

```bash
if git -C /var/www/usam fetch -q origin ecareer/release-1217 && git -C /var/www/usam show FETCH_HEAD:deploy/deploy-1217.sh > /tmp/deploy-1217.sh && echo "ab6a4d7b289011696a1e9d70aec8dd2883eafe2fc9f3026b4d33e2cb0536a39a  /tmp/deploy-1217.sh" | sha256sum -c -; then
  bash /tmp/deploy-1217.sh part1
else
  echo "STOP: the deploy file did not download or its sha256 does not match."
fi
```

### 3. Deploy

This checks out the merged `main` commit, installs Python packages, checks the migration plan, runs migrations, builds the frontend, runs `collectstatic` and `check --deploy`, reloads nginx and restarts `usam`, `daphne-usam`, `celery-usam` and `celery-beat-usam`. If a step fails, it undoes itself.

```bash
if [ -f /var/backups/usam-deploy-1217.state ]; then
  bash /tmp/deploy-1217.sh part2
else
  echo "STOP: run part 1 first."
fi
```

### 4. Live checks

This runs the HTTP checks, confirms `/health/` reports the deployed commit, prints the feature-flag states, and fails if any of the three new cost levers is ON.

```bash
if [ -f /var/backups/usam-deploy-1217.state ]; then
  bash /tmp/deploy-1217.sh part3
else
  echo "STOP: run part 1 first."
fi
```

### 5. Quick check from anywhere

```bash
curl -s https://jobs.usamif.com/health/
```

`git_sha` must be the merge commit of the 1217 release PR.

## Rollback

```bash
if [ -f /var/backups/usam-deploy-1217.state ]; then
  bash /tmp/deploy-1217.sh undo
else
  echo "STOP: no deploy state found; nothing to undo."
fi
```

This restores the previous code, Python packages, frontend build, nginx file and services. The new database tables stay because the release is additive and the old code ignores them. The backup directory and the database dump path are printed at the end of part 1 and stored in `/var/backups/usam-deploy-1217.state`.

Restore the database only if data is damaged. It overwrites everything written since the backup:

```bash
pg_restore --clean --if-exists -d <database> /var/backups/usam-YYYYMMDD-HHMM/db.dump
```

Replace `<database>` with the database name from the Django settings. The deploy script prints the dump path; it never prints the database password.

## After the deploy: turning the new levers on (optional, one at a time)

All three start OFF. Turn one on in the admin page "AI Model & API Key", section "Cost levers", with a reason. Watch the cost centre for a day before the next one. Switching a lever OFF takes effect at once.

- `ai_batch_jobs`: sends job summaries to the provider batch path. Needs a provider that supports batches.
- `ai_semantic_cache`: per-user answer cache for long prompts. Answers are encrypted and expire after 7 days.
- `ai_auto_route`: sends chat, reasoning and fast tasks to the cheapest priced text route.

## What the owner must do by hand

- Rotate `SECRET_KEY`, then restart services and reboot the server.
- Deactivate the old AWS key that was once in `backend/.env` (key id only, no secret in chat).
- Set `SES_SNS_TOPIC_ARN` before email campaigns.
- Set `AI_COST_EGP_PER_USD` before using the margin estimates for EGP plans.
- Review hard-stop AI budgets: model routes that used to cost 0 now count real money.
- Approve prices before turning on `entitlements_enforced`; use `entitlements_shadow` first.
- Send one test weekly digest and one job alert in Arabic and English before enabling those sends.
- Confirm the 4 Bedrock model prices in the admin price list.
- Free disk space on the server (it was about 85% full).
