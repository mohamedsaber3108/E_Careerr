# Current architecture (verified from code, 2026-12-05)

## Backend (`backend/apps`, 27 apps)
accounts, analytics, assessment, career, core, emails, employers, events, intelligence, interviews, jobs, legal, matching, monitoring, notifications, outreach, payments, profiles, rashid, resume, salary, scraper, search, skills, users, vectors, verification.

- Django 4.2.16, DRF. Default permission is `IsAuthenticated` (`config/settings/base.py:157`). Default throttles on: Anon, User, Scoped.
- Routes mounted in `config/urls.py` under `/api/v1/<app>/`; admin API in `apps/core/admin_urls.py` (`/api/v1/admin-api/`).
- Settings: `base`, `development`, `production` (DEBUG False), `test` (SQLite in memory), `e2e`.
- Encrypted fields: `django-encrypted-model-fields` used in `emails` and `rashid` models. `FIELD_ENCRYPTION_KEY` defaults to empty and only logs a warning (`base.py:384-389`). With an empty or malformed key, Django fails to import `rashid.models` (seen locally).

## Celery beat (`config/celery.py`, 24 entries)
scrape-all-sources (6h), verify-apply-urls (daily 02:00), expire-old-jobs, send-job-alerts (hourly), weekly digest, reset-email-counters, send-re-engagement, verify-employer-posted-jobs (6h), daily-liveness-check, weekly-reverification, recalculate-all-talent-scores, GDPR export cleanup, execute-due-account-deletions, detect-skill-trends, run-topic-modeling, process-career-page-changes (hourly), compute-esco-embeddings, aggregate-daily-analytics, send-notification-digest, send-weekly-career-digest, check-user-triggers, mark-stale-interview-sessions-abandoned, cleanup-orphaned-voice-interview-audio.

## AI call sites (must move behind the spec 01b gateway)
`intelligence/bedrock_client.py`, `bedrock_plugin.py`, `career_ai.py`, `model_router.py`, `agent.py`, `admin_agent.py`, `service.py`, `crawl4ai_extractor.py`, `tool_registry.py`; `career/career_brain_service.py`, `cover_letter_service.py`, `cv_tailor_service.py`; `rashid/service.py`, `proactive_service.py`; `employers/ranking_service.py`; `emails/tasks.py`; `profiles/services.py`, `serializers.py`; `core/views.py`, `admin_api_views.py`, `engine_health_view.py`; `skills/management/commands/extract_skills_from_jobs.py`. 30 files mention Bedrock. Today there is no single key store: Bedrock uses AWS credentials from the environment.

## Payments
`apps/payments`: Package, Coupon, Order, Payment, Invoice, Refund, ledger. Provider factory `providers/base.py:54` accepts `stripe`, `alexbank`, `alexbank_mock`. The mock refuses to run unless `DEBUG` or env `ALEXBANK_ALLOW_MOCK` is set. There is no startup check. The checkout view reads the provider name from the request body (`views.py:45`). MPGS hosted checkout sits behind `PAYMENTS_ENABLED`.

## Frontend (`frontend/src`)
React 18, Vite 5, TypeScript, Tailwind, shadcn/ui, react-router 7, TanStack Query. JWT access and refresh tokens in `localStorage` (`services/client.ts:6-24`). 61 routes. `AdminDashboard.tsx` is the large admin page, plus `AdminFinance`, `AdminLegal`, `IntelligenceDashboard`.

## CI and deploy
`.github/workflows/ci.yml`; `deploy/` has nginx, gunicorn, daphne, rollback script.

## Baseline (this host, Python 3.12, SQLite test settings)
| Check | Result |
|---|---|
| `tsc --noEmit` | exit 0 |
| `eslint .` | 0 errors, 335 warnings (mostly `no-explicit-any`) |
| `vite build` | ok, 15 s |
| `vitest run` | 211 passed, 32 files |
| `pytest` (all, no coverage) | 2976 passed, 6 skipped, **4 failed** in 89 s |
The 4 failures are in `scraper/extraction_runners/tests_scrapling_runner.py`. Cause: `scrapling` is commented out in `requirements.txt:71` (lxml conflict with docling). CI already deselects them (`.github/workflows/ci.yml:47-55`), so CI is green. Scrapling tier 3 is therefore not available in production (finding F-002).
