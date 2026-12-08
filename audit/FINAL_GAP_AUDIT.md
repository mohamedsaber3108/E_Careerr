# Final gap audit: every owner order against main `7c884d8`

Date 2026-12-08. Branch `ecareer/feat-gapaudit`, base `7c884d8` (= main).

## How this was checked

- Live sha: `GET https://jobs.usamif.com/health/` returned `{"status":"healthy","database":"ok","git_sha":"7c884d8060a9"}`. Live runs the same code as main.
- Public GETs made (read-only): `/`, `/jobs`, `/pricing`, `/robots.txt`, `/sitemap.xml`, `/favicon.svg?v=2`, `/manifest.json?v=2`, `/admin/login/`, `/admin/console`, `/health/`. No other request went to the live site. No secret, `.env` or login was used.
- Code evidence: files and tests read on this branch. **I did not re-run the existing test suites.** I ran only the new test file and `apps/emails` (75 passed). A test name below means "the test exists and its body was read", not "re-run today".
- "Live Yes" needs code on main AND something a public GET shows, or code that needs no deploy step. Where the live state depends on a server setting, an owner step or the live database, the row says so and is not marked Yes.

Public GET results:

| GET | Result |
|---|---|
| `/`, `/jobs`, `/pricing` | 200 HTML. Head has `favicon.svg?v=2`, `favicon.ico?v=2`, `apple-touch-icon.png?v=2`, `manifest.json?v=2`, `og:image` and `twitter:image` = `og-image-v2.png`, `theme-color #0A3836` |
| `/favicon.svg?v=2` | 200 `image/svg+xml`, teal `#0A3836` square with paper `#F8F6F1` "U" |
| `/manifest.json?v=2` | 200 JSON. Icons `/icons/icon-192.png?v=2`, `icon-512.png?v=2`, `icon-maskable-512.png?v=2`, `favicon.svg?v=2` |
| `/robots.txt` | 200. `Disallow: /admin/`, `/admin-api/`, `/api/`, `/accounts/`, `/ws/`; `Sitemap:` line |
| `/sitemap.xml` | 200 XML with **9 URLs: no job page and no company page** (see G1) |
| `/admin/login/` | 200. Unfold login, "USAM Jobs Admin", brand colours, light/dark/system switch, brand icon `admin_brand/usam-mark` |
| `/admin/console` | **302 to `https://jobs.usamif.com/admin/`** |

## Table 1: owner orders

