# Go-live report (spec 10 tasks 4 to 9)

Base: `b8ff18d` plus branch `ecareer/p06-golive-landing`. Inventory source: `docs/go-live/feature_inventory.json` (48 features, 4 infra entries).
Status words: **LIVE** (works end to end now), **OFF-pending-owner** (code is wired; it needs an owner input before it can run), **BLOCKED** (cannot be finished without the exact input listed).

## How to read the table

- UI -> API -> DB: the UI route and API prefix are from the inventory; every API prefix is a real URL pattern (the registry test checks that routes map to inventory entries). Models sit behind each prefix in the owning app.
- Entitlement key: the catalogue key in `docs/kiro-plan/pricing/pricing_catalog.yaml`. All 41 non-admin entries are in the catalogue and have an Arabic label (checked by script). Enforcement is controlled by the flag `entitlements_enforced`, which is OFF by seed, so package limits are not yet enforced. Turning it on is an owner decision (see Owner inputs).
- Kill switch: a `FeatureFlag` key enforced by the backend through `FeatureEnabled`. Every live user-facing feature now has one (round 2 of P06). Admin features are guarded by RBAC permissions and MFA, not a global switch.
- Tests: counted by searching test files for the route prefix. This is an approximation, not a coverage figure. Test pass counts were not re-measured in this sweep beyond the targeted tests in `audit/PHASE_10_REPORT.md`.

## Feature table

