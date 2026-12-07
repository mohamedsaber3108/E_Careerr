# Phase 09 report (final): monitoring, security, voice and release

Base: `origin/development` 7c3a59b. Spec 09 PRs #92, #98, #109, #116, #117, #120 are merged in that base. The PR bodies and CI logs were not available to this work, so "tests" below are the number of test functions in the files each PR added (counted from the files), not CI pass counts. CI pass counts per PR: not measured here.

## Done
| Task | What exists | PR | Evidence (files) |
|---|---|---|---|
| 1 Synthetic monitoring and direct-link sampling | Beat task `run_synthetic_checks` checks the site's own URLs and samples direct apply links (sample size 20, minimum alive share 0.9, per-host delay 1 s); results stored; failures raise one alert. Default OFF. | #98 | `apps/monitoring/synthetic.py`, `tasks.py`, `models.py`, `config/celery.py` |
| 2 System health panel (GlitchTip part not done) | `/admin-api` system health view and the console **System health** panel. It shows whether the Sentry-compatible DSN is configured; nothing more until a host is chosen. | #117 | `apps/core/admin_api_health.py`, `SystemHealthModule.tsx` |
| 3 JWT to httpOnly cookies behind a flag | `AUTH_COOKIE_MODE` (default OFF). On: login, register and MFA sign-in set httpOnly access and refresh cookies and leave tokens out of the body; unsafe cookie requests need the CSRF header; websocket auth reads the cookie; a request with an Authorization header is always accepted (dual support). Frontend client supports both modes. #120 moves remaining raw `fetch` calls (Rashid chat, API docs, intelligence dashboard) to the shared client and adds a failed-login audit row. | #109, #120 | `apps/accounts/cookie_auth.py`, `ws_auth.py`, `views.py`, `frontend/src/services/client.ts` |
| 5 Detection rules, scheduled security summary, runbooks | `send_security_summary` beat task (every 6 h): failed logins per IP, denied actions per actor, exports per actor; one digest alert. Default OFF. Six runbooks. | #117 | `apps/monitoring/security_summary.py`, `docs/runbooks/` (`ai-provider-outage`, `credential-leak`, `gateway-outage`, `scraper-overload`, `security-alerts`, `source-outage`, plus `README.md`) |
| 6 Voice provider interface and Arabic evaluation (Pipecat not done) | `SpeechToTextProvider` and `TextToSpeechProvider` interfaces; AWS Transcribe and Polly moved behind them with unchanged behaviour as the default; a route naming an unregistered provider fails closed (no fallback to another vendor); WER/CER harness with Arabic normalisation and a five-case set. | #116 | `apps/intelligence/gateway/voice.py`, `voice_eval.py`, `docs/decisions/0004-voice-pipeline.md` |
| 7 Release checklist and final report | `deploy/RELEASE_CHECKLIST.md` (backup, migrations, build, smoke, 24 h monitoring, report, per-phase table); this report. | #117 | `deploy/RELEASE_CHECKLIST.md` |
| Related | Torch pinned to the CPU index so the build does not pull the GPU wheels. | #92 | `backend/requirements.txt`, `docs/decisions/0001-torch-cpu-index.md` |

## Not done
- **Task 4 CI security chain:** not built. The agent cannot edit `.github/workflows/`; chat-3 must edit the workflows. The proposal (bandit, top-level `permissions`, SHA pinning, trivy, osv-scanner, semgrep as report-only, gitleaks blocking) is in `docs/ci/PROPOSED_CI_CHECKS.md`.
- **Task 2, GlitchTip:** the host and the DSN are not chosen. Owner input.
- **Task 6, Pipecat and hosted voice:** not added (no `pipecat-ai` dependency, no hosted STT/TTS vendor). The plan and the blocked decisions are in `docs/decisions/0004-voice-pipeline.md`. The Arabic evaluation ran only on a mock provider and five fixture cases; no real recordings and no real STT were measured (WER/CER: not measured).
- **Task 3, switch-on:** `AUTH_COOKIE_MODE` is OFF. It needs the owner's domain and CORS confirmation first (`AUTH_COOKIE_DOMAIN`, `AUTH_COOKIE_SECURE`, `CORS_ALLOWED_ORIGINS`).
- Nothing in this phase has been switched on in production.

