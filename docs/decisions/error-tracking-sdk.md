# Decision: error tracking SDKs (spec 09 task 2)

Date: 2026-12-07. Status: default taken, owner may change.

## Backend
`sentry-sdk==2.13.0` is already pinned in `backend/requirements.txt` and `backend/requirements/base.txt`. It is started once from `apps/core/error_tracking.py` (called in `CoreConfig.ready`, so web and Celery workers both get it). The two older init blocks (`config/settings/base.py`, `MonitoringService._init_sentry`) now call this one module.

## Frontend
`@sentry/react` is not in `frontend/package.json` or the lockfile, and this wave cannot run `npm install`, so a lockfile entry could not be produced. Adding it to `package.json` alone would break `npm ci`. Default taken: a small dependency-free client in `frontend/src/lib/error-tracking.ts` that posts the Sentry envelope format (GlitchTip accepts it). It sends error type, scrubbed message and stack, page path, release and environment only. No session replay, breadcrumbs, performance data or source maps.
To switch later: add `@sentry/react` with a lockfile update, call `Sentry.init` in `main.tsx` with `beforeSend` using `scrubText`, and delete the client.

## Switches and defaults
| Name | Where | Default |
| --- | --- | --- |
| `SENTRY_DSN` | backend env | unset = fully off, SDK not imported |
| `SENTRY_TRACES_SAMPLE_RATE` | backend env | 0 |
| `SENTRY_ERROR_SAMPLE_RATE` | backend env | 1 |
| `DJANGO_ENVIRONMENT` | backend env | production |
| `VITE_SENTRY_DSN` | frontend build env | unset = no handlers, no requests |
| `VITE_SENTRY_SAMPLE_RATE` | frontend build env | 1 |
| `GIT_SHA` | build env (optional) | else `git rev-parse` of the checkout |

Release tag: backend uses `apps.core.version.deployed_git_sha()`; frontend uses `GIT_SHA` or the checkout sha at build time.

## Privacy
`send_default_pii` is False. Backend `before_send` drops request body, cookies and query string, redacts auth and cookie headers, any key naming a password, token, email, CV, resume, prompt or body, and email, JWT and bearer patterns in text. Local variables and http breadcrumbs are off. The frontend client never sends user, headers, cookies or bodies.

## Flag
No `FeatureEnabled` row: the DSN env name is the switch. The CSP `connect-src` must allow the GlitchTip host before `VITE_SENTRY_DSN` is set (host is an open owner decision).
