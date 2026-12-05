# Admin capability matrix (2026-12-05, from `routes-inventory.csv`)

Legend: API = backend route exists. UI = screen exists in `AdminDashboard.tsx` or sibling pages (checked by service calls, not by browser). Gap = what spec 01 to 04 and 10 must add.

| Capability | API | UI | RBAC | Gap |
|---|---|---|---|---|
| Users list, timeline | `admin-api/users/`, `users/<id>/timeline/` | yes | `IsAdminRole` (role-wide) | no per-user suspend/ban, no role grant from here, no step-up |
| Companies list, detail, timeline | yes | yes | `IsAdminRole` | no verify/suspend actions audited |
| Roles and assignments | `roles/`, `roles/assignments/` | yes (`services/roles.ts`) | `HasAdminPermission[roles.*]` | only 6 routes use fine permissions; 93 still use `IsAdminRole` |
| Audit log | `audit/` | yes (`services/audit.ts`) | `audit.view` | writes not yet guaranteed on every admin mutation |
| Feature flags | `feature-flags/` GET/PATCH/PUT | partly | `IsAdminRole` | flags are global on/off only: no package link, no per-user/company/segment grants, no limits |
| Platform config | `platform-config/` | yes | `IsAdminRole` | no secrets section |
| Plans | `plans/`, `subscriptions/` (core app) | partly | `IsAdminRole` | duplicate of `payments.Package`: two plan systems |
| Packages, coupons, orders, refunds, ledger | `payments/admin/*` | `AdminFinance.tsx` | admin | no entitlement engine; candidate tiers "future" (INITIAL F12); no bundles/offers/trials UI |
| Scraper control | `scraper-dashboard/`, `sources/<id>/control/` | yes | `sources.manage` | source registry at scale, schedules, coverage: spec 03 |
| Job import | `jobs/template/`, `csv-import/` | yes | `jobs.import` | |
| Verification override | `verification/<job>/override/` | yes | `IsAdminRole` | no audit proof, no approval queue |
| Celery beat toggle | `celery-beat/<id>/toggle/` | yes | `IsAdminRole` | toggle not audited |
| Alerts, system health, engine health, AI costs | yes | yes | `IsAdminRole` | AI cost shows usage only; no budget or key control |
| GDPR dashboard, export, delete | `admin-api/gdpr/*`, `core/gdpr/*` | yes | `IsAdminRole` | |
| Legal policies | `legal/admin/*` | `AdminLegal.tsx` | admin | |
| Broadcast notifications | `notifications/broadcast/` | yes | `IsAdminRole` | no approval step |
| Admin AI copilot | `copilot/chat/` | yes | `IsAdminRole` | uses its own Bedrock path, not a gateway |
| **AI Model & API Key** | **none** | **none** | n/a | **missing entirely: spec 01b** |
| MFA and step-up for staff | **none** (no pyotp/otp code found) | none | n/a | spec 01 / 09 |
| CMS (pages, banners, FAQs) | none found | none | n/a | spec 04 |

Result: the admin foundation exists (roles, audit, flags, finance, scraper) but 93 admin routes are role-wide, nothing is tied to packages, and two required sections (AI key, MFA) do not exist.