## Migrations (all additive)
| App | Number | Name | PR |
|---|---|---|---|
| monitoring | 0003 | `synthetic_check_result` | #98 |
#92, #109, #116, #117, #120: none. `makemigrations --check --dry-run` was not run for this report (docs only).

## Flags and settings (all default OFF unless noted)
`MONITORING_SYNTHETIC_ENABLED`, `MONITORING_SYNTHETIC_TIMEOUT` (10), `MONITORING_DIRECT_LINK_SAMPLE_SIZE` (20), `MONITORING_DIRECT_LINK_MIN_ALIVE` (0.9), `MONITORING_DIRECT_LINK_HOST_DELAY` (1.0), `MONITORING_SECURITY_SUMMARY_ENABLED`, `MONITORING_SECURITY_SUMMARY_HOURS` (6, keep equal to the beat interval), `MONITORING_SECURITY_FAILED_LOGIN_PER_IP` (5), `MONITORING_SECURITY_DENIED_PER_ACTOR` (20), `MONITORING_SECURITY_EXPORTS_PER_ACTOR` (5), `AUTH_COOKIE_MODE`, `AUTH_COOKIE_SECURE` (default True), `AUTH_COOKIE_DOMAIN`, `SENTRY_DSN` (empty).

## Tests
Test functions added, counted from the files (CI pass counts: not measured):
| PR | File | Test functions |
|---|---|---|
| #98 | `apps/monitoring/tests_synthetic.py` | 7 |
| #109 | `apps/accounts/tests/test_auth_cookies.py` | 17 |
| #109 frontend | `client-cookie-mode.test.ts`, `use-auth.test.tsx` | not counted |
| #116 | `apps/interviews/tests/test_voice_provider.py` | 7 |
| #117 | `apps/monitoring/tests_security_summary.py`, `apps/core/tests_admin_system_health.py` | 11 + 4 |
| #117 frontend | `SystemHealthModule.test.tsx` | not counted |
| #120 | `apps/accounts/tests/test_login_failed_audit.py` | 3 |
| #120 frontend | `auth-fetch-moved-calls.test.tsx`, `ApiDocs.test.tsx` | not counted |
Whole-suite number last recorded in `audit/PHASE_02_REPORT.md` (from `audit/PROGRESS.md`): pytest 4086 passed, 0 failed, 6 skipped, 15 deselected at 0136431. Not re-measured at 7c3a59b.

## How to verify
1. Open `/admin/console` > System health with a staff account: the panel loads and is not red; the error-tracking line says the DSN is configured or not.
2. Turn on `MONITORING_SYNTHETIC_ENABLED` in staging; after one run read the recorded result. Force one failing check: ONE alert appears, not many.
3. Turn on `MONITORING_SECURITY_SUMMARY_ENABLED`; after the first 6-hour run read the summary alert text.
4. In staging only, set `AUTH_COOKIE_MODE=true` with the real domain and CORS origins: log in, check the two `HttpOnly` cookies in the browser and that no token is in the response body or `localStorage`; a write request without the CSRF header is refused; a request with a Bearer header still works; the Rashid websocket connects.
5. Voice: run the Arabic evaluation tests (`apps/interviews/tests/test_voice_provider.py`); an interview with the default route still uses AWS.
6. Use `deploy/RELEASE_CHECKLIST.md` for each release; the phase 09 row lists its smoke checks.

## Roll back
Switch the flags off (env change and restart). Migration monitoring 0003 adds one table; the old code runs on the new schema. `AUTH_COOKIE_MODE=false` returns to Bearer-token mode immediately; users already holding cookies simply log in again. Voice: the default route is AWS, so removing a route in the admin returns to the old behaviour. Full rollback: `deploy/RELEASE_CHECKLIST.md` ("Rollback in one line") and `deploy/DEPLOY_RUNBOOK.md` section 6.