| # | Order | Live | Evidence | Gap if not Yes |
|---|---|---|---|---|
| 1a | Brand icon v2: favicon | Yes | Live `/favicon.svg?v=2` 200; `frontend/public/favicon.svg`, `favicon.ico`; `frontend/src/lib/__tests__/brand-icons.test.ts` | |
| 1b | Brand icon v2: PWA icons | Yes (PNG files not fetched) | Live manifest names the three PNGs with `?v=2`; files in `frontend/public/icons/` and `apple-touch-icon.png`; built by `frontend/scripts/build-brand-icons.mjs`. The PNG URLs are not in the allowed GET list, so I did not fetch them | |
| 1c | Brand icon v2: og image | Yes (image file not fetched) | Live HTML `og:image` / `twitter:image` = `https://jobs.usamif.com/og-image-v2.png`; file `frontend/public/og-image-v2.png` | |
| 1d | Brand icon v2: admin | Yes | Live `/admin/login/` serves `admin_brand/admin.css` and `usam-mark.svg` as icon; `apps/core/static/admin_brand/` | |
| 1e | Brand icon v2: emails | **Partly** | Logo `brand/usam-jobs-email-logo.png?v=2` is in `backend/templates/emails/{welcome,password_reset,job_alert,weekly_digest}.html`. Fixed here: `apps/emails/templates/weekly_career_digest.html` and `employer_url_dead.html` had no logo and used purple and indigo (fix S1). Still without logo or brand colours: the notification email and the notification digest (inline HTML in `apps/notifications/tasks.py` lines 290 and 321) and the receipt email (`apps/payments/invoices.py` line 231) | G7: 3 inline email builders, size S (about 30 lines and 3 tests) |
| 1f | Brand icon v2: cache busting | Yes | `?v=2` on every icon link in live HTML and in the manifest; `public/sw.js` deletes old caches | |
| 2a | Old React admin console retired | Yes (routing) | `frontend/src/App.tsx:154` sends `/admin/*` to `DjangoAdminRedirect`; no route imports `AdminConsole` or `AdminDashboard` | G8: the unrouted source is still in the repo (see below) |
| 2b | Django admin is the only admin at `/admin/` | Yes | Live `/admin/login/` is Django/Unfold; `config/urls.py:29` single `admin/`; `deploy/nginx.conf` has `location /admin/`; `apps/core/tests/test_admin_every_screen.py` | |
| 2c | `/admin/console` redirects | Yes | Live GET: 302 to `/admin/`; `config/urls.py:23-25`; `apps/core/tests/test_admin_cp_proofs.py` (01-1.3) | |
| 3a | Unfold brand theme | Yes | Live login HTML: primary `hsl(178 66% 19%)` (= `#0A3836`), emerald `hsl(162 62% 46%)`, paper base `hsl(40 30% 97%)`; `UNFOLD` block in `config/settings/base.py` | |
| 3b | AR/EN with RTL | Yes (code) | `locale/ar/LC_MESSAGES/django.po` 0 fuzzy; `test_admin_ar_catalogue.py`, `test_admin_ar_render.py`, `tests_mfa_admin_enrol.py::test_pages_render_in_arabic_with_rtl`. Live login page was fetched in English only | |
| 3c | Dark / light | Yes | Live login has Light/Dark/System switch; theme saved per admin: `apps/core/admin_panels.py`, `usam_ui_theme` view, `test_admin_cp_users2.py` | |
| 3d | Mobile | Partly proved | Live login has `viewport` meta and Unfold's responsive layout. No mobile screenshot test or a11y test exists in `apps/` (M4.2, G14) | G14: no automated mobile or accessibility check, size S-M |
| 3e | Sidebar areas | Yes | `sidebar_navigation()` 8 areas in `admin_upgrade.py`; `test_admin_every_screen.py` | |
| 3f | Every model with lists, search, filters, export | Yes | `upgrade_admin_site()` wraps every registered model; `test_admin_every_screen.py`; export `apps/core/admin_exports.py` with reason, step-up, mask, watermark (`test_admin_cp_exportsec.py`) | |
| 3g | Finance read-only | Yes | `is_immutable` models in `admin_upgrade.py`; `test_admin_cp_pay.py::test_payment_records_refuse_writes`, `test_webhook_events_are_listed_read_only_and_payload_is_hidden` | |
| 3h | Secrets hidden | Yes | `is_sensitive` in `admin_upgrade.py`; `test_no_secret_shows_on_the_people_pages`, `test_key_is_not_in_the_export` | |
| 3i | Every change audited | Yes | `UpgradeMixin._audit`; `test_admin_audit_completeness.py`; audit panel on user, company, job pages (`admin_upgrade.py:455`) | |
| 3j | 2-step for all staff | Yes in code; live setting not read | `ADMIN_MFA_REQUIRED` defaults True in `config/settings/production.py`; `tests_mfa_admin_enrol.py`. Live login page shows the password step only, the code step comes after sign-in, so a GET cannot prove it. `audit/MFA_DEPLOY_NOTES.md` names `ADMIN_MFA_REQUIRED=false` as the emergency off switch | Owner can confirm the server env has no `ADMIN_MFA_REQUIRED=false` |
| 4 | Passkeys optional for staff | Yes (code); needs migration and package on the server | `docs/decisions/0006-admin-webauthn.md` "accepted, optional"; `webauthn==3.0.1` in `requirements.txt`; migration `accounts/0009_staff_security_key.py`; page `/admin/security-keys/`; tests in commit 5b05234. Live `/health/` says healthy, so the import works | |
| 5 | Card retry behind `PAYMENTS_ENABLED` | Yes | `apps/payments/dunning.py:65-71` needs flag `dunning` AND `PAYMENTS_ENABLED`; token captured only after a verified paid order (`card_retry.py`, `mpgs_confirm.py:127`); flag seeded OFF in `0015_admin_cp_pay2.py`; `test_admin_cp_cardretry.py` | |
| 6 | MPGS hosted checkout for `PAYMENTS_TEST_USERS` | Yes (code); never run against the real gateway | `apps/payments/views.py:34-50` gate; `mpgs_views.py:100,125` use `PaymentsEnabled` + `checkout` flag; `/payment/result` route in `App.tsx:150`; `test_payments_test_users.py`, `test_mpgs_hosted_checkout.py`, `test_mpgs_session_view.py`. `audit/PROGRESS.md`: "one sandbox payment end to end needs PAYMENTS_ENABLED on in test mode" is still open (spec 07 task 8) | G13: sandbox payment run is an owner step |
| 7 | Python 3.12 upgrade script | Yes (script); **not run** | `deploy/py312-upgrade.sh` (backups, new venv, drop-ins, auto rollback), `deploy/PYTHON312_UPGRADE.md`. `audit/PROGRESS.md` lists the server move as an owner follow-up. Nothing public shows the server Python version | G11: owner runs it |
| 8 | Job and company pages public and indexable | **Partly** | Routes `/jobs`, `/jobs/:id`, `/companies/:id` have no sign-in (`App.tsx:176-178`). Canonical, hreflang, Open Graph and JSON-LD are set by JavaScript (`use-job-seo.ts`), not by the server. **Live `/sitemap.xml` has no job or company URL** | G1 and G2 below |
| 9 | Expired jobs: no JobPosting JSON-LD | Yes | `use-job-seo.ts:66-69` (no JSON-LD when expired or no verified apply link); `frontend/src/lib/__tests__/job-seo.test.ts`, `pages/__tests__/JobDetail.jsonld.test.tsx` | |
| 10 | Prices as `pricing_catalog.yaml`, VAT 14% inclusive | Yes (code); live DB seeding not read | `docs/kiro-plan/pricing/pricing_catalog.yaml` `vat: rate_percent 14, display_mode inclusive`; `invoices.split_inclusive`; `test_seed_pricing_catalog.py`, `test_p09_vat_invoice_document.py`. Whether `seed_pricing_catalog` ran on the live database is not visible from a public GET | Owner: confirm the seed ran at deploy |
| 11a | Voice behind a flag OFF | **Partly** | `voice_realtime` seeded OFF (`0019`), `scraper_tier*` OFF. The base flag `voice` is seeded **ON** (`0012`: `is_enabled = key != "checkout"`), while `docs/decisions/0004-voice-pipeline.md:43` says "default off" | G5: decision, then a one-line data migration |
| 11b | 2 AI scraping tiers behind flags OFF | Yes | `scraper_tier4_ai`, `scraper_tier5_agentic` seeded False (`0019_permission_denies_and_flag_seeds.py:42-43`); `tests_flag_seeds.py`; `scraper/ai_runners.py` | |
| 12 | Library updates | Yes (one deliberate exception) | Django 4.2.30, DRF 3.17.2, cryptography 51.0.1, react-router 7.18.5, cross-spawn 7.1.1, ws 8.23.0 match `docs/decisions/0005-security-dependency-updates.md`. Pillow is pinned 11.3.0 because docling 2.31 needs `pillow<12` (commit b68394e); the record said 12.3.0. **Record fixed here (S2)** | Open by design: Django 5.2, Pillow 13, zod 4, vite 6 (record lists them) |
| 13 | Public CV folders blocked | **Unknown live** | Code: `PrivateRoutingStorage` writes new CVs, claim documents and student evidence outside `MEDIA_ROOT` (`audit/PRIVATE_MEDIA.md`). Old public copies are closed only by four nginx `return 404` lines. `deploy/nginx.conf` does not contain them; `/home/ec2-user/projects/usam-ops-status/outputs/ecareer/DEPLOY_1208.sh` step 10 adds them through `/etc/nginx/snippets/usam-batch5.conf`. The paths are not in the allowed GET list, so I could not check live. I did not add the lines to `deploy/nginx.conf` because the script's include would then duplicate them and `nginx -t` would fail | G3: owner confirms the snippet is live; moving old files needs approval (`private_media_plan` is dry-run only) |
| 14 | Invoices always on | Yes | `invoice_list` / `invoice_detail` (`payments/views.py:329-358`) have no flag. The paid-order invoice is built without a switch. Only the receipt **email** is behind `billing_receipt_email` (default off) | |
| 15 | Privacy lines EN/AR | Code Yes; **live text needs an owner step** | Texts in `apps/legal/management/commands/seed_legal.py`; `test_privacy_text_matches_registry.py`. `audit/PRIVACY_TEXT_REVIEW.md`: `seed_legal` skips an already versioned document, so the live text changes only when an admin publishes a new version in the Legal admin (listed as an owner follow-up in `audit/PROGRESS.md`). The Arabic text is marked machine translation, not reviewed | G4: owner publishes EN and AR versions |
| 16 | 12 Arabic finance labels reviewed | **Cannot verify** | No file, test or commit in the repo names a set of 12 finance labels or records a review. Arabic plan names are in the YAML; Arabic admin labels for payments models are in `admin_labels_ar.py`; `payments/tests/test_arabic_labels.py` exists | G6: the owner or Lead must name the 12 labels (size S once named) |
| 17 | `native_quick_apply` ON | Yes | Read with `default=True`; seeded ON in the core migration (`("native_quick_apply", ..., True)`); `audit/PROGRESS.md` deploy result "native_quick_apply ON" | |
| 18 | `entitlements_enforced` OFF | Yes | Seeded False; `tests_flags_enforced.py`; `audit/PROGRESS.md` deploy result | |
| 19 | Payments OFF | Yes (code default); live env not read | `PAYMENTS_ENABLED` default False (`settings/base.py:343`); `checkout` seeded OFF (`0012`); `test_checkout_off.py`. Server `.env` was not read | |