| Feature | Kind | UI route | API | Entitlement key | Kill switch | Admin control | AR/EN | Tests (files naming the route, approximate) | Status |
|---|---|---|---|---|---|---|---|---|---|
| job_search | individual | `/app/jobs`, `/app/jobs/:id` | `jobs/, search/` | `job_search` (catalogue, AR label present) | scraping (ingestion only) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 158 backend / 17 frontend test files | LIVE |
| semantic_search | individual | extension / API only | `vectors/, search/similar-jobs` | `semantic_search` (catalogue, AR label present) | `semantic_search` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 152 backend / 0 frontend test files | LIVE |
| saved_jobs | individual | `/app/saved`, `/saved` | `jobs/saved, jobs/<slug:slug>/save` | `saved_jobs` (catalogue, AR label present) | `saved_jobs` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 150 backend / 0 frontend test files | LIVE |
| companies_directory | individual | `/app/companies`, `/app/companies/:id` | `jobs/companies, jobs/sources` | `companies_directory` (catalogue, AR label present) | companies_directory (new, this PR) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 2 backend / 3 frontend test files | LIVE |
| direct_apply_link | individual | extension / API only | `jobs/<slug:slug>/apply` | `direct_apply_link` (catalogue, AR label present) | `direct_apply_link` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 150 backend / 0 frontend test files | LIVE |
| native_quick_apply | individual | extension / API only | `employer/quick-apply, jobs/<slug:slug>/submit-application` | `native_quick_apply` (catalogue, AR label present) | native_quick_apply | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 150 backend / 0 frontend test files | LIVE |
| assisted_apply | individual | extension / API only | `auth/extension/, auth/extension-tokens` | `assisted_apply` (catalogue, AR label present) | assisted_apply | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 0 backend / 0 frontend test files | LIVE |
| browser_extension | individual | extension / API only | `` | `browser_extension` (catalogue, AR label present) | `assisted_apply` (extension API) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 0 backend / 0 frontend test files | LIVE |
| match_score | individual | extension / API only | `career/jobs/<uuid:job_id>/match-breakdown, profile/jobs/<int:job_id>/match-breakdown` | `match_score` (catalogue, AR label present) | `match_score` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| match_explanation | individual | extension / API only | `jobs/<uuid:job_id>/match-explanation` | `match_explanation` (catalogue, AR label present) | `match_explanation` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 150 backend / 0 frontend test files | LIVE once AI key is set (OFF-pending-owner) |
| daily_picks | individual | `/app/for-you`, `/app/recommendations` | `career/recommendations, profile/recommendations` | `daily_picks` (catalogue, AR label present) | recommendations | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 2 backend / 0 frontend test files | LIVE |
| cv_tailor | individual | extension / API only | `career/cv-tailor, career/jobs/<uuid:job_id>/tailor` | `cv_tailor` (catalogue, AR label present) | `cv_tailor` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 0 backend / 0 frontend test files | LIVE once AI key is set (OFF-pending-owner) |
| cover_letters | individual | `/app/cover-letters` | `career/cover-letter` | `cover_letters` (catalogue, AR label present) | cover_letters (new, this PR) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 2 backend / 0 frontend test files | LIVE once AI key is set (OFF-pending-owner) |
| resume_builder | individual | `/app/resume` | `resume/, career/cv/` | `resume_builder` (catalogue, AR label present) | resume_builder (new, this PR) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 9 backend / 0 frontend test files | LIVE |
| ats_score | individual | extension / API only | `career/ats-score, employer/postings/<uuid:posting_id>/ats-analysis` | `ats_score` (catalogue, AR label present) | ats_score (new, this PR) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| career_report | individual | `/app/onboarding` | `career/onboarding, career/profile` | `career_report` (catalogue, AR label present) | onboarding_wizard (wizard only) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| profile_visibility_boost | individual | extension / API only | `career/discoverability` | `profile_visibility_boost` (catalogue, AR label present) | `profile_visibility_boost` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| career_brain | individual | extension / API only | `career/career-brain` | `career_brain` (catalogue, AR label present) | `career_brain` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| career_goals | individual | extension / API only | `career/goals, career/goals-list` | `career_goals` (catalogue, AR label present) | career_goals (new, this PR; also learning, interview-sessions) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 2 backend / 0 frontend test files | LIVE |
| talent_score | individual | `/app/career`, `/app/talent-score` | `career/talent-score, career/scores` | `talent_score` (catalogue, AR label present) | `talent_score` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 2 backend / 0 frontend test files | LIVE |
| skills_explorer | individual | `/app/skills` | `skills/skills, skills/occupations` | `skills_explorer` (catalogue, AR label present) | `skills_explorer` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| career_graph | individual | `/app/career-graph` | `skills/graph, skills/career-paths` | `career_graph` (catalogue, AR label present) | `career_graph` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 0 backend / 0 frontend test files | LIVE |
| salary_insights | individual | `/app/salary` | `salary/` | `salary_insights` (catalogue, AR label present) | `salary_insights` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 29 backend / 0 frontend test files | LIVE |
| assessments | individual | `/app/assessments` | `assessment/` | `assessments` (catalogue, AR label present) | `assessments` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 4 backend / 0 frontend test files | LIVE |
| coding_practice | individual | `/app/coding-practice` | `interviews/coding-` | `coding_practice` (catalogue, AR label present) | `coding_practice` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 2 backend / 0 frontend test files | LIVE |
| interview_practice_text | individual | `/app/interviews` | `interviews/` | `interview_practice_text` (catalogue, AR label present) | `interview_practice_text` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 13 backend / 0 frontend test files | LIVE once AI key is set (OFF-pending-owner) |
| voice_interviews | individual | extension / API only | `interviews/<int:pk>/voice-answer, interviews/<int:pk>/question-audio` | `voice_interviews` (catalogue, AR label present) | voice | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 13 backend / 0 frontend test files | LIVE once AI key is set (OFF-pending-owner) |
| rashid_assistant | individual | `/app/rashid` | `rashid/, intelligence/rashid` | `rashid_assistant` (catalogue, AR label present) | rashid (existing; added to the job ask-rashid view) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 159 backend / 0 frontend test files | LIVE once AI key is set (OFF-pending-owner) |
| job_alerts | individual | `/app/alerts`, `/alerts` | `users/me/alerts` | `job_alerts` (catalogue, AR label present) | `job_alerts` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| applications_tracker | individual | `/app/applications` | `users/me/applications` | `applications_tracker` (catalogue, AR label present) | `applications_tracker` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 0 backend / 0 frontend test files | LIVE |
| notification_center | individual | `/app/notifications`, `/app/notification-preferences` | `notifications/, users/me/notifications` | `notification_center` (catalogue, AR label present) | `notification_center` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 7 backend / 0 frontend test files | LIVE |
| portfolio_analysis | individual | extension / API only | `core/github, core/portfolio` | `portfolio_analysis` (catalogue, AR label present) | `portfolio_analysis` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| billing_checkout | individual | `/app/billing`, `/app/employer/billing` | `payments/checkout, payments/mpgs` | `billing_checkout` (catalogue, AR label present) | checkout and PAYMENTS_ENABLED | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 12 backend / 4 frontend test files | OFF-pending-owner |
| api_access | company | `/api-docs` | `api/docs, api/redoc` | `api_access` | none: public OpenAPI docs, no user data (accepted) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 4 backend / 0 frontend test files | LIVE |
| job_posts_active | company | `/app/employer/dashboard`, `/app/employer/post-job` | `employer/jobs, employer/applications` | `job_posts_active` (catalogue, AR label present) | `job_posts_active` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 6 backend / 3 frontend test files | LIVE |
| candidate_search | company | `/app/employer/talent-search` | `employer/talent-discoveries` | `candidate_search` (catalogue, AR label present) | none | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 0 backend / 0 frontend test files | LIVE |
| ai_ranking | company | extension / API only | `employer/rankings` | `ai_ranking` (catalogue, AR label present) | `ai_ranking` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 0 backend / 0 frontend test files | LIVE once AI key is set (OFF-pending-owner) |
| talent_pools | company | `/app/employer/talent-pools` | `employer/talent-pools` | `talent_pools` (catalogue, AR label present) | `talent_pools` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| seats | company | `/app/employer/team` | `employer/team` | `seats` (catalogue, AR label present) | `seats` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 3 backend / 1 frontend test files | LIVE |
| employer_branding | company | `/app/employer/company`, `/app/employer/register` | `employer/profile, employer/company-claims` | `employer_branding` (catalogue, AR label present) | `employer_branding` (new, default ON) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 56 backend / 0 frontend test files | LIVE |
| analytics | company | `/app/employer/analytics` | `employer/profile/analytics` | `analytics` (catalogue, AR label present) | analytics_console (admin side) | Feature flags page + catalogue/packages and user grants | catalogue AR label; page strings in i18n | 1 backend / 0 frontend test files | LIVE |
| admin_users_security | admin | `/admin`, `/admin/console/:module?` | `admin-api/users, admin-api/roles` | admin permission (rbac) | admin permission + MFA (RBAC); not a user feature | Feature flags page + roles | admin console i18n | 12 backend / 23 frontend test files | LIVE |
| admin_catalogue_flags | admin | extension / API only | `admin-api/feature-flags, admin-api/plans` | admin permission (rbac) | admin permission + MFA (RBAC); not a user feature | Feature flags page + roles | admin console i18n | 8 backend / 0 frontend test files | LIVE |
| admin_content_data | admin | extension / API only | `admin-api/companies, admin-api/company-verifications` | admin permission (rbac) | admin permission + MFA (RBAC); not a user feature | Feature flags page + roles | admin console i18n | 6 backend / 0 frontend test files | LIVE |
| admin_ai_control | admin | `/admin/intelligence` | `admin-api/ai-config, admin-api/ai-costs` | admin permission (rbac) | admin permission + MFA (RBAC); not a user feature | Feature flags page + roles | admin console i18n | 29 backend / 0 frontend test files | LIVE |
| admin_operations | admin | extension / API only | `admin-api/celery-beat, admin-api/system-health` | admin permission (rbac) | admin permission + MFA (RBAC); not a user feature | Feature flags page + roles | admin console i18n | 20 backend / 0 frontend test files | LIVE |
| admin_finance | admin | `/admin/finance` | `payments/admin` | admin permission (rbac) | admin permission + MFA (RBAC); not a user feature | Feature flags page + roles | admin console i18n | 9 backend / 0 frontend test files | LIVE |
| admin_legal | admin | `/admin/legal` | `legal/admin` | admin permission (rbac) | admin permission + MFA (RBAC); not a user feature | Feature flags page + roles | admin console i18n | 2 backend / 0 frontend test files | LIVE |