## Owner decisions needed
1. Error tracking: choose the GlitchTip host (or another Sentry-compatible one) and provide the DSN.
2. Voice: approve or refuse the `pipecat-ai` dependency, any hosted voice vendor, a voice budget cap, and consented Arabic sample recordings (see `docs/decisions/0004-voice-pipeline.md`).
3. Cookie mode: confirm the production domain and CORS origins, then approve switching `AUTH_COOKIE_MODE` on.
4. CI chain (task 4): ask chat-3 to add the jobs from `docs/ci/PROPOSED_CI_CHECKS.md`; confirm scanners start report-only.
5. Triage of the 24 npm audit findings (row in `docs/closeout/REMAINING.md`) before scanners turn blocking.

## Update 2026-12-06: incidents, detection rules, TLS and backup health (package P10)
Branch `ecareer/p10-tracking-security`. Migration: monitoring 0004 (incidents and timeline entries).

What changed
- Incident center: open, acknowledge, resolve, notes and a post-incident review, all audited. Opens by itself on a failed synthetic check (and closes when it passes) and from open critical alerts (10-minute sweep). Switch `incident_center`, OFF. 3 admin routes, console module "Incidents".
- Detection rules added to the one scheduled security summary: `scraping_egress` (a source fetching 5 times its own 7-day norm and at least 2000 pages), `coupon_guessing` (10 or more failed attempts per user and IP), `flag_config_change` (writes to platform config or flags). Config changes and role grants were already covered by `kill_switch` and `admin_role_change`. Thresholds are settings.
- System health: TLS certificate expiry (warn under 21 days, error under 7) and backup freshness (marker file age, warn over 30 h, error over 60 h). Defaults: `MONITORING_BACKUP_MARKER_PATH` unset shows "not configured" (not red); `MONITORING_TLS_HOSTS` empty checks the FRONTEND_URL host when it is https. Only the site's own hosts are probed; only the marker's modification time is read.

Switch row to seed (OFF): `incident_center`.

How to roll back: turn `incident_center` off; the rules and checks are read-only. Migration 0004 only adds tables.

Owner input: the backup marker path (the file the backup job touches) to turn the backup check on.

## Update 2026-12-06 (2): issue center and test-run history (package P10)
Migration: monitoring 0005 (Issue, TestRun, TestFailure, TestFlake). Switch `issue_center`, OFF (row for the Lead to seed).
- Issues: staff list, filter, create, triage (status, severity, assignee, linked incident, AR/EN notes); every write is audited. 3 admin routes (system.health). Console module "Issues".
- User reports: signed-in users send a page path and text from a footer button ("Report a problem"); 5 per hour per user; only the user id, path (query string dropped) and text are stored. With the switch off the dialog shows an error.
- Test history: `python manage.py import_test_report junit.xml --sha <commit> [--label ci]` stores pass/fail/skip counts, duration and each failure (message cut to 500 characters). A test that failed in one run and passed in a later run of the same commit is listed as flaky. The Issues module shows the last runs, the latest failures and the flaky tests. CI does not call the command yet (workflow files are outside this package).
- Roll back: turn `issue_center` off; migration 0005 only adds tables.

## Update 2026-12-06 (3): security console, scan imports, restore drills (package P10)
Migration: monitoring 0006 (SecuritySummaryRun, ScanReport, ScanFinding, RestoreDrill). 4 new admin routes.
- Security summaries: console module "Security summaries" lists the last 30 scheduled summaries with each rule's count. Selecting a rule opens the audit rows (or, for `scraping_egress`, the scraper runs) of that summary's time window. Needs `audit.view` and switch `security_console` (OFF, row for the Lead). Summaries sent before this release are read from their notifications on first view.
- Scans: `python manage.py import_scan_report --kind pip-audit|npm-audit|gitleaks <file.json> [--label ci]`. Stores counts and findings; gitleaks keeps only rule id and file:line (no secret, match, author or e-mail). Shown on the "Scans" tab of the Issues module (switch `issue_center`). CI does not call the command yet.
- Restore drills: staff record date, minutes, result and notes on the "Restore drills" tab (audited). System health shows "Restore drill" with its age: none recorded = not configured, over 95 days or a partial result = warning, over 190 days or a failed result = error (`MONITORING_DRILL_MAX_DAYS`).
- Roll back: turn the two switches off; migration 0006 only adds tables.