## Table 2: admin control plane, rows the old checklist called "Not done"

`audit/ADMIN_CONTROL_PLANE_CHECKLIST.md` (195 rows) counted 65 "Not done". I re-checked each against main by reading the code and the test named. The old Status column is out of date (banner added to that file).

| Old row | Now | Evidence on main |
|---|---|---|
| 01-1.1g, M4.3a theme saved per admin | Done | `admin_panels.py`, `usam_ui_theme` (`admin_upgrade.py:733`), `test_admin_cp_users2.py` |
| 01-1.2, M3.3 module gate (flag, role, probe) | Done (no "version" field) | `admin_gates.py`, `test_admin_cp_gates.py` |
| 01-2.1b, M6.1b scope and amount limit | Partly | `rbac.py:157-335`; only `sources.run` can carry a scope (`SCOPABLE`), by design: other codes do not check a scope |
| 01-2.3b, M6.3 built-in templates editable | Done | `custom_role_views.py:225` (reset and edit), `test_admin_cp_roles2.py` |
| M6.2b resource restrictions, M6.4 second approver | Done | `admin_resource_limits.py`, `admin_sensitive.py`, `test_admin_cp_roles2.py` |
| 01-4.2b audit panel | Done | `admin_upgrade.py:455`, `test_admin_cp_users2.py:212` |
| 01-7.1b saved views, 01-7.2 / M5.3 user 360, 04-3.2 company 360 (quality, response time, funnel) | Done | `admin_360.py` (`user_360`, `company_360`, `saved_view_save`), `test_admin_cp_360.py` |
| 01-8.1, M21.2 controlled exports | Done | `admin_exports.py`, `test_admin_cp_exportsec.py` |
| M5.1b PII masking, M5.2b verify email, M5.2c merge | Done | `admin_upgrade.py:732` reveal, `accounts/admin.py:295-353`, `admin_merge.py`, `test_admin_cp_users2.py` |
| 07-3.3b, 10-3.2, M8.2b grants to segments and add-ons, entitlement source | Done | `test_admin_cp_grants2.py`, `payments_entitlement_source` page |
| M8.3b batch coupons, vouchers | Done | `payments/coupon-generate/`, `voucher-assign/`, `test_admin_cp_coupons2.py` |
| M9.2 source codes, M9.3 funnel, M9.4b disputes, M9.5b dunning | Done (dunning flag OFF) | `test_admin_cp_pay2.py` |
| M10.4b, M10.5b, M10.6 | Done | `analytics/segments.py` sample and history, `winback.py:359-428`, `analytics_report_pdf` |
| M11.1b, M11.2b, M11.4, M11.5b, M13.3 | Done | `AIRedactionPolicy`, `ai_chat_history`, `ai_eval`, `test_admin_cp_ai2.py` |
| M13.2b, M13.2d | Done | `scraper/run_limits.py`, `admin_pages.py:199-236` backfill with step-up |
| M17.2b, M18.3, M18.4 | Done | `admin_notifications.py` (reopen, delivery, maintenance, known issue), `monitoring/models.py:349-381`, `monitoring/admin.py:344-359` run now |
| M19.1 | Partly | `monitoring/system_resources.py` CPU, memory, disk with alerts. Payment-webhook and email-delivery health lines were not found |
| M20.3b WebAuthn, break-glass | Done | `accounts/break_glass.py`, ADR 0006, security keys page |
| 08-4.2 PostHog record | Done | `docs/decisions/0007-posthog.md` |
| Untested rows 01-1.1b, 1.1c, 1.3, 04-3.1b, 07-4.5, 08-2.2, M6.1c, M13.1b, M13.2c, M21.3, M26 | Test now exists | `apps/core/tests/test_admin_cp_proofs.py` |
| M7.3b, M20.1 admin address as a protected setting | N/A by owner order | One URL `/admin/`; `config/urls.py:29` hard-codes it |
| 10-4.3 AI key entered and tested | **No, owner action** | The screen exists (`/admin/ai-config/`); no key is set (`audit/GO_LIVE_REPORT.md` BLOCKED row 2) |
| ST-1 `.kiro/steering/12-admin-frontend.md` | **No** | `.kiro/steering/` does not exist (`.kiro/` holds only `specs/`). The brief and the checklist both name it. No rows could be derived | G9 |
| M4.1 brand tokens, M4.2 UI quality bar | Partly | Tokens are live (login HTML above). No accessibility, contrast, reduced-motion or skeleton test found | G14 |
| 04-1.2 "audit items partial or broken are fixed" | Not re-checked | Only `audit/discovery/ADMIN_CAPABILITY_MATRIX_DJANGO.md` exists; I did not compare it row by row |

