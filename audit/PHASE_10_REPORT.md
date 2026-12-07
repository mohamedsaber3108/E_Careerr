# Phase 10 report: go-live gate (spec 10 tasks 4 to 9, package P06)

Branch `ecareer/p06-golive-landing`, base `b8ff18d`. Migrations: none.

## Spec 10 task status: 8 of 9 done

Source: `.kiro/specs/10-go-live-completeness/tasks.md` (its checkboxes are not ticked; this table is the status).

| # | Task | Status | Evidence | Owner item |
|---|---|---|---|---|
| 1 | Feature list and catalogue entries | done | `af2fa30` inventory and helper; `fb1e839` catalogue completion (11 keys added, planned keys marked); `docs/go-live/feature_inventory.json`; `tests_go_live_registry.py` | none |
| 2 | Registry completeness test | done | `b7c98ab` (first as xfail), `124e506` strict gate, `b882e7a` `go_live_inventory --check`; `tests_go_live_registry.py` passes | none |
| 3 | No-stubs scan and production startup checks | done | `daf0747`, `a290ffd` strict backend gate with the `BLOCKED_STUBS` list, `d7c9c4a` abstract bases, `4c30257` frontend gate; startup checks in `apps/core/startup_checks.py` (`tests_startup_checks.py`); `tests_go_live_no_stubs.py` passes | none (the two allowed stubs are the AlexBank items under task 6) |
| 4 | Feature-by-feature sweep and fixes | done | `c4c84c5`, `74e4729`, `c8c8026`, `c208cc5`; `tests_go_live_kill_switches.py`, `tests_go_live_kill_switches_all.py`; sweep table in `audit/GO_LIVE_REPORT.md`. `api_access` is accepted without a switch (noted there). Entitlement limits stay unenforced while `entitlements_enforced` is OFF. | Pricing approval (row 9 below) before `entitlements_enforced` goes ON |
| 5 | Pricing and billing pages from the catalogue | done | `20de652` public catalogue endpoint, `e12e7ad` pricing and usage pages rendered from it, en and ar; `frontend/src/pages/__tests__/PricingCatalogue.test.tsx` | Final prices and VAT (row 9); the page shows catalogue values that are not final |
| 6 | Owner-input features switched off and listed BLOCKED | done (the list is the deliverable; the features stay blocked) | `audit/GO_LIVE_REPORT.md` section "BLOCKED: owner items", 9 rows; `c026f47` | 1 AlexBank API contract and credentials; 2 AI provider key; 3 GlitchTip DSN; 4 extension store URL; 5 `MONITORING_BACKUP_MARKER_PATH`; 6 public job pages decision; 7 sign-up email existence decision; 8 verified-email rule decision; 9 final prices, VAT and pricing table approval |
| 7 | Production checklist, backups, error tracking, beat check | done for what code and docs can do | `6fd4f1d`, `docs/go-live/PRODUCTION_CHECKLIST.md` (17 rows), `preflight_env`, `docs/SETUP_FRESH.md`, `tests_go_live_fresh_environment.py` (beat schedule matches `config/celery.py`) | Daily backup job and off-server copy, backup restore test on staging, GlitchTip host and DSN (row 3), logrotate, nginx `X-Forwarded-Proto` |
| 8 | Full suite, Playwright per role, AUDIT.md release gate | **not done** | Only targeted runs in this package (see "Tests run"). The full backend suite, Playwright per role and the `deploy/RELEASE_CHECKLIST.md` run are integration work. | Run at integration by the Lead / CI; no owner input needed |
| 9 | `audit/GO_LIVE_REPORT.md` and hand-over | done | `4c30257`, `e96b199`, `c026f47`; the report lists every feature as LIVE, OFF-pending-owner or BLOCKED with packages, controls and tests | Read the nine BLOCKED rows and decide |

Count: 8 done, 1 not done (task 8), 0 blocked outright. Tasks 5, 6 and 7 carry owner items that do not stop the code from being done.

## Done
- Landing reads published CMS blocks (`home/hero`: eyebrow, headline, subtitle; `home/pathways`: title, subtitle) from `GET /api/v1/core/cms/blocks/`; flag `cms_console` off or no block keeps the built-in text (en and ar).
- "Soon" / "Coming soon" badges removed. The Government tile and segment are gone (no live page), and the `government_audience` switch is no longer read by the landing.
- CMS publish refuses a version missing Arabic or English content (`missing_translation`, HTTP 400).
- Kill switches (default ON, no row needed): `companies_directory`, `cover_letters`, `resume_builder`, `ats_score`, `career_goals`; Rashid uses the existing `rashid` switch (added to the job ask-rashid view).
- Round 2: every other live user feature got a default-ON switch (see the seed list at the end of `audit/GO_LIVE_REPORT.md`).
- `audit/GO_LIVE_REPORT.md` (feature sweep, blocked items), `docs/go-live/PRODUCTION_CHECKLIST.md`.
- All three gates are strict: frontend no-stubs, backend no-stubs (only the explicit `BLOCKED_STUBS` list in `backend/apps/core/go_live.py`: AlexBank live calls and its mock, with owner input) and the registry gate (inventory gaps closed: admin analytics, CMS and candidate routes, 5 beat tasks, 3 extension ATS scripts).
- `_Transition` and `_VersionAction` are abstract base classes (`abc.ABC`, `@abstractmethod`).