## Update 2026-12-06 (4): AUDIT 12.7 real-time and jobs (package P10)
Findings and fixes
- WebSocket sign-in: an anonymous or expired token was already refused at connect (tests added). New: the token expiry travels in the scope; every message re-checks expiry and that the account is still active, and closes with 4401 otherwise. A suspended or deleted account loses its open socket on its next message.
- Real bug fixed: opening `/ws/rashid/<conversation_id>/` compared `conversation.user` inside async code (a hidden database query that raises in async). The lookup now filters by the signed-in user's id, so another user's conversation id finds nothing (4403). Tool errors no longer return the exception text, and a non-object tool `context` is ignored.
- Isolation: the consumer uses no channel-layer groups and answers only on its own socket; a test shows user B receives nothing when user A chats. There is no admin-agent WebSocket (the admin agent is REST, already permission-checked), so nothing to change there.
- Overlap: new `apps/core/task_locks.py` (`single_instance`, cache lock with expiry, released on error). Applied to: verification (liveness, weekly and visible re-verification), scraper (all sources, apply-url check, expire jobs, per-source scrape, career-page changes), payments `expire_trials`, analytics (reports, win-back resume and per-draft send, daily picks), notifications (digest, per-send campaign, resume), monitoring (synthetic, direct links, security summary, incident sweep).
- Idempotency: `deliver_notification` and the digest now claim the send first (a failed send gives the claim back for a retry); win-back and campaign deliveries were already safe and now have a re-run test. The claim lives in the cache, so a cache flush could allow one repeat; a database column needs a notifications migration beyond 0002.
- Not covered: connection limits per user, idle timeout, and dead-letter handling are not implemented and not in this package.

## Update 2026-12-06 (5): AUDIT 12.9 notifications (package P10)
New `apps/emails/policy.py`, applied inside `EmailService.send_email`, so every sender passes it (alerts, digests, win-back, campaigns, employer notices, notification mail).
- Preferences and unsubscribe: mandatory mail types (password reset, verification, security, receipt, invoice, legal, account deletion) skip all checks. Everything else honours `NotificationPreference.email_enabled` and frequency "never". Optional mail (job alerts, weekly digests, career digest, re-engagement, win-back, campaigns, notification digest) is also stopped after the one-click unsubscribe; marketing kinds need marketing consent even if the caller forgot to check. Real gap closed: `send_job_alerts` and `send_weekly_digest` ignored the unsubscribe.
- Per-user cap: `EMAIL_MAX_PER_USER_PER_HOUR` (5) and `EMAIL_MAX_PER_USER_PER_DAY` (15), counted from successful `EmailLog` rows; 0 turns a cap off. Blocked mail is logged, never queued again by the policy.
- Subjects: line breaks removed, e-mail addresses and long digit runs masked, 200 characters at most.
- Escaping: the single-notification and digest mails put user text into HTML unescaped; fixed with escaping, links limited to http(s) or site paths, and an absolute preferences link (the old one was relative and broken). Template variables were already auto-escaped; a test pins that user text is never evaluated as template code.
- Provider failure: `deliver_notification` retries at most `EMAIL_PROVIDER_MAX_ATTEMPTS` (3) times with 2 and 4 minute delays, then gives up; the failure stays in `EmailLog`.
- Links: the unsubscribe link is signed and expires after 90 days; tracking and click links carry no sign-in. No mail contains a sign-in or action link without a signed token.
Gaps: no SMS sender exists, so there is no SMS cap to enforce; bounce and complaint handling is not implemented (needs provider webhooks); a mail blocked by the policy shows as "send failed" in win-back and campaign counts instead of "skipped"; one-click unsubscribe is a GET request (a mail scanner that opens links could unsubscribe a user).