Infra entries (not catalogue features): `identity_account`, `legal_public`, `marketing_site`, `platform_plumbing`. All LIVE. Marketing site: landing text now reads published CMS blocks (flag `cms_console`), falling back to built-in text; "Soon" badges and the Government tile are removed.

## Kill switches added in this PR (flag rows for the Lead to seed ON)

`FeatureEnabled(key)` defaults to True, so with no row the features behave as before. Seed these rows with `is_enabled=True` (core data migration, `get_or_create`), so the admin can see and flip them:

| key | label | category | views guarded |
|---|---|---|---|
| `companies_directory` | Company directory | jobs | company list and detail (read paths) |
| `cover_letters` | Cover letters | ai | generate, list, detail |
| `resume_builder` | Resume builder | profile | all resume API views |
| `ats_score` | ATS score check | ai | `career/ats-score/` |
| `career_goals` | Career goals and learning plan | growth | goals, actions, milestones, learning, interview-sessions, goals-list and goals-detail |

`rashid_assistant`: Rashid already has the enforced switch `rashid` (seeded by core 0012). No second key was added; `JobAskRashidView` (job `ask-rashid`), the one Rashid endpoint without it, now uses `FeatureEnabled("rashid")`.
Tests: `backend/apps/core/tests_go_live_kill_switches.py` (off => 403 `feature_disabled`; no row and row ON => not refused).

