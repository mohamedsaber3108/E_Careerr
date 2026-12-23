# E-Career deploy: release 1220

Use this file and `deploy/deploy-1220.sh` only. Live today is release 1219 (`9577e742`).

## What this release contains

Everything below is merged into `development` first and reaches `main` when the 1220 release PR is merged. Nothing
except the colours changes what a visitor sees: every new feature starts OFF.

- Brand colours (FE-05, PR 242): the ink anchor `#092522` and a calm gold replace the old teal and amber. Decision
  record `docs/decisions/0014-brand-colours.md`. This is the only visible change.
- Job trust signals (S14-B1), switch `job_trust_signals`, OFF: "still open, checked N hours ago", repost count, a soft
  warning.
- Daily plan (S14-B2), switch `daily_plan`, OFF: up to 3 jobs a day with reasons and the CV to send.
- Company insight card (S14-B4), switch `company_insight`, OFF: hiring velocity, direct-apply share and our users'
  response rate for a company, on the company page.
- Rashid explains plan limits (S14-B5), switch `rashid_upgrade_moments`, OFF: Rashid names the limit and the plan
  that removes it, never pressures.
- Weekly career digest fix: it could never send before (no template row). The row exists now, Arabic and English.
  The switch `weekly_career_digest` stays OFF. New test command `send_test_career_digest` (below).
- Ads (FT-17, app `apps/ads`): master switch `ads`, OFF. Sponsored cards, admin-controlled per placement, never in a
  CV, an interview or Rashid's chat. Catalogue feature `ad_free` (plans that have it never see ads) seeded ON (same
  as the code default with no row — a plan needs the perk explicitly to be exempt, `ads` itself stays the gate).
- Monthly self-development report (FT-18): switches `monthly_report` and `monthly_report_email`, both OFF. Dashboard
  card and a monthly email (Arabic/English), applications/skills/talent-score/next-steps from Career data only, no
  interview or training data, no AI call. Test command `send_test_monthly_report` (below).
- Rashid living character, spec 11 parts 1 and 2 — every surface below is OFF by default, same as the existing
  `rashid_reactions`/`rashid_cosmetics` switches, nothing visible changes until the owner turns a flag on:
  - 17-state controller, design tokens, a Rive renderer behind a flag (vector fallback is the production default —
    see `docs/decisions/0012-rasheed-runtime.md`), a `/dev` lab page, 15 design docs under `docs/rashid/`.
  - lookAt / pointAt / highlight / present / guide, with RTL mirroring for Arabic.
  - 6 presentation modes on one runtime, an employer outfit and employer-facing notes that always say the decision
    is a person's.
  - A validated `emotion` field on Rashid's reply (WebSocket and REST), paired with `rashid_reactions` (OFF).
  - "What Rashid knows about you" panel and user choices (prefs, consent, mute) — new endpoints under
    `/api/v1/rashid/reactions/prefs/`.
- FT-25 step 2 (Education platform transfer, side track — see `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md`): the
  three Career practice pages (coding, interview, interview voice) are now hidden behind `education_practice_visible`,
  OFF. With the switch off, visiting those routes redirects away; nothing is deleted, the code and data stay. Turn
  it on only once the Education platform (`E_USAMM`) is actually serving an equivalent, or to keep Career's own
  pages live a while longer.
- Decision 0013 (matching engine stays), the triage of the owner-blocked rows, trackers.
- A fix for a flaky websocket test timeout (tests only).

New database objects (all additive): `jobs` 0026, `analytics` 0007 and 0008 (plan lines, monthly report), `payments`
0019-0022 (catalogue rows and OFF switches for all of the above), `emails` 0007 (digest template), `ads` 0001-0002
(new app: placements and the `ads`/`ad_free` seed), `rashid` migrations for the prefs/consent model. The deploy
script stops if the migration plan contains a delete or rename. No package, nginx, port, DNS or security-group
change. No new required environment variable (ads and the monthly report read existing settings only).

## Before you run anything

1. The 1220 release PR is merged into `main` with a MERGE COMMIT (not squash), and the workflow "Frontend dist" is
   green on that `main` commit.
2. You are logged in on the server as `ubuntu`. No `ssh` is needed if the prompt already shows the server.
3. The server has 1.9 GB of memory. Stop the background workers first, so there is room. The deploy starts them
   again by itself:

```bash
sudo systemctl stop celery-usam celery-beat-usam
```

Then check that the available memory is above 500 MB (the script refuses below that):

```bash
free -m
```

## Commands

### 1. Download the checked script, then back up and check

This changes nothing live. It prints the live commit, makes a Postgres dump (and reads it back), a code tarball, a
media tarball and an nginx backup under `/var/backups/usam-YYYYMMDD-HHMM`, downloads the frontend build and checks
its sha256. It refuses to continue if the release is not merged, disk or memory is low, an env name is missing, or a
mock or payment switch is on.

```bash
if git -C /var/www/usam fetch -q origin ecareer/release-1220-v2 && git -C /var/www/usam show FETCH_HEAD:deploy/deploy-1220.sh > /tmp/deploy-1220.sh && echo "376b896e9f6d8a8adc12ef0b8a169839f541a5ae01ce6c970d31c1a0cb4158b9  /tmp/deploy-1220.sh" | sha256sum -c -; then
  bash /tmp/deploy-1220.sh part1
else
  echo "STOP: the deploy file did not download or its sha256 does not match."
fi
```

