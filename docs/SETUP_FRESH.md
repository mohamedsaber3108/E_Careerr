# Set up a fresh staging box

Audit 13. For a new, empty server that must reach "site up, admin can sign in, seeds loaded". Nothing here deletes data or prints a secret. Paths follow `deploy/DEPLOY_RUNBOOK.md` (`/var/www/usam`, venv `/var/www/usam/venv`); confirm them on the box first.

The automated version of steps 4 to 6 is `backend/apps/core/tests_go_live_fresh_environment.py` (marked `slow`). It migrates an empty SQLite file from zero, runs the seeds in the order of step 5, runs them a second time to prove they add nothing, and checks flags, the beat schedule, blocked domains, `go_live_inventory --check`, `/health/` and `/api/v1/core/plans/`.

## 1. Environment names

Put these in the service env file. Never commit values, never paste them into chat or logs.

Required. `preflight_env` and the startup check refuse to start without them (list: `REQUIRED_PRODUCTION_ENV` in `backend/apps/core/startup_checks.py`):

- `SECRET_KEY` (32 characters or more; a development placeholder counts as missing)
- `DATABASE_URL`
- `FIELD_ENCRYPTION_KEY` (a Fernet key)
- `ALLOWED_HOSTS`

Needed for a working staging box (defaults exist but point at localhost or are empty):

- `CORS_ALLOWED_ORIGINS`, `FRONTEND_URL`
- `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `REDIS_HOST` (channel layer), `REDIS_CACHE_URL`
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`
- `ADMIN_URL`, `MFA_ISSUER`, `MFA_PEPPER` (its own key; set once and never change it, or every authenticator breaks)
- `EXPORT_ROOT`, `MEDIA_ROOT`

Must stay off or unset on staging:

- `PAYMENTS_ENABLED` stays false until the owner supplies gateway documents. `MPGS_*` names stay unset.
- Mock switches: `ALEXBANK_ALLOW_MOCK`, `PAYMENTS_USE_MOCK`, `AI_USE_MOCK`, `EMAIL_USE_MOCK`, and any `PAYMENT_PROVIDER`, `AI_PROVIDER` value containing "mock". Production refuses to start with them.
- `ADMIN_MFA_REQUIRED` defaults to true. Leave it.
- `SENTRY_DSN` (backend) and `VITE_SENTRY_DSN` (frontend build) stay unset until the owner names the error-tracking host. Unset means fully off. Optional names: `SENTRY_TRACES_SAMPLE_RATE`, `SENTRY_ERROR_SAMPLE_RATE`, `VITE_SENTRY_SAMPLE_RATE`, `GIT_SHA`. See `docs/decisions/error-tracking-sdk.md`.

Check, then read the result (it prints OK, MISSING or WEAK per name, never values; exit code 1 on MISSING):

```
source /var/www/usam/venv/bin/activate
cd /var/www/usam/backend
python manage.py preflight_env
python manage.py check --deploy
```

## 2. Services

Four systemd units. Unit files are in `deploy/`; copy them as the daphne guide in `docs/deploy/DAPHNE_WEBSOCKET.md` shows.

| Unit | Runs | Port or role |
|---|---|---|
| `usam` | gunicorn, HTTP API | 8000 |
| `daphne-usam` | daphne, `/ws/` websockets | 8001 |
| `celery-usam` | Celery worker | tasks |
| `celery-beat-usam` | Celery beat, `django_celery_beat` DatabaseScheduler | schedule |

Redis and the database must be reachable before you start them. Start them after step 4, not before.

## 3. Code and packages

```
cd /var/www/usam/backend
pip install -r requirements.txt
mkdir -p logs
```

`logs/` must be writable by the service user.

## 4. Database and static files

```
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py makemigrations --check --dry-run
```

Data migrations already create: the `FeatureFlag` rows for the switches code reads (core 0016, all OFF except `native_quick_apply`), and the `BlockedDomain` rows (verification 0003 and 0004). These are not seed commands.

## 5. Seeds, in this order

Run each once on a new box. The order matters: packages before the pricing catalogue (the catalogue links to the packages and legacy plans that exist).

```
python manage.py seed_core
python manage.py seed_role_templates
python manage.py seed_legal
python manage.py seed_packages
python manage.py seed_pricing_catalog
python manage.py seed_resume_templates
python manage.py seed_skills
python manage.py seed_learning_resources
python manage.py seed_approved_ats
python manage.py seed_beat_schedule
```

Do not run on staging or production: `seed_data` (demo accounts and jobs; `--reset` deletes data), `seed_jobs` (fake jobs; `--clear` deletes).

