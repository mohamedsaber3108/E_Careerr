# E-Career / USAM Platform — Cross-Cutting Audit
## Admin Control Center · Observability · Security · Events/Analytics

**Scope:** `E-Career/backend/apps/core/admin_*`, `apps/monitoring/*`, `apps/events/*`, `apps/analytics/*`, plus settings/requirements for security & observability posture. SSRF is explicitly excluded (audited elsewhere).

---

## 1. ADMIN CONTROL CENTER — reality vs. roadmap

### 1a. What actually exists and is wired to a URL today

**Custom `admin-api` (DRF, `apps/core/admin_urls.py` + `admin_views.py`, mounted at `/api/v1/admin-api/`):**

| Capability | Evidence | Notes |
|---|---|---|
| List/toggle feature flags | `admin_views.py:13-31` `FeatureFlagListView`, `FeatureFlagDetailView`; `admin_urls.py:12-13` | Real CRUD (list + retrieve/update), `IsAdminRole` gated |
| View activity logs | `admin_views.py:35-44` `ActivityLogListView`; `admin_urls.py:14` | **Read-only, and the underlying table is never written to anywhere in the codebase** (`ActivityLog.objects.create()` has zero call sites — verified via full-repo search). It's a dead/empty feature. |
| Upload/list/delete media | `admin_views.py:48-74`; `admin_urls.py:15-16` | Real, generic file CRUD only (no virus scan — see §3) |
| Download job import template | `admin_urls.py:9,17` (`apps.jobs.template_views.JobTemplateDownloadView`) | Minor utility |

**Django Admin (`/admin/`, django-unfold themed) — `config/admin_dashboard.py`, `apps/*/admin.py`:**

| Capability | Evidence |
|---|---|
| Dashboard KPIs (jobs, users, Rashid conversations, email open rate) | `config/admin_dashboard.py:13-124` `dashboard_callback` |
| Standard Django-admin CRUD on ~15 models (Users, Jobs, Companies, Sources, Rashid config/conversations, Emails, Employers, FeatureFlag, Media, PlatformConfig, ProxyPool, PipelineHealth, Analytics logs) | `apps/*/admin.py` (accounts, jobs, users, rashid, emails, employers, core, analytics, verification, skills) |
| Bulk admin actions: promote/ban/restore users, publish/archive/mark-scam jobs, approve/reject employers, approve/reject job postings, enable/disable feature flags | `E-Career/PHASE_3C_COMPLETE.md:103-108` documents these; spot-checked in `apps/employers/admin.py`, `apps/accounts/admin.py` — present as `ModelAdmin` actions |
| Scraper health dashboard (`/admin/scraper-dashboard/`) | `apps/scraper/admin_views.py:17-72`; real queries on `Source`/`Job`/`PipelineHealth` |
| System health monitor (`/admin/health-monitor/`) | `apps/scraper/admin_views.py:75-196`: checks DB (`SELECT 1`), Redis (cache set/get), Celery (`inspect.stats()`), and email-account capacity — genuinely functional, not a stub |
| AI cost dashboard (`/admin/…` via `apps/monitoring/urls.py:36`) | `apps/monitoring/views_ai_costs.py:13-147`: real aggregation of `Event(event_type='ai_model_called')` + `RashidUsage` into daily/weekly/monthly cost, cost-by-feature, model breakdown, top users |
| Analytics dashboard + user-journey view (staff-only, template-rendered) | `apps/analytics/views_dashboard.py:11-48` — **not wired into any `urls.py`** (no route references `analytics_dashboard` or `user_journey_view` anywhere in the repo). Dead code / orphaned view. |

### 1b. What the roadmap (`E-Career/PLATFORM_INTELLIGENCE_AUDIT.md`, §24 "Admin Control Architecture") claims

Section 24 lists an "Enhanced" Admin Dashboard with 7 top-level sections and ~28 sub-capabilities:

