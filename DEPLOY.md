# E-Career deploy: release 1216

## What this release contains

Verified, merged into `development`, with green required CI:

- Spec 11 tasks 1-3: Rashid baseline, emotion vocabulary, reaction tables and admin (rules seeded OFF).
- Spec 13 task 1: model price list and activation guard.
- Spec 13 task 2: prompt-cache token accounting (switch OFF).
- Spec 13 task 3: AI cost centre, daily cost table, estimated margin per plan.
- Spec 13 task 4: plan and user-daily budgets, cheaper-answer degrade, AR/EN limit notes.
- Spec 14 Part A: dedup fix, watch-only plan limits, archived root docs, frontend smoke tests, one matching interface.
- Research docs and the Rasheed reference/add-on.

Not in this release: spec 13 task 5 (batch AI), PR #212. Its backend CI is red on two checks (Arabic admin label and privacy-text registry). Fix those first, then release it separately. Spec 11 tasks 4-21, spec 12, spec 13 tasks 6-9 and spec 14 Part B are not built.

Live today: `0336805`. Current `main`: `65b7feb` (release 1215). After this release, the live commit will be the merge commit of release PR #213.

## Before you run anything

1. Merge release PR #213 into `main`. Do not deploy from a branch that has not passed CI.
2. You need your normal SSH access to `usam-backend` as `ubuntu`.
3. No new ports, DNS records, security-group rules, nginx changes or package changes are needed.
4. Existing required env names in `/var/www/usam/backend/.env`: `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`, `FIELD_ENCRYPTION_KEY`.
5. The script adds these defaults only if they are missing:
   - `AI_DEGRADE_MAX_TOKENS=256`
   - `AI_COST_EGP_PER_USD=0` (0 means the margin page shows "Unknown" for EGP plans; set the real rate when you know it)
6. Optional: `SES_SNS_TOPIC_ARN` before any SES email campaign. Voice stays OFF. Payments stay OFF. Plan limits stay OFF. Prompt caching and the weekly digest stay OFF.

## Commands

### 1. SSH to the server

```bash
ssh ubuntu@jobs.usamif.com
```

### 2. Download the checked script, then back up and check

This changes nothing live. It makes a Postgres dump, a code tarball, a media tarball and an nginx backup under `/var/backups/usam-YYYYMMDD-HHMM`, and refuses to continue if the release is not merged, the disk is low, an env name is missing, or a mock/payment switch is on.

```bash
if git -C /var/www/usam fetch -q origin ecareer/release-1216 && git -C /var/www/usam show FETCH_HEAD:deploy/deploy-1216.sh > /tmp/deploy-1216.sh && echo "826cb841273a5f8e74f27735b009569ac28321c60ca799e5fcd0e0944112f7ff  /tmp/deploy-1216.sh" | sha256sum -c -; then
  bash /tmp/deploy-1216.sh part1
else
  echo "STOP: the deploy file did not download or its sha256 does not match."
fi
```

### 3. Deploy

This checks out the merged `main` commit, installs Python packages, checks the migration plan, runs migrations, builds the frontend, runs `collectstatic` and `check --deploy`, reloads nginx and restarts `usam`, `daphne-usam`, `celery-usam` and `celery-beat-usam`. If a step fails, it undoes itself.

```bash
if [ -f /var/backups/usam-deploy-1216.state ]; then
  bash /tmp/deploy-1216.sh part2
else
  echo "STOP: run part 1 first."
fi
```

### 4. Live checks

This runs the HTTP checks, confirms `/health/` reports the deployed commit, and prints the feature-flag states.

```bash
if [ -f /var/backups/usam-deploy-1216.state ]; then
  bash /tmp/deploy-1216.sh part3
else
  echo "STOP: run part 1 first."
fi
```

### 5. Quick check from anywhere

```bash
curl -s https://jobs.usamif.com/health/
```

`git_sha` must be the merge commit of PR #213.

## Rollback

```bash
if [ -f /var/backups/usam-deploy-1216.state ]; then
  bash /tmp/deploy-1216.sh undo
else
  echo "STOP: no deploy state found; nothing to undo."
fi
```

This restores the previous code, Python packages, frontend build, nginx file and services. The new database tables stay because the release is additive and the old code ignores them. The backup directory and the database dump path are printed at the end of part 1 and stored in `/var/backups/usam-deploy-1216.state`.

Restore the database only if data is damaged. It overwrites everything written since the backup:

```bash
pg_restore --clean --if-exists -d <database> /var/backups/usam-YYYYMMDD-HHMM/db.dump
```

Replace `<database>` with the database name from the Django settings. The deploy script prints the dump path; it never prints the database password.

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