# Production settings checklist (spec 10 task 7)

Local and staging checks are marked "code". Steps on the production server are for the owner and are marked "owner". Evidence column cites the file that sets the value today.

| # | Area | Requirement | Where it is set today | Check |
|---|---|---|---|---|
| 1 | HSTS | `SECURE_HSTS_SECONDS=31536000`, include subdomains, preload | `backend/config/settings/production.py` lines 52-54 | code: `curl -I https://<domain>` on staging shows `Strict-Transport-Security`. Preload needs the owner to submit the domain only after every subdomain serves HTTPS. |
| 2 | HTTPS behind nginx | `SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO","https")`; `SECURE_SSL_REDIRECT=False` because nginx redirects | production.py end of file | owner: nginx must send `X-Forwarded-Proto`; without it Django treats requests as HTTP and HSTS is not sent |
| 3 | Secure cookies | `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` True | production.py lines 48-49 | code: staging response `Set-Cookie` has `Secure` |
| 4 | Auth cookies | `AUTH_COOKIE_MODE` default False; when True `AUTH_COOKIE_SECURE` defaults True, SameSite Lax, `AUTH_COOKIE_DOMAIN` from env | `backend/config/settings/base.py` lines 220-228 | owner: set the real domain and CORS origins first, then turn it on (owner decision open) |
| 5 | Debug and hosts | `DEBUG=False`; `ALLOWED_HOSTS` from env (default is localhost only) | production.py line 8, base.py line 13 | owner: `ALLOWED_HOSTS` lists the real domain |
| 6 | Mock providers | Mock payment provider cannot run in production | `apps/core/startup_checks.py`, test `test_mock_payment_provider_refuses_to_run_in_production` | code: test passes |
| 7 | Payments | `PAYMENTS_ENABLED=false` until the owner supplies gateway docs, credentials and prices | `base.py` line 320 | owner |
| 8 | Secrets | `FIELD_ENCRYPTION_KEY`, `SECRET_KEY`, DB and email secrets only in the server env file | `deploy/setup-env.sh` | owner: nothing in git; rotate any key that was ever pasted into chat |
| 9 | Database backups | Dump before every release; scheduled daily dump kept 14 days off the server; restore tested | `deploy/DEPLOY_RUNBOOK.md` section 1 (manual `pg_dump -Fc` to `/var/backups`) | owner: add a daily cron job for the same command plus off-server copy. A restore test on staging is not done yet and is listed as open. |
| 10 | Celery worker and beat | Worker and beat services running; beat uses the database scheduler | `base.py` line 459 (`django_celery_beat` DatabaseScheduler); services `celery-usam`, `celery-beat-usam` in `deploy/DEPLOY_RUNBOOK.md` | code: `GET admin-api/celery-beat/` lists the 27 schedule rows; owner: `systemctl status celery-beat-usam` is active after deploy |
| 11 | Error tracking | `SENTRY_DSN` set; Django and Celery integrations are initialised only when the DSN exists | `base.py` lines 656-670 | owner: provide the GlitchTip host and DSN (BLOCKED). With no DSN, errors are only in the log files. System health shows whether a DSN is configured. |
| 12 | Logging | File handler in production, `logs/` writable by the service user | production.py logging block | owner: logrotate for `backend/logs/` |
| 13 | Security headers | CSP middleware, `X_FRAME_OPTIONS=DENY`, nosniff | `apps/core/csp_middleware.py`, production.py | code: `tests_csp_headers.py` |
| 14 | Admin protection | Admin routes need MFA and step-up | `apps/core/mfa_admin_views.py`, rbac | code: `tests_authz_matrix.py`, `test_route_permissions.py` |
| 15 | Kill switches seeded | Flag rows `companies_directory`, `cover_letters`, `resume_builder`, `ats_score`, `career_goals` seeded ON | core data migration (Lead) | code: rows exist in the admin Feature flags page |
| 16 | CMS | Flag `cms_console` ON only after both AR and EN content is published for the landing blocks (publish refuses a version missing either language) | `apps/core/cms.py` | owner: publish `home/hero` (fields `eyebrow`, `headline`, `subtitle`) and `home/pathways` (fields `title`, `subtitle`) in both languages, then turn the flag on |
| 17 | Release gate | Run `deploy/RELEASE_CHECKLIST.md`; full backend suite, frontend build, Playwright per role | `deploy/RELEASE_CHECKLIST.md` | owner / CI |

## Not done in this task

- Restore test of a backup on staging.
- Daily backup schedule and off-server copy (needs the owner's storage choice).
- Error tracking DSN (needs the owner's GlitchTip host).