## Small fixes made in this branch

| # | Fix | Files | Test |
|---|---|---|---|
| S1 | Brand logo (`usam-jobs-email-logo.png?v=2`) added to the weekly career digest and the dead apply link email; old purple (`#667eea`, `#764ba2`) and indigo (`#4f46e5`) colours replaced by brand teal `#0A3836`, paper `#F8F6F1` | `backend/apps/emails/templates/weekly_career_digest.html`, `backend/apps/emails/templates/employer_url_dead.html` | `backend/apps/core/tests/test_final_gap_audit.py` (3 tests); `apps/emails` 75 passed |
| S2 | Decision record said Pillow 12.3.0; the pin is 11.3.0 because of docling | `docs/decisions/0005-security-dependency-updates.md` | `test_requirements_pin_pillow_as_the_decision_record_says` |
| S3 | Old checklist marked as superseded | `audit/ADMIN_CONTROL_PLANE_CHECKLIST.md` | none (doc) |

## Gaps that are not small

| ID | Gap | Size | Exact detail |
|---|---|---|---|
| G1 | Live sitemap has no job and no company pages | S to M, needs an nginx deploy | `frontend/public/sitemap.xml` (9 URLs) is served by nginx `location /` (`try_files $uri`), so Django `apps/core/seo.py` `sitemap_xml` (which lists visible jobs, up to 5000) is never reached. Fix: nginx `location = /sitemap.xml` and `location = /robots.txt` proxied to Django (about 10 lines in `deploy/nginx.conf` and the server), delete or stop shipping the two static copies. Companies are not in `seo._build_sitemap` at all: add `/companies/<slug>` for the companies the public page shows (needs the visibility rule, about 15 lines and a test) |
| G2 | Job and company SEO is client-side only | M to L | The static `index.html` has `canonical = https://jobs.usamif.com` and generic title and Open Graph for every URL. Per-job canonical, hreflang, Open Graph and JSON-LD appear only after JavaScript runs. Google runs JavaScript; link previews and other crawlers do not. A fix is a server-side or prerendered head for `/jobs/<slug>` and `/companies/<slug>` |
| G3 | CV folder block not proved live | S, owner | See row 13 |
| G4 | Privacy text not live until published | S, owner | Legal admin: new version for privacy, data-rights, sub-processors, payment-security, ai-disclosure, EN and AR |
| G5 | `voice` base flag ON versus "default off" | S, decision | If voice must be OFF: data migration setting flag `voice` to False. It would switch off batch voice interview answers that exist today |
| G6 | 12 Arabic finance labels | S, needs the list | Unidentified |
| G7 | 3 inline emails without logo | S | `apps/notifications/tasks.py` `_build_notification_html`, `_build_digest_html`; `apps/payments/invoices.py:231` `_receipt_text` |
| G8 | Old React admin source still in the repo | M | About 130 files: `frontend/src/pages/admin/**` (modules, 40 test files), `pages/AdminDashboard.tsx`, `pages/AdminFinance.tsx`, `pages/IntelligenceDashboard.tsx`, and their service files. None is routed. Deleting needs `npm test` and a check of `services/adminFinance.ts`, `adminPricing.ts`, `intelligence.ts`, `legal.ts` imports. `frontend/src/lib/admin-url.ts` and `DjangoAdminRedirect.tsx` stay |
| G9 | `.kiro/steering/*.md` missing | S, needs the file | Owner or Lead supplies `12-admin-frontend.md` or confirms it was retired |
| G10 | AI provider key not entered | owner | `/admin/ai-config/` |
| G11 | `py312-upgrade.sh` not run | owner | Run in a quiet window; then Pillow 13 and the tier 4/5 runners |
| G12 | Spec 07 task 8, one sandbox payment | owner | Needs `PAYMENTS_ENABLED` on in test mode with `PAYMENTS_TEST_USERS` set |
| G13 | Other open owner inputs | owner | Nine BLOCKED rows in `audit/GO_LIVE_REPORT.md` (AlexBank contract, GlitchTip DSN, extension store URL, backup marker path, and four decisions) |
| G14 | No automated accessibility or mobile check for the admin | S to M | No axe, contrast or viewport test in `backend/` for `/admin/` |
| G15 | Email Center in progress | n/a | `/home/ec2-user/projects/usam-ops-status/outputs/ecareer/admin-upgrade/EMAIL_CENTER.md` was written 21:53 today; it is not on main and is not an owner order in this audit |

Not checked: the live database state (flags, seeds, legal versions), the server `.env`, the live nginx file, the PNG and media URLs outside the allowed list, and the Arabic render of the live admin. Risk: Table 1 "Yes (code)" rows rely on tests that I read but did not run today.