## 6. Start services and first super admin with MFA

1. Start: `sudo systemctl enable --now usam daphne-usam celery-usam celery-beat-usam`, then `systemctl status usam daphne-usam celery-usam celery-beat-usam --no-pager`. If `usam` does not start, `journalctl -u usam -n 50 --no-pager` names the missing guard.
2. Create the first account (it asks for the password on the terminal, nothing goes on the command line):

   ```
   python manage.py createsuperuser
   ```

   It asks for email, first name, last name and password. `is_superuser` gives the `super_admin` role bundle (`apps/core/rbac.py`).
3. Open the admin sign-in on the staging site and sign in. With `ADMIN_MFA_REQUIRED` on, the first response is `mfa_enroll_required`: scan the QR code with an authenticator app, enter the code, and save the recovery codes offline.
4. Sign out, sign in again with a code, and do one step-up action (for example open the Feature flags page and save a flag unchanged) to prove step-up works.
5. Lost authenticator on the server: `python manage.py reset_staff_mfa --email <address> --reason "<why>"`. It signs the user out everywhere and writes an audit event. Run as the app user, on the server only.

## 7. Smoke checks

Replace the host. Each expects HTTP 200.

| Check | URL |
|---|---|
| App up | `https://<host>/health/` |
| Ready (database, cache) | `https://<host>/health/ready/` |
| Public plans | `https://<host>/api/v1/core/plans/` |

On the box:

```
python manage.py go_live_inventory --check
python manage.py legal_readiness
systemctl is-active usam daphne-usam celery-usam celery-beat-usam
```

`legal_readiness` is expected to report open items: seeded policies are DRAFT and not public until an admin approves them in the Legal control plane.

## 8. Which seeds are safe to re-run on production

"Idempotent" means a second run adds no rows (checked by the test above for every command marked yes with the top-level default arguments). "Keeps admin edits" means it does not overwrite a value an admin changed.

| Command | Idempotent | Keeps admin edits | Safe on production | Notes |
|---|---|---|---|---|
| `seed_role_templates` | yes | yes (get_or_create by name) | yes | |
| `seed_legal` | yes | yes for documents: a document with any English version is skipped. `update_or_create` is used for jurisdiction profiles, so edits to those are overwritten | yes, with that caveat | Never pass `--activate-drafts` on production: it publishes unreviewed text. It refuses unless DEBUG or `LEGAL_SEED_ALLOW_ACTIVATE_DRAFTS` is set. |
| `seed_packages` | yes | yes (get_or_create by slug) | not on a new production box until the owner approves prices | Creates active priced packages. Checkout stays off while `PAYMENTS_ENABLED` is false. |
| `seed_pricing_catalog` | yes | yes by default; plans with `admin_edited` are skipped | yes without `--force` | Plans private, prices inactive, promotions inactive. `--force` overwrites rows an admin edited: not safe on production. |
| `seed_resume_templates` | yes | yes (get_or_create) | yes | |
| `seed_skills` | yes | yes (get_or_create by name) | yes | `--from-jobs` reads live jobs; still additive. |
| `seed_learning_resources` | yes | yes (get_or_create) | yes | |
| `seed_approved_ats` | yes | yes (get_or_create) | yes | `--dry-run` shows what would be created. |
| `seed_beat_schedule` | yes (no new rows) | no: it rewrites task, schedule and enabled of the three rows it owns (`scrape-all-sources`, `verify-apply-urls`, `expire-old-jobs`) | yes if nobody changed those three in the admin | Redundant with `config/celery.py`: beat copies that static schedule into the database at start. Pass `--disable` to create them switched off. |
| `seed_core` | yes | yes (get_or_create for flags; rules are looked up by name and never changed) | yes | Fixed: it used a wrong import path and `update_or_create`. Six of its eight flag keys (`ai_interview_voice`, `search_semantic`, `ai_career_brain`, `employer_ai_ranking`, `github_integration`, `rule_engine`) are read by no code; the other two (`notification_center`, `portfolio_analysis`) are read with default ON, which matches the seeded value. Removing the command is an owner decision. Covered by `apps/core/tests_seed_core.py`. |
| `seed_data` | no | no | **never** | Demo data. `--reset` deletes jobs, companies, sources, tags, all feature flags and non-superuser users. |
| `seed_jobs` | no (creates new jobs each run) | n/a | **never** | Fake jobs. `--clear` deletes seeded jobs. |

Other `manage.py` commands that write data but are not seeds (`import_esco`, `import_onet`, `import_companies`, `run_scrapers`, `embed_jobs`, `sync_search`) are operational jobs and are not part of fresh setup.
