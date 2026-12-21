# E-Career deploy: release 1219

Use this file and `deploy/deploy-1219.sh` only. Release 1219 contains everything in 1216, 1217 and 1218. Skip the 1216, 1217 and 1218 scripts: none of them was deployed and 1219 replaces them.

## What this release contains

All of it is merged into `development`. It reaches `main` when the 1219 release PR is merged.

- Everything listed for 1218 before: spec 13 (AI cost centre, budgets, alerts, owner cockpit), spec 11 tasks 1-4 (Rashid reaction tables and service), spec 14 Part A, AI-11 name masking, SEC-28 secondary arguments.
- Spec 11 task 5 (reactions reach the browser by the event response and the open socket; hook `useRashidReaction`; no screen shows them yet) and task 6 (struggle detection; two rules, inactive). The switch `rashid_reactions` stays OFF.
- Six bug fixes from PR 235: job list crash, CV upload, My applications crash, employer Applicants always empty, Rashid on mobile, accessibility.
- CI changes only (no effect on the site): backend tests in shards, leak-scan marker, frontend build published as a release asset.

New database objects (additive): Rashid reaction and struggle rows (`rashid` 0010, 0011), the two Rashid catalogue features (`payments` 0018), plus the 1218 objects. The deploy script stops if the migration plan contains a delete or rename. No package, nginx, port, DNS or security-group change.

New optional env defaults added only if missing: `AI_DEGRADE_MAX_TOKENS=256`, `AI_COST_EGP_PER_USD=0`.

## How the frontend gets built

GitHub builds the frontend for the exact `main` commit and publishes it as a release asset with a sha256 (workflow "Frontend dist"). Part 1 downloads it and checks the hash. If it is not published yet, part 1 stops with a clear message: wait for the workflow, then run part 1 again. If the build cannot be found at all and the server has 2800 MB of memory plus swap, the script builds on the server instead.

## Before you run anything

1. The 1219 release PR must be merged into `main`, and the workflow "Frontend dist" must be green on that `main` commit.
2. You need your normal SSH access to `usam-backend` as `ubuntu`.
3. Required env names in `/var/www/usam/backend/.env`: `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`, `FIELD_ENCRYPTION_KEY`. Never change `FIELD_ENCRYPTION_KEY`.
4. Voice, payments, plan limits, prompt caching, batch AI, the semantic cache, auto route, Rashid reactions and the weekly digest stay OFF.

## Commands

### 1. SSH to the server

```bash
ssh ubuntu@jobs.usamif.com
```

### 2. Download the checked script, then back up and check

This changes nothing live. It prints the live commit, makes a Postgres dump (and reads it back), a code tarball, a media tarball and an nginx backup under `/var/backups/usam-YYYYMMDD-HHMM`, downloads the frontend build and checks its sha256. It refuses to continue if the release is not merged, disk or memory is low, an env name is missing, or a mock or payment switch is on.

```bash
if git -C /var/www/usam fetch -q origin ecareer/release-1219 && git -C /var/www/usam show FETCH_HEAD:deploy/deploy-1219.sh > /tmp/deploy-1219.sh && echo "5202edad24f196149fe633dbfcbc5d5f8fbd0d889df9a22d486f6cd7867b84db  /tmp/deploy-1219.sh" | sha256sum -c -; then
  bash /tmp/deploy-1219.sh part1
else
  echo "STOP: the deploy file did not download or its sha256 does not match."
fi
```

### 3. Deploy

Checks out the merged `main` commit, installs Python packages, checks the migration plan, runs migrations, unpacks the verified frontend build, runs `collectstatic` and `check --deploy`, reloads nginx, restarts `usam`, `daphne-usam`, `celery-usam`, `celery-beat-usam`, and waits until `/health/` shows the new commit. If any step fails, it undoes itself.

```bash
if [ -f /var/backups/usam-deploy-1219.state ]; then
  bash /tmp/deploy-1219.sh part2
else
  echo "STOP: run part 1 first."
fi
```

### 4. Live checks

Runs the HTTP checks, prints the live commit before and after, prints the feature-flag states, and fails if a cost lever or the Rashid reactions switch is ON.

```bash
if [ -f /var/backups/usam-deploy-1219.state ]; then
  bash /tmp/deploy-1219.sh part3
else
  echo "STOP: run part 1 first."
fi
```

### 5. Quick check from anywhere

```bash
curl -s https://jobs.usamif.com/health/
```

`git_sha` must be the first 12 characters of the merge commit of the 1219 release PR on `main`.

## Rollback

```bash
if [ -f /var/backups/usam-deploy-1219.state ]; then
  bash /tmp/deploy-1219.sh undo
else
  echo "STOP: no deploy state found; nothing to undo."
fi
```

This restores the previous code, Python packages, frontend build, nginx file and services. The new database tables and columns stay because the release is additive and the old code ignores them.

Restore the database only if data is damaged. It overwrites everything written since the backup:

```bash
pg_restore --clean --if-exists -d <database> /var/backups/usam-YYYYMMDD-HHMM/db.dump
```

Replace `<database>` with the database name from the Django settings. The script prints the dump path; it never prints the database password.

## After the deploy

Look first at the admin home: the "Waiting for you" list shows what only you can settle. Cost levers can be turned on one at a time in "AI Model & API Key", section "Cost levers", with a reason; switching one OFF takes effect at once.

Do not turn on `rashid_reactions` yet: no screen shows the reactions. Before you ever turn it on, run once inside a transaction on the production database and expect a one-row answer: `SELECT pg_advisory_xact_lock(9066675961857);`.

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
- Free disk space on the server.