## Update 2026-12-06 (6): AUDIT 12.8 search and pagination (package P10)
Fixed
- Paging: `StandardPagination` (the default for list views) already capped `page_size` at 100; it now also refuses a deep page (page times page size above `PAGINATION_MAX_OFFSET`, default 10,000) with 404 before the database is asked. Hand-made pagers (skills and occupation search, search, autocomplete, semantic, similar, hybrid, recommendations, profile matches, admin search) crashed with a 500 on text input and accepted any size; they now use `clamp_int`, `clamp_float` and `page_args` in `apps/core/pagination.py` (maximum 100, autocomplete 20).
- Ordering: the global ordering filter allowed every serializer field on any list view without an `ordering_fields` list. The new `SafeOrderingFilter` (`apps/core/filters.py`) allows client ordering only on listed fields and never on names that look private (email, phone, token, hash...). The search `sort_by` went to Typesense unchecked; it is now limited to posted date and salaries.
- Security: Typesense filter values were inserted raw, so a visitor could end the clause with `||` and switch off the mandatory trust filter. Values are now quoted as literals.
- Visibility: keyword search, the Postgres fallback, autocomplete, semantic, similar and hybrid search now return only jobs the public job list shows (`public_visible_jobs`, via `visible_ids`). The Postgres fallback used the stale `status` field (hid real jobs); the vector store and the Typesense index had no database check, and similar jobs did not exclude expired jobs. Counts are lowered by the rows removed, so `total` matches the rows on the page.
Gaps
- Totals beyond the current page remain the engine's estimate (hidden rows on other pages are not known); facet counts come from the engine unfiltered.
- `GET /jobs/<slug>/` (job detail) still returns a job in any state to anyone who knows the slug. Closing it changes the dead-job page and saved-job behaviour; needs a product decision.
- Two older unused files `apps/search/postgres_plugin.py` and `apps/search/typesense_plugin.py` still use `status="active"`; nothing imports them.
- Semantic search keeps the trust filter at 0.0 (all jobs) as before; only visibility was added.