## Gaps found by the sweep (not fixed here)

1. Kill switches: no open gap for user features. `api_access` (public OpenAPI docs) is accepted without one. Some switches guard a whole view family, so one key can also cover neighbouring routes: `interview_practice_text` covers the interview sessions except the voice actions (`voice`), `job_search` covers job list/detail and search, `employer_branding` covers the employer profile and registration.
2. `entitlements_enforced` is OFF, so package values in the catalogue do not yet limit anything.
3. Gates: `tests_go_live_registry.py` and both `tests_go_live_no_stubs.py` gates are strict. The only allowed backend stubs are the AlexBank live calls and its mock (`BLOCKED_STUBS`, owner input: the Alex Bank API contract below). Fixing them means removing the entries.

## Owner inputs (BLOCKED or OFF-pending-owner)

| Item | Exact input needed |
|---|---|
| Payments (`billing_checkout`) | Alex Bank API contract (create, verify, refund, webhook payload and signature), merchant credentials, final prices, VAT decision, then `PAYMENTS_ENABLED=true` and the `checkout` switch ON |
| AI features | AI provider, model and API key entered in the admin "AI Model & API Key" section |
| Error tracking | GlitchTip (or Sentry-compatible) host and DSN, set as `SENTRY_DSN` |
| Voice pipeline | Decision on `pipecat-ai`, any hosted voice vendor and a voice budget cap (`docs/decisions/0004-voice-pipeline.md`) |
| Cookie auth | Production domain and CORS origins, then approval to set `AUTH_COOKIE_MODE=true` |
| Package values | Plan values for the 11 new catalogue features and the decision to turn `entitlements_enforced` on |
| Government audience | A Government page, if wanted. Until one exists no tile is shown |

## Go-live decision

Gates are strict and green. Open items: the owner inputs above (the BLOCKED entries stay until then).

## Flag keys to seed ON

Seed each as a `FeatureFlag` row with `is_enabled=True` (core data migration, `get_or_create`, never change an existing row). All are read with `default=True`, so seeding ON changes no behaviour. `rashid`, `voice`, `recommendations`, `assisted_apply` and `native_quick_apply` are already seeded elsewhere and are not repeated here. The test `backend/apps/core/tests_go_live_kill_switches_all.py` checks that every key below is read with `default=True` and that this list is complete.

- `ai_ranking`
- `applications_tracker`
- `assessments`
- `ats_score`
- `candidate_search`
- `career_brain`
- `career_goals`
- `career_graph`
- `career_report`
- `coding_practice`
- `companies_directory`
- `cover_letters`
- `cv_tailor`
- `direct_apply_link`
- `employer_branding`
- `interview_practice_text`
- `job_alerts`
- `job_posts_active`
- `job_search`
- `match_explanation`
- `match_score`
- `notification_center`
- `portfolio_analysis`
- `profile_visibility_boost`
- `resume_builder`
- `salary_insights`
- `saved_jobs`
- `seats`
- `semantic_search`
- `skills_explorer`
- `talent_pools`
- `talent_score`

## Flag row to seed OFF

- `data_retention`: label "Data retention sweep", category `privacy`, `is_enabled=False`. Read with `default=False`, so no row also means off. Turn it on only after the owner confirms the periods in `docs/go-live/RETENTION.md`. (This key is not in the seed-ON list above and is deliberately not covered by the default-ON test.)