1. **Sources & Scrapers** — health/success rate ✅(exists), changedetection.io status ❌, add/edit/disable sources ❌ (no admin-api endpoint; only Django-admin default CRUD, no dedicated enable/disable action found), manual trigger scrape ❌
2. **AI & Models** — model routing config ❌, cost tracking per model/task ✅ (partial — AI cost dashboard exists), circuit breaker status ❌, token usage analytics ✅ (partial, via cost dashboard)
3. **Research & Content** — research queue ❌, content review/approval queue ❌, published content mgmt ❌, evidence/source quality scores ❌ (research/content apps don't exist yet — roadmap explicitly lists them as "Missing Capabilities" in §3)
4. **Skills & Taxonomy** — skill demand dashboard ❌, emerging skills (BERTopic) ❌, taxonomy health ❌, manual relationship editing ❌ (only default Django-admin list for Skill models)
5. **Verification** — trust score distribution ❌, failed verifications ❌, blocked domains list ❌, manual override ❌ (only `apps/verification/admin.py` default ModelAdmin — no dedicated dashboard)
6. **Automation** — Celery task status (Flower) ❌, Prefect flow status ❌, pipeline health ✅ (exists via scraper dashboard), schedule management ❌
7. **Email** — delivery rates per account ❌ (partial — `health_monitor` shows account availability, not rates), bounce/complaint tracking ❌, suppression list ❌, employer verification status ❌
8. **Analytics & BI** — funnel metrics ✅ (`AnalyticsTracker.get_conversion_funnel`, but exposed only via the orphaned `views_dashboard.py`, not the admin-api), revenue/conversion ❌, user cohorts ✅ (same orphaned-view caveat), recommendation performance ❌

### 1c. Gap assessment

Counting the roadmap's own capability list literally (28 bullet items across 8 sections in §24, plus the broad scope named in this task — jobs, sources, scrapers, companies, users, talent, applications, AI, models, Rashid, recommendations, interviews, content, research, automations, emails, analytics, billing, feature flags, security, audit logs = **18 named domains**):

- **Domains with real, working admin capability today:** Jobs (CRUD+actions), Companies (CRUD), Sources (list only, no enable/disable action), Users (CRUD+ban/promote), Applications (Django-admin CRUD), Rashid (config CRUD + usage stats), AI (cost dashboard only), Feature Flags (full CRUD), Analytics (stats/charts/clicks/searches/conversion via `apps/analytics/views.py`, separate from the roadmap's BI vision) → **≈6 of 18** domains have genuine admin capability that goes beyond default Django-admin scaffolding.
- **Domains that are just default Django-admin list/edit with no custom logic:** Scrapers (no manual trigger/disable), Talent (no talent-specific admin), Interviews (default admin only), Employer verification (approve/reject action exists — this one is real) → partially real.
- **Domains with zero admin surface:** Recommendations, Content, Research, Automations (no schedule mgmt UI, only Celery Beat DB rows), Billing (no billing app exists at all), Security (no dedicated security-events admin view; `apps/core/services/security_audit.py` exists as a service but has no admin UI), Audit logs (model exists, **never populated** — see 1a).

**Concrete gap assessment: roughly 6 of 18 claimed admin domains (≈33%) have real, custom admin capability beyond Django's default scaffolding; the remaining ~12 (≈67%) are either default CRUD only, not built, or (in the Audit Log case) built but non-functional because nothing writes to the table.** If Django's default per-model CRUD is counted as "capability" for every domain that has a model (Jobs, Users, Rashid, Emails, Employers, Skills, Verification), the practical figure rises to roughly **9-10 of 18 (~50-55%)** — but none of the roadmap's *enhanced* intelligence-layer admin features (research queue, content approval, trend dashboards, circuit-breaker status, suppression lists, cohort BI in the actual admin surface) exist.

**Maturity: Admin Control Center = 2/5** (solid Django-admin + a couple of good bespoke dashboards — scraper health, AI cost, system health-monitor — but the "control center" vision in the roadmap is largely unbuilt, and the one bespoke audit-log feature that most resembles "security/audit logs" is silently broken — it has no writer).

**Highest-leverage fix:** Wire `ActivityLog.objects.create()` into the existing admin bulk actions and permission-gated admin-api views (ban/promote/approve/reject/flag-toggle) — this single change makes the already-built Activity Log UI actually show real data and gives you a genuine audit trail with near-zero new surface area, before investing in any of the unbuilt roadmap sections.

---

## 2. OBSERVABILITY

| Signal | Status | Evidence |
|---|---|---|
| **Structured logging (structlog)** | ✅ Real, not just imported once | Configured in `config/settings/base.py:367-386` (`structlog.configure(...)` with stdlib bridge, JSON processor at `base.py:414-423`) and actually **used** across the codebase — `apps/events/consumers.py:17`, `apps/events/emitter.py:22`, `apps/events/tasks.py:7`, `apps/core/views.py:5,25` all call `structlog.get_logger()` and emit structured `logger.info(...)`/`logger.error(...)` calls with keyword fields, not just plain strings. Many other app modules still use plain `logging.getLogger(__name__)` (e.g. `apps/analytics/views.py:11`, `apps/jobs/views.py:27`, `apps/profiles/cv_parser.py:19`) — so structlog adoption is real but partial/inconsistent across apps. |
| **Error tracking (Sentry)** | ✅ Real, conditional on env var | `SENTRY_DSN = config("SENTRY_DSN", default="")` then `sentry_sdk.init(...)` with Django + Celery integrations, `base.py:465-476`. `sentry-sdk==2.13.0` pinned in `requirements/base.txt:73`. Also has a manual test endpoint `apps/monitoring/views.py:120-138` (`sentry_test`) and an `ErrorLog` model (`apps/monitoring/models.py:133-192`) with a `sentry_id` field for cross-referencing — genuine integration, not a placeholder. |
| **Metrics/tracing** | ⚠️ Mostly stubbed | `apps/core/services/prometheus_metrics.py` implements an **in-memory, per-process, non-persistent** counter/histogram object (`PrometheusMetrics.__init__` resets on every request per `metrics = PrometheusMetrics()` instantiation inside the decorators, `prometheus_metrics.py:241,254,285,298` — this is a bug: a new instance is created every call, so counters never actually accumulate). No `prometheus_client` library in requirements, no `/metrics` Prometheus-exposition-format endpoint — the `apps/monitoring/views.py:92-117` `metrics` endpoint returns **hardcoded zeros** (`"uptime_seconds": 0, # Would need to track this`, lines 106-114). No distributed tracing (no OpenTelemetry, no correlation IDs beyond what Sentry auto-attaches). |
| **Health-check endpoint(s)** | ✅ Multiple, and they check real things — but inconsistently | Three separate health implementations exist: (1) `config/urls.py:25-26` → `apps/core/views.py:32-97` `HealthCheckView`/`DetailedHealthCheckView` — checks DB (`SELECT 1`) and Redis (cache set/get); (2) `apps/monitoring/urls.py:11-12` → `apps/monitoring/views.py:15-87` — `health_check` is **unconditional** (`return Response({"status": "healthy", ...})` regardless of actual state, `views.py:24-28`), while `detailed_health_check` (`views.py:33-87`) does check DB, Redis, and Qdrant for real; (3) `apps/monitoring/management/commands/health_check.py` — a CLI command checking DB, Redis, Typesense, Qdrant with proper exit codes (0/1/2). None of the three check **Celery worker liveness** via `HealthCheck` model despite the model defining a `'celery'` component choice (`apps/monitoring/models.py:24`) — Celery worker inspection (`current_app.control.inspect().stats()`) is only implemented in the Django-admin `health_monitor` view (`apps/scraper/admin_views.py:126-151`), not in any of the public health-check endpoints. |

**Maturity: Observability = 3/5.** Structlog and Sentry are genuinely configured and used (not decorative), and there are real DB/Redis/Qdrant checks. But: the plain `/monitoring/health/` endpoint always returns "healthy" unconditionally, the metrics endpoint returns hardcoded zeros, the Prometheus service has an accumulation bug that means it never actually aggregates anything, and Celery liveness is checked only in an admin-only view, not the public health surface.

**Highest-leverage fix:** Fix `apps/monitoring/views.py:health_check` to actually call the same detailed logic (or at minimum check DB) instead of returning an unconditional 200/"healthy" — this is the endpoint most likely to be wired into a load balancer or uptime monitor, and today it lies about system state.

---

## 3. SECURITY POSTURE (excluding SSRF)

| Check | Finding | Evidence |
|---|---|---|
| **`DEBUG=True` hardcoded outside `.env.example`** | Not hardcoded improperly. `config/settings/base.py:12` sets `DEBUG = False` as the safe default; `config/settings/development.py:6` hardcodes `DEBUG = True` but that's an explicit, appropriately-named dev-only settings module (correct pattern); `production.py:8` hardcodes `DEBUG = False`. `.env.example:10` also documents `DEBUG=False`. **No unsafe hardcoding found.** | `base.py:12`, `development.py:6`, `production.py:8` |
| **DRF throttling** | ✅ Real, global + per-view | Global: `base.py:160-168` — `DEFAULT_THROTTLE_CLASSES: [AnonRateThrottle, UserRateThrottle]`, rates `anon: 30/min`, `user: 100/min`, `burst: 10/sec`. Per-view: `apps/accounts/views.py:53,102,215,406` apply a custom `AuthRateThrottle` to register/login/password-reset-type views; `apps/rashid/views.py:42-44,58` defines and applies `MessageRateThrottle` (20/min) to the AI chat viewset. Test settings correctly disable throttling for test speed (`config/settings/test.py:19-20`). |
| **CORS configuration** | ⚠️ Safe in prod, permissive in dev/test (expected, but worth flagging) | Production/base: `base.py:231-232` reads `CORS_ALLOWED_ORIGINS` from env (explicit allowlist), matching `.env.example:34`. However `development.py:32` and `test.py:30` both set `CORS_ALLOW_ALL_ORIGINS = True` — standard practice for local dev but confirm the deployed `DJANGO_SETTINGS_MODULE` never resolves to `development` or `test` in production. No wildcard `'*'` found in the production path. |
| **CSRF protection for API+SPA** | ⚠️ Present but incomplete for the JWT+cookie hybrid | `CsrfViewMiddleware` is enabled (`base.py:96`), and `CSRF_COOKIE_SECURE = True` is set in production (`production.py:31`). But the API is primarily JWT-bearer-token auth (`base.py:142-144`, `SIMPLE_JWT` config `base.py:174-184`), which is itself CSRF-immune (tokens aren't auto-sent by the browser) — the real residual exposure is `django-allauth`'s session-based social-auth callback flow (`config/urls.py:75`, `path("accounts/", include("allauth.urls"))`) which does rely on session cookies + Django's CSRF middleware, so this is correctly covered by default Django CSRF for that one flow. **No `CSRF_TRUSTED_ORIGINS` was found configured anywhere** — if the SPA and API are on different subdomains this will silently break the allauth flow in production (not a vulnerability, but a likely functional gap). Two `@csrf_exempt` endpoints exist (`apps/emails/views.py:29,53`) — need to confirm these are webhook/tracking-pixel endpoints with their own auth (they are — email tracking/webhook receivers, a defensible exemption but worth double-checking there's no state-changing user action behind them). |
| **Hardcoded credentials/secrets** | ✅ None found | Broad regex search across `apps/` for `password=`, `secret=`, `api_key=` with literal-looking values, plus AWS key patterns (`AKIA...`), PEM private key headers, and `sk-...`-style tokens returned **zero matches** in application code. All secret-shaped config (`SECRET_KEY`, `SENTRY_DSN`, `COHERE_API_KEY`, DB URLs, AWS keys) is loaded via `python-decouple`'s `config(...)` from environment/`.env`, with only `.env.example` containing descriptive placeholders (e.g. `SECRET_KEY=your-secret-key-here-change-me`). |
| **Upload security (magic bytes, extension whitelist, path traversal)** | ✅ Present | `apps/core/upload_security.py:39-113` — `UploadValidator` checks extension whitelist, size limit (10MB default), magic-byte content verification, filename sanitization, path-traversal rejection. Solid defense-in-depth for file **type** spoofing. |
| **Malware scanning on uploaded CVs (ClamAV/GuardDuty)** | ❌ Confirmed absent | No references to `clamav`, `clamd`, `guardduty`, "malware", or "virus" anywhere in `apps/` (only false-positive matches inside third-party `venv/` packages, excluded). `apps/profiles/cv_parser.py` and `apps/profiles/views.py` (upload handler, `views.py:12,46,83`) rely solely on `UploadValidator`'s extension/magic-byte/size checks — there is **no content-level malware/AV scan step** before a parsed CV file is stored or processed. This matches the "previously recommended, not implemented" expectation. |

**Maturity: Security = 3/5.** Throttling and CSRF/CORS fundamentals are genuinely configured (not just documented), no hardcoded secrets, decent upload-type validation. Gaps: no malware scanning on CV uploads, no `CSRF_TRUSTED_ORIGINS`, and the "Security/Privacy Requirements" roadmap table itself (§25 of `PLATFORM_INTELLIGENCE_AUDIT.md`) admits several items are aspirational only (output filtering, CVE scanning, AWS Secrets Manager).

**Highest-leverage fix:** Add a ClamAV (or AWS-native equivalent, e.g., S3 + GuardDuty Malware Protection if uploads land in S3) scan step in the CV upload pipeline before the file is handed to the parser — this is the single concrete gap with real exploitability (arbitrary file content reaching a document parser and eventually being read/rendered by staff).

---

## 4. EVENTS / ANALYTICS — is `apps/events` a first-class interaction log?

**Short answer: partially — the event log itself is genuinely broad and is emitted from real user actions across many apps, but the consumers that would make it useful for a recommendation engine are only half-wired, and there is a second, competing, non-event-based analytics stack.**

### What's real
- `EventLog` model (`apps/events/models.py:5-59`) is a proper append-only log: `event_type`, `category`, `user`, `target_type/id`, JSON `data`, session/IP/UA, indexed on `(event_type, created_at)`, `(user, event_type, created_at)`, `(target_type, target_id)`.
- `emit()`/`emit_sync()` (`apps/events/emitter.py:25-110`) are called from real user-facing code paths, not just tests: `apps/jobs/views.py:18,58-67,96-105` (job save/unsave), `apps/accounts/views.py:27,66-77` (registration), `apps/rashid/views.py:36` (AI conversation/message events), `apps/profiles/views.py:25`, `apps/employers/views.py:43`, `apps/search/views.py:17`, `apps/career/scoring_engine.py:1247` (`emit_sync` for talent-score updates), `apps/intelligence/bedrock_plugin.py:120` (AI model call cost events — this is what feeds the AI cost dashboard).
- `apps/intelligence/recommendation_service.py:82,95,108,121,447` **already queries `EventLog` directly** as its interaction signal for a LightFM-style collaborative recommender (`job_view`/`job_save`/`job_application`/`job_dismiss` weighted events) — so the event log is in active use as recommendation-engine fuel today, not just for notifications.
- `AnalyticsAggregator`/`AuditTrailWriter`/`CareerBrainUpdater` consumer classes exist in `apps/events/consumers.py:20-495` with real aggregation logic (daily/user metrics, cost extraction, Career Brain field updates per event type).

### What's not wired
- The three consumer classes are instantiated as singletons (`consumers.py:499-501`, exported via `apps/events/__init__.py:45-49`) but **`career_brain_updater.handle_event()` and `audit_trail_writer.write_event()` have zero call sites anywhere in the codebase** outside their own module and the singleton definitions — nothing actually invokes them on emitted events. There is no signal handler, no Celery task, no post-save hook connecting `emit()`/`write_event` task to `career_brain_updater` or `audit_trail_writer`. They are built but disconnected.
- `AnalyticsAggregator.aggregate_daily_metrics()` (`consumers.py:35-143`) is likewise **not scheduled** — it's not in `config/celery.py`'s `beat_schedule` (only `apps/events/tasks.py:38-65`'s separate, simpler `aggregate_daily_analytics` task is, and even that isn't in the `beat_schedule` dict either — checked `config/celery.py:21-94` in full, no `events.tasks` entry exists).
- The WebSocket layer (`apps/rashid/consumers.py` — the only `AsyncWebsocketConsumer` in the repo) is for **Rashid chat**, not event-driven score-update push notifications; there is no dedicated events-app WebSocket consumer despite the task's framing. Score updates (`TALENT_SCORE_UPDATED` event type) exist as a type constant (`apps/events/types.py:64`) but are not observed being pushed over any WebSocket in this audit — `apps/events/consumers.py` has no WebSocket code at all (it's pure Python aggregation classes, misleadingly named "consumers" in the Celery/event sense, not Channels sense).

### The competing analytics stack
- `apps/analytics/models.py` defines a **second, parallel** tracking system — `JobView`, `JobClick`, `SearchLog` — that duplicates what `EventLog` already captures (job views/clicks/searches), written directly by dedicated model creates rather than through `emit()`. `apps/analytics/tracking.py`'s `AnalyticsTracker` class then **also** wraps `apps/events/emitter.emit()` for a third set of event types (`page_view`, `feature_used`, `conversion`) that overlap the `apps/events/types.py` catalogue.
- `apps/analytics/views_dashboard.py` (staff dashboard + user-journey view) is **not routed** in any `urls.py` — confirmed via repo-wide search for `views_dashboard`, `analytics_dashboard`, `user_journey_view` outside their own definitions. It's orphaned/unreachable code.
- Net effect: there are **three overlapping ways** to record "a user viewed/clicked/saved a job" (`EventLog` via `emit()`, `apps/analytics.models.JobView/JobClick`, and `AnalyticsTracker`'s own `emit()` wrapper calls) with no single source of truth, which will complicate any future recommendation-engine work that needs one consistent interaction table.

**Maturity: Analytics/Events = 2/5.** The event log is real, broadly emitted, indexed correctly, and already used by the recommendation service — clearing the bar of "not just WebSocket notifications." But roughly half of the purpose-built consumer/aggregation logic is dead code (no call sites), there's no scheduled aggregation job actually running, and a second competing analytics model set creates data-fragmentation risk for anyone building a recommendation engine on top of this.

**Highest-leverage fix:** Pick one system as canonical (recommend `apps/events.EventLog`, since the recommendation service already depends on it), delete/redirect `apps/analytics.JobView/JobClick/SearchLog` writes to emit through `apps/events.emitter` instead, and add the missing Celery Beat schedule entries to actually run `aggregate_daily_analytics` and wire `career_brain_updater`/`audit_trail_writer` to consume from the `write_event` task so the built-but-disconnected consumers start doing something.

---

## Summary Table

| Area | Maturity (/5) | Single highest-leverage fix |
|---|---|---|
| **Admin Control Center** | **2/5** — 6 of 18 claimed admin domains (≈33%) have genuine custom capability beyond default Django-admin CRUD; most of the roadmap's "enhanced" intelligence-layer admin sections (research queue, content approval, trend dashboards, suppression lists, circuit-breaker status) are unbuilt, and the one audit-log feature that most resembles governance is built but never written to. | Wire `ActivityLog.objects.create()` into existing admin bulk actions so the already-built Activity Log view shows real data. |
| **Observability** | **3/5** — structlog and Sentry are genuinely configured and actively used (not decorative); real DB/Redis/Qdrant checks exist; but the public `/monitoring/health/` endpoint returns an unconditional "healthy", the metrics endpoint returns hardcoded zeros, the Prometheus metrics service has an instantiation bug that prevents accumulation, and Celery liveness is checked only in an admin-only view. | Fix `apps/monitoring/views.py:health_check` to reflect real component status instead of always returning 200/"healthy" — it's the endpoint most likely to sit behind a load balancer/uptime monitor today. |
| **Security (non-SSRF)** | **3/5** — real DRF throttling (global + per-endpoint), safe CORS/DEBUG defaults in production, no hardcoded secrets, solid upload-type validation (magic bytes + extension whitelist). Gaps: no malware scan on CV uploads, no `CSRF_TRUSTED_ORIGINS` configured. | Add a ClamAV (or cloud-native malware-scan) step to the CV upload pipeline before parsing — the one gap with genuine exploitability. |
| **Events/Analytics** | **2/5** — `EventLog` is a real, broadly-emitted, properly-indexed interaction log already consumed by the recommendation service (not just WebSocket notifications), but ~half its purpose-built consumers (audit trail writer, career-brain updater, daily aggregator) have zero call sites and aren't scheduled, and a second competing `apps/analytics` model set fragments the same data. | Consolidate on `EventLog` as the single source of truth, redirect `apps/analytics` writes through `emit()`, and add the missing Celery Beat entries to actually run the existing (but currently inert) aggregation/consumer code. |

---
*Audit performed by reading `apps/core/admin_views.py`, `apps/core/admin_urls.py`, `apps/monitoring/{models,views,views_ai_costs,urls}.py`, `apps/events/{models,consumers,emitter,types,tasks,__init__}.py`, `apps/analytics/{models,views,views_dashboard,tracking,urls}.py`, `config/{settings/base,settings/development,settings/production,celery,urls,admin_dashboard}.py`, `apps/scraper/admin_views.py`, `apps/core/{permissions,models,views,upload_security}.py`, `requirements/base.txt`, `.env.example`, and `E-Career/PLATFORM_INTELLIGENCE_AUDIT.md` (§§1-4, 24, 25, 27) in full, plus repo-wide grep verification of call sites for every claim of "used"/"unused"/"never called."*