Expect: `new commit (main): ...`, `release branch tip ... is in main`, `frontend: GitHub build downloaded, sha256 ok` (no
`WARN` line), `PART 1 OK`.

### 2. Deploy

Checks out the merged `main` commit, installs Python packages, checks the migration plan, runs migrations, unpacks the
verified frontend build, runs `collectstatic` and `check --deploy`, reloads nginx, restarts the four services, and
waits until `/health/` shows the new commit. If any step fails, it undoes itself.

```bash
if [ -f /var/backups/usam-deploy-1220.state ]; then
  bash /tmp/deploy-1220.sh part2
else
  echo "STOP: run part 1 first."
fi
```

Expect: `migrate plan: ... none destructive`, `frontend: unpacked the GitHub build (sha256 checked)`,
`services active: ...`, `health git_sha is now ...`, `PART 2 OK`.

### 3. Live checks

```bash
if [ -f /var/backups/usam-deploy-1220.state ]; then
  bash /tmp/deploy-1220.sh part3
else
  echo "STOP: run part 1 first."
fi
```

Expect many `PASS` lines, the live commit before (`9577e7420e65`) and after, and `PART 3 OK. Deploy is done.`

### 4. Quick check from anywhere

```bash
curl -s https://jobs.usamif.com/health/
```

`git_sha` must be the first 12 characters of the merge commit of the 1220 release PR on `main`.

## Rollback

```bash
if [ -f /var/backups/usam-deploy-1220.state ]; then
  bash /tmp/deploy-1220.sh undo
else
  echo "STOP: no deploy state found; nothing to undo."
fi
```

This restores the previous code, Python packages, frontend build, nginx file and services. The new tables, columns and
rows stay because the release is additive and the old code ignores them.

Restore the database only if data is damaged. It overwrites everything written since the backup:

```bash
pg_restore --clean --if-exists -d <database> /var/backups/usam-YYYYMMDD-HHMM/db.dump
```

Replace `<database>` with the database name from the Django settings.

## After the deploy: what to look at

- Colours: open `https://jobs.usamif.com` in light, dark and night. The change is small: a slightly deeper dark green
  anchor and a calmer gold. To go back, revert PR 242 (a new release).
- Job trust signals: turn `job_trust_signals` ON in the admin (Feature flags), open `/jobs`: a card with a verified
  link shows "Still open, checked N hours ago". Turn it OFF again to hide it.
- Daily plan: turn `daily_plan` ON for your own account only (Feature flags, override for one user), open the
  dashboard. It needs a career profile with skills. Do not turn it on for everyone before the privacy wording is
  confirmed.
- Company insight / upgrade moments: turn `company_insight` ON and open any company page; turn `rashid_upgrade_moments`
  ON and reach a plan limit in Rashid's chat. Both read-only, no new writes.
- Ads: turn the master switch `ads` ON in the admin only once placements and creatives are actually set up
  (`apps/ads/models.py` — `AdPlacement`, `AdCreative`); with it OFF nothing changes even if a plan's `ad_free` is
  edited.
- Monthly report: test the email with the command below, then turn `monthly_report` ON for your own account first.
  `monthly_report_email` is the separate switch for the email specifically — the dashboard card can be on without it.
- Rashid living character: everything here stays OFF; `docs/decisions/0012-rasheed-runtime.md` records that the
  production default renderer is the vector fallback (not Rive) until a real artist asset exists — this deploy does
  not change that default. Try the new states on the `/dev` Rashid lab page (staff only) rather than in production
  until the owner is ready to turn a specific surface on.
- FT-25 (practice pages): confirm `education_practice_visible` stays OFF after this deploy (part 3 checks it is not
  ON, but does not check it for you specifically) — leaving it OFF is what actually hides the pages; nothing else
  needs to happen for this item.
- Weekly digest test (one message to you, nobody else). The account must be staff or admin and must have agreed to
  marketing email, otherwise the command says why it did not send:

```bash
cd /var/www/usam/backend && source ../venv/bin/activate && DJANGO_SETTINGS_MODULE=config.settings.production python manage.py send_test_career_digest --to YOUR_ADMIN_EMAIL
```

Replace `YOUR_ADMIN_EMAIL` with your admin address. Check the Arabic and English text, then decide about the switch
`weekly_career_digest`.

- Monthly report test (one message to you, nobody else). The account must be staff or admin:

```bash
cd /var/www/usam/backend && source ../venv/bin/activate && DJANGO_SETTINGS_MODULE=config.settings.production python manage.py send_test_monthly_report --to YOUR_ADMIN_EMAIL
```

Replace `YOUR_ADMIN_EMAIL` with your admin address. Check the Arabic and English text, then decide about
`monthly_report` and `monthly_report_email`.

## What the owner must do by hand (unchanged)

- Rotate `SECRET_KEY` (the server warns it is weak), then restart services.
- Deactivate the old AWS key that was once in `backend/.env` (key id only, no secret in chat).
- Add your e-mail to the on-call contacts.
- Set `SES_SNS_TOPIC_ARN` before email campaigns, and `AI_COST_EGP_PER_USD` before using the margin estimates.
- Server size: 1.9 GB is tight. A bigger instance costs money and needs a snapshot first.