## Tests run
- Backend: `tests_cms.py`, `tests_go_live_kill_switches.py`, `tests_flags_enforced.py`: 77 passed. Then kill switches, no_stubs, registry, `test_route_permissions.py`, `career/tests/test_api.py`: 3429 passed, 2 xfailed (backend stubs, registry), 1 xpassed (frontend stubs, now strict). `makemigrations --check`: no changes.
- Frontend: `vitest run src/components/landing`: 14 passed. `tsc --noEmit -p tsconfig.app.json`: no errors.
- Full suite not run (integration).

## Seed for the Lead (ON)
`companies_directory`, `cover_letters`, `resume_builder`, `ats_score`, `career_goals`.

## Keeping the registry gate green
`python manage.py go_live_inventory --check` (and `--write`) regenerate and verify `docs/go-live/feature_inventory.json` from the live URL resolver, beat schedule, extension scripts, AI tasks and notification types. The mapping lives in one file, `backend/apps/core/go_live_rules.py`; the strict registry test calls the same mapping. Unmapped surfaces are listed and fail the check. See "How to keep the gate green" in `docs/go-live/STUB_SCAN.md`.

## Privacy and lifecycle (AUDIT 12.14)
- `backend/apps/accounts/gdpr_data.py` is one registry that drives both the data export and the account erasure across about 60 data categories in every app. Before, the erasure only masked the user row, one profile field and Rashid messages; cover letters, CV files, notifications, saved items, analytics links and more were left behind, and the export covered 8 areas (some silently skipped by wrong relation names).
- `tests_gdpr_lifecycle.py`: creates personal data in each place for two users, deletes one through the real endpoint and the beat task, and checks that no text, JSON or IP column anywhere contains the user's markers, that files are gone from storage, that finance rows stay with an anonymised user link, that the other user is untouched, that a failed category leaves the account re-runnable, that a legal hold blocks deletion, and that the export holds the same categories and only the requester's data. A test fails when a new model with a user link is not in the registry.
- `docs/go-live/RETENTION.md`: retention table (what, how long, where enforced) and the erasure table. Daily task `enforce_data_retention` behind the switch `data_retention` (default OFF, seed row OFF): old exports, old apply clicks, old event log rows. `tests_gdpr_retention.py`.
- Owner/counsel items are listed at the end of RETENTION.md (periods, statutory finance period, backups after restore).

## Deploy safety: required environment (AUDIT 13)
The startup check fails only on a missing or empty required name (`SECRET_KEY`, `DATABASE_URL`, `FIELD_ENCRYPTION_KEY`, `ALLOWED_HOSTS`) or a known development placeholder `SECRET_KEY`. A `SECRET_KEY` under 32 characters is WEAK: a logged warning and a Django system check warning (`core.W001`), never an error. Mock providers are still refused. `python manage.py preflight_env` (read-only, names only) prints OK, MISSING or WEAK per name and exits 1 on MISSING or a mock provider; run it in the deploy block before restarting gunicorn.

## Public marketing pages (AUDIT 13)
Pages: `/`, `/features`, `/for-individuals`, `/for-businesses`, `/pricing`, `/about`, `/contact`, `/legal`.
- **Metadata:** `frontend/src/lib/public-seo.ts` holds a unique title and description per page in English and Arabic. `frontend/src/hooks/use-public-seo.ts` sets title, description, canonical (`https://jobs.usamif.com`), hreflang en/ar/x-default (`?lang=en`, `?lang=ar`, which the theme provider now honours), Open Graph, Twitter tags, and the Organization JSON-LD on `/` only. Everything is removed on unmount.
- **Accessibility:** skip-to-content link and focusable `<main>` in `Layout`, labelled `<nav>` landmarks (navbar, mobile menu, four footer groups), one `h1` per page with `h2` section headings, labelled search input, decorative SVG and typewriter text hidden from assistive tech. Visible focus already existed (`:focus-visible` ring). Contrast: token pairs checked at AA in `PublicPagesContrast.test.ts` (light and dark); jsdom cannot judge rendered colours.
- **Contact form:** it was a mailto link only. New `POST /api/v1/core/contact/` (`backend/apps/core/contact.py`): validation, 5 per hour per IP, honeypot, mail to support with Reply-To, a staff notification (category users) so nothing is lost if mail fails, an audit row without the message text. The page posts to it and falls back to a prefilled mailto on failure.
- **Tests:** `PublicPagesA11y.test.tsx` runs axe (WCAG 2 A and AA, best practice) plus metadata, landmark, skip-link, image-alt and one-h1 checks on all 8 pages in en and ar (66 tests); `ContactForm.test.tsx`; backend `tests_contact.py` (18).

### Fake or unbacked content found and fixed
1. `HeroSection` showed a hard-coded "10+ countries" metric. Removed (no API backs it).
2. `HeroAssistant` showed a static "ONLINE / متصل" status badge. Removed (Rasheed can be off when no AI key is set).
3. `FeatureShowcase` promised "Chat 24/7". Reworded to "any time".
4. `Contact` promised "we usually reply within one business day". Removed (no SLA exists).
5. Old Index page description said "thousands of jobs". Replaced by the new description with no numbers.
No testimonials, user counts or "coming soon" text were found on these pages. The home page job, source and industry counts come from the landing API and show a dash when unknown.

## Contact messages and privacy text (AUDIT 12.14)
Contact form messages are kept 365 days (`CONTACT_RETENTION_DAYS`) and removed by `enforce_data_retention` (behind `data_retention`, OFF). An erasure (account deletion or privacy request) also deletes the messages sent from the account's email address (sender hash match), and the data export includes them. The privacy texts were checked against the erasure registry and the code: see `audit/PRIVACY_TEXT_REVIEW.md` for the mismatches fixed and the owner items.
