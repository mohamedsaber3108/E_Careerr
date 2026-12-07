# Batch 5 integration gaps (go-live gate prep)

Read-only scan of the worktrees `w-p01-admin-plane` ... `w-p11-e2e-tests` (p06 is this branch) against base `b8ff18d`,
taken at about 14:55 UTC on 2026-12-06. The other branches keep moving: run `go_live_inventory --check` after each merge
(the scan script is `/home/ec2-user/.kiro/crew/scratch/4c46bf51/p06/audit_other.py`, read-only) before relying on this. Nothing was written into those worktrees.
`w-p07-ux-rtl` had no backend, route, beat or flag changes. `w-int4` was not scanned.

The scan compares each branch's new URL patterns, beat tasks, frontend routes, extension files, AI tasks, notification
types, flag keys, catalogue feature keys and view classes with the base. "No kill switch" is a heuristic: a new user-facing
view whose `permission_classes` has no `FeatureEnabled` or flag gate. Admin-only views behind `rbac.HasAdminPermission`
or `IsAdminRole` are not listed: admin features are controlled by RBAC and MFA, not by a global switch (see GO_LIVE_REPORT).

## 1. Surfaces that have no go-live rule: now mapped in this branch

Added as `PENDING_RULES` in `backend/apps/core/go_live_rules.py`. They map immediately, so the strict registry gate stays
green when the branch merges, and `go_live_inventory --write` writes each one into `docs/go-live/feature_inventory.json`
only once the surface exists in the code. No branch code was touched.

| Branch | Item | Mapped to |
|---|---|---|
| p01-admin-plane | `api/v1/core/redirects`, `api/v1/admin-api/redirects`, `.../saved-views`, `.../home` | marketing_site, admin_content_data, admin_users_security, admin_users_security |
| p02-pricing-admin | beat `purge_student_evidence`; frontend `/app/referrals` | billing_checkout |
| p03-scraping | `api/v1/admin-api/integrations`; beat `scraper.tasks.sweep_stale_jobs` | admin_operations, admin_content_data |
| p04-direct-apply | `api/v1/admin-api/apply-link-policy`; extension `ats-confirm.js`, `content-confirm.js`, `content-site.js` | admin_content_data, assisted_apply |
| p09-payments-gating | `api/v1/payments/addons`, `.../invoices`; beat `process_renewal_grace`, `reconcile_daily`, `send_renewal_reminders` | billing_checkout |
| p10-tracking-security | `admin-api/campaigns`, `drills`, `incidents`, `issues`, `scans`, `security`, `test-runs`; beat `sweep_incidents`, `resume_campaign_sends`, `build_daily_picks` | admin_operations (daily picks beat: daily_picks) |

p08-rashid-ai, p05-job-page and p11-e2e-tests added no unmapped route, beat task, frontend route, extension file, AI task
or notification type.

## 2. What is still missing (needs the owning branch or the Lead)

| Branch | File:line | Item | What is missing |
|---|---|---|---|
| p01-admin-plane | apps/core/admin_api_redirects.py:115 | view PublicRedirectsView (public, AllowAny) | no kill switch: add `FeatureEnabled("redirects", default=True)` (public read path; seed ON) |
| p02-pricing-admin | apps/payments/promotion_views.py:61 | view TrialOffersView (`PERMS`) | no kill switch: a trial offers list for users; gate with `FeatureEnabled("promotions")` (the seeded `promotions` flag) |
| p02-pricing-admin | docs/kiro-plan/pricing/pricing_catalog.yaml | catalogue feature `urgent_badge` | not in `docs/go-live/feature_inventory.json`: add an inventory entry (company kind, `in_catalogue_yaml: true`) and rules pointing at it, in the same merge as the yaml |
| p02-pricing-admin | apps/payments/catalogue_views.py:26 | flag `addon_checkout` (default False) | no FeatureFlag seed row (also read in p09 apps/payments/views.py:165): seed OFF |
| p03-scraping | apps/core/admin_api_sources.py:958, apps/scraper/pipeline/employer_resolver.py:88 | flag `job_quality_sweep` (default False) | no seed row: seed OFF |
| p03-scraping | apps/scraper/ops.py:161, apps/scraper/tasks.py:112 | flag `scraper_auto_pause` (default False) | no seed row: seed OFF |
| p04-direct-apply | apps/jobs/views.py:805 | view ApplyClickPendingView (`IsAuthenticated`) | no kill switch: add `FeatureEnabled("direct_apply_link")` (key already in the seed-ON list); ApplyClickConfirmView uses `get_permissions`, check it too |
| p05-job-page | apps/search/daily_picks_views.py:29 | view DailyPicksView | permission line has no switch, but `get()` reads `is_enabled(FEATURE, default=False)`; confirm that flag has a seed row (OFF) and appears in the seed list |
| p08-rashid-ai | apps/rashid/admin_views.py:240 | flag `rashid_kb_builder` (default False) | no seed row: seed OFF |
| p09-payments-gating | apps/payments/views.py:205, :216 | views invoice_list, invoice_detail | no kill switch: add `FeatureEnabled("billing_checkout")`-style key or reuse `checkout`; invoices of a paying user must stay readable when checkout is off, so prefer no switch and record that decision |
| p10-tracking-security | apps/analytics/views_dismiss.py:18 | flag `recommendation_dismiss` (default True) | no seed row: seed ON |
| p10-tracking-security | apps/monitoring/security_views.py:29, :43 | flag `security_console` (default False) | no seed row: seed OFF |
| p10-tracking-security | apps/monitoring/security_views.py:57 | flag `issue_center` (default False) | no seed row: seed OFF |

No new feature has a "no package assignment" gap of its own except `urgent_badge` (above): the other new catalogue-related
work in p02 and p09 reuses existing catalogue keys.

## 3. Merge hazards that touch this branch

This branch added `FeatureEnabled(<key>)` to many `permission_classes` lines and `get_permissions` returns. These files
were also edited by other branches, so expect textual conflicts there; resolve by keeping both changes:

- `apps/jobs/views.py`: p01, p04, p09
- `apps/employers/views.py`: p09, p11
- `apps/career/views.py`, `apps/resume/views.py`, `apps/skills/graph_views.py`: p09
- `config/celery.py`: p02, p03, p09, p10 (this branch adds `enforce-data-retention`)
- `apps/core/go_live_rules.py` and `docs/go-live/feature_inventory.json`: after the last merge run
  `python manage.py go_live_inventory --write` then `--check`, then `tests_go_live_registry.py` and `tests_go_live_no_stubs.py`.

## 4. Seed rows the Lead needs for the new keys (not in this branch's lists)

| Key | Seed state | Default in code |
|---|---|---|
| addon_checkout | OFF | False |
| job_quality_sweep | OFF | False |
| scraper_auto_pause | OFF | False |
| rashid_kb_builder | OFF | False |
| security_console | OFF | False |
| issue_center | OFF | False |
| recommendation_dismiss | ON | True |
| data_retention (this branch) | OFF | False |
| redirects (only if p01 adds the suggested switch) | ON | True |

The 32 default-ON keys of this branch are listed at the end of `audit/GO_LIVE_REPORT.md`.