## Update 2026-12-06 (7): AUDIT 12.13 ops (package P10)
- `docs/RUNBOOK_TOP_FAILURES.md`: gunicorn, daphne, Celery worker and beat, Redis, Postgres, scraper. Each has symptom, what monitoring shows, read-only check commands, fix, rollback, confirm. Linked from `docs/runbooks/README.md`.
- Alerts: a synthetic check now raises its alert and opens its incident after `MONITORING_FAILURES_BEFORE_ALERT` (3) failed runs in a row (before: after the first failure). One open alert and one open incident per check (repeats raise the alert's count only); a passing run resolves both. New "Error rate" alert when `MONITORING_ERROR_RATE_THRESHOLD` (default 0.5, 0 = off) or more of the synthetic runs in `MONITORING_ERROR_WINDOW_MINUTES` (15) failed, with at least 4 runs; resolved when the rate falls. The incident sweep now also closes an incident when its critical alert is resolved. Limit: this is the share of failed synthetic checks, not the 5xx rate of real traffic (no request counter exists).
- Beat heartbeat: `monitoring.beat_heartbeat` runs every minute and stores the time in the cache; `apps/monitoring/heartbeat.py` `beat_status()` answers ok, stale (older than `MONITORING_BEAT_STALE_SECONDS`, 300) or unknown. System health shows a "Celery beat" row and `/admin-api/system-health/summary/` returns `beat`. `/health/ready/` is on P06's branch (apps/core/readiness.py), so wiring it there is the Lead's merge step.

## Spec 09 task status, 2026-12-06 (from `.kiro/specs/09-monitoring-security-voice/tasks.md`)
Legend: DONE = built, tested and in the branch. BLOCKED = needs an owner input named in the last column. NOT DONE = no owner input would unblock it; someone must do the work.

| # | Task | Status | Evidence | Owner item |
|---|---|---|---|---|
| 1 | Synthetic monitoring, direct-link sampling, notifications | DONE | PR 98, `apps/monitoring/tests_synthetic.py`; alert after 3 failures and error rate, one alert per check: dd1f481, `tests_alerts_heartbeat.py`; incidents: 6b7ac8e, `tests_incidents.py` | Switch on `MONITORING_SYNTHETIC_ENABLED` in production (server) |
| 2 | GlitchTip and system health panel | BLOCKED | Panel done: PR 117 `tests_admin_system_health.py`; added TLS, backup, restore drill, beat rows (33ea574, 52c4fd2, dd1f481: `tests_health_extra.py`, `tests_security_console.py`, `tests_alerts_heartbeat.py`) | **GlitchTip host and the DSN** (nothing else can be built for error tracking until a Sentry-compatible host exists); also **`MONITORING_BACKUP_MARKER_PATH`**, the file the backup job touches, or the backup row stays "not configured" |
| 3 | JWT to httpOnly cookies behind a flag | DONE (switch-on blocked) | PR 109 and 120, `apps/accounts/tests/test_auth_cookies.py`; browser storage hygiene 744fe83 (`audit/FRONTEND_EXPOSURE.md`) | **Cookie-mode domain and CORS origins** (`AUTH_COOKIE_DOMAIN`, `CORS_ALLOWED_ORIGINS`), then approval to set `AUTH_COOKIE_MODE=true` and `VITE_AUTH_COOKIE_MODE=true` together |
| 4 | CI security chain | NOT DONE | Only `gitleaks` (blocking) and a top-level `permissions: contents: read` exist in `.github/workflows/ci.yml`; actions are pinned by tag, not SHA; no bandit, semgrep, trivy or osv-scanner. Report import is ready: `import_scan_report` (52c4fd2, `tests_security_console.py`) | chat-3 must edit the workflows (`docs/ci/PROPOSED_CI_CHECKS.md`); agents may not touch `.github/workflows/`. Also **staging and test accounts for DAST and load tests** (no staging exists to scan) |
| 5 | Detection rules, scheduled security summary, runbooks | DONE | PR 117 `tests_security_summary.py`; new rules (egress, coupon guessing, config change) efd4e07 `tests_security_rules_extra.py`; history and drill-down 52c4fd2; runbooks: six existing plus `docs/RUNBOOK_TOP_FAILURES.md` (dd1f481) | Payments owner must call `record_failed_coupon` where a coupon is refused; switch on `MONITORING_SECURITY_SUMMARY_ENABLED` (server) |
| 6 | Voice provider interface, Pipecat pipeline, Arabic evaluation | BLOCKED | Interface, AWS provider and harness done: PR 116, `apps/interviews/tests/test_voice_provider.py`; `docs/decisions/0004-voice-pipeline.md`. Pipecat not added; Arabic quality measured on a mock only | **Pipecat decision** (approve the `pipecat-ai` dependency, any hosted voice vendor, a voice budget cap, consented Arabic sample recordings) |
| 7 | Release checklist and final report | DONE | `deploy/RELEASE_CHECKLIST.md`, this file | none |

**Spec 09: 4 of 7 tasks done** (task 3 is built and waits for its switch-on), **2 blocked** (tasks 2 and 6), **1 not done** (task 4).

Package P10 additions beyond the task list (all tested, behind switches that are OFF): issue center and CI test history (80c787e, c288ee0, 7412675), campaigns (c961553), scans and drills (52c4fd2, 4608e18), realtime and job locks (254edba), mail policy (06a2151), search and pagination (4cd2a76), frontend exposure (744fe83), ops runbook and beat heartbeat (dd1f481).

### Owner steps that need the server
1. Seed and switch on, one at a time: `incident_center`, `issue_center`, `security_console` (rows come with the integration migration; all OFF). Then set `MONITORING_SYNTHETIC_ENABLED`, `MONITORING_SECURITY_SUMMARY_ENABLED`, `MONITORING_BACKUP_MARKER_PATH` and optionally `MONITORING_TLS_HOSTS` in the service settings, and restart `usam`, `celery-usam`, `celery-beat-usam`.
2. Wire the beat heartbeat into `/health/ready/` as a non-critical check (integrator).
3. After deploy, run `import_test_report` and `import_scan_report` from CI (needs the workflow edit in task 4).
4. Record the first restore drill (Console, Issues, Restore drills) so the health row leaves "not configured".
5. `scrub_event_pii`: see the spec 08 owner steps (backup first).
6. Staging with test accounts for DAST and load tests: create it, then the scans can run.
7. Content-Security-Policy for the static site (`audit/FRONTEND_EXPOSURE.md`).
