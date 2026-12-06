# Phase 03 report: scraping expansion and control center

Base: `origin/development` 7c3a59b. Spec 03 PRs #93, #94, #96, #97, #99, #105, #114 are merged in that base. **#125 is not in that base** (it is the branch `ecareer/03-ats-connectors-batch2`, one feature commit c470cb7 plus a merge of development); its merge state and CI were not read. The PR bodies and CI logs were not available to this work, so "tests" below are the number of test functions in the files each PR added (counted from the files), not CI pass counts. CI pass counts per PR: not measured here.

## Done
| Task | What exists | PR | Evidence (files) |
|---|---|---|---|
| 1 Source registry, admin API and UI | Registry fields on `Source`; API under `/admin-api/scraping/sources/` (list, create, edit, test, pause, resume, archive, run now), backfill, stop all; audited with `record_strict`; server-side permissions `sources.view` / `sources.manage`; backfill and stop all need a step-up code. UI: Sources module (`SourcesRegistry`, `SourcesOps`, `SourcesAnalytics`). | #114 | `apps/core/admin_api_sources.py`, `apps/core/admin_urls.py`, `frontend/src/pages/admin/modules/Sources*.tsx`, `frontend/src/services/adminSources.ts` |
| 2 Scheduling, quotas, queue, dead letter, run history | `/admin-api/scraping/quotas/`, `queue/`, `runs/`, `dead-letter/` (+ retry, dismiss). Per-source schedule is used only when the flag is on. | #114 | `apps/scraper/ops.py`, `apps/scraper/tasks.py` |
| 3 Anomaly and structure-change alerts | `check_anomalies` and `alert_structure_change` raise admin notifications. | #114 | `apps/scraper/ops.py`, `apps/scraper/change_detection.py`, `apps/scraper/tests_ops.py` |
| 4 Compliance note and robots gate | A source can be activated only with a compliance note and a passing robots.txt check when `SCRAPER_REQUIRE_COMPLIANCE` is on. Already-active sources are never deactivated by the gate. Command `check_source_robots`. | #94 | `apps/scraper/compliance.py`, `apps/scraper/management/commands/check_source_robots.py`, `apps/scraper/tests_source_compliance.py` |
| 5 JSON-LD extraction | JSON-LD `JobPosting` extractor as first step for careers pages, built with beautifulsoup4 and json. **Decision change:** `extruct` was not added (no new dependency); record in `docs/decisions/0003-jsonld-without-extruct.md`. | #96 | `apps/scraper/pipeline/jsonld.py`, `tests_jsonld.py` |
| 6 Import company boards | `manage.py import_company_boards <csv>` and, only with `--from-common-crawl`, Common Crawl discovery. Imported sources arrive paused for admin review. #105 fixes Common Crawl handling of paused sources. | #99, #105 | `apps/scraper/management/commands/import_company_boards.py`, `apps/scraper/discovery/common_crawl.py` |
| 7 ATS connectors (part) | Pinpoint and Rippling connectors with fixtures. Wired into orchestrator, strategy router, tasks and the ATS fingerprint stage. | #93 | `apps/scraper/ats/pinpoint.py`, `rippling.py`, `tests_*.py`, `tests_fixtures_*.json` |
| 9 Near-duplicate detection (part) | MinHash near-duplicate step in the deduplicator, behind `SCRAPER_NEAR_DUP_ENABLED`. | #97 | `apps/scraper/pipeline/deduplicator.py`, `tests_near_dup.py` |
| 10 Analytics endpoints and cards | `/admin-api/scraping/analytics/` and the `SourcesAnalytics` card view. | #114 | `admin_api_sources.py`, `SourcesAnalytics.tsx`, `SourcesAnalytics.test.tsx` |

## Not done, or only partly done
- **Task 7, more connectors:** Freshteam, Manatal and JOIN are in #125, not in the base. Until #125 is merged they are not available. **Response shapes of all new connectors (Pinpoint, Rippling, and the three in #125) were built from fixtures; they need a live check against a real company board before a source is switched on.** Not measured.
- **Task 8, optional tier-4 (ScrapeGraphAI) and tier-5 (Browser Use) runners:** not built. They need a dependency approval from the owner (see decisions).
- **Task 9, rest:** no review queue screen and no change to the claim flow were found in the diff of #97. Only the MinHash step exists. Not exhaustively searched; treat as not done.
- **Task 11:** this report.
- Everything new is OFF by default and has not been switched on in production.

## Migrations (all additive)
| App | Number | Name | PR | Change |
|---|---|---|---|---|
| jobs | 0018 | `source_compliance_gate` | #94 | compliance fields on `Source` |
| jobs | 0019 | `source_registry_fields` | #114 | registry fields on `Source` |
| scraper | 0002 | `dead_letter` | #114 | `DeadLetter` model |
#93, #96, #97, #99, #105: none. #125: none in its file list. `makemigrations --check --dry-run` was not run for this report (docs only).

## Flags and settings (all default OFF unless noted)
`scraper_control_center` (feature flag, console API), `SCRAPER_REQUIRE_COMPLIANCE`, `SCRAPER_NEAR_DUP_ENABLED`. Related, already in the base: `SCRAPER_USER_AGENT`, `SCRAPER_MIN_INTERVAL_SECONDS` (1.0), `SCRAPER_SLOT_DIR`. The global `scraping` kill switch is what "stop all" flips.

## Tests
Test functions added, counted from the files (CI pass counts: not measured):
| PR | File | Test functions |
|---|---|---|
| #93 | `ats/tests_pinpoint.py`, `ats/tests_rippling.py` | 6 + 6 |
| #94 | `tests_source_compliance.py` | 7 |
| #96 | `pipeline/tests_jsonld.py` | 11 |
| #97 | `pipeline/tests_near_dup.py` | 7 |
| #99 | `commands/tests_import_company_boards.py` | 7 |
| #105 | `discovery/tests_common_crawl.py` | 2 |
| #114 | `core/tests_admin_api_sources.py`, `scraper/tests_ops.py` | 15 + 16 |
| #114 frontend | `SourcesRegistry`, `SourcesOps`, `SourcesAnalytics`, `moduleRegistry` tests | test functions not counted |
| #125 | `tests_freshteam.py`, `tests_join.py`, `tests_manatal.py` | not counted; branch not merged |
Whole-suite number last recorded in `audit/PHASE_02_REPORT.md` (from `audit/PROGRESS.md`): pytest 4086 passed, 0 failed, 6 skipped, 15 deselected at 0136431. Not re-measured at 7c3a59b.

## How to verify
1. In a staging admin, open `/admin/console` > Sources with the flag `scraper_control_center` on and a role that holds `sources.view`; then a role without it (must get 403).
2. Add a source with no compliance note while `SCRAPER_REQUIRE_COMPLIANCE` is on: activation is refused with `source_not_compliant`. Add the note and a robots-allowed URL: it activates.
3. `manage.py check_source_robots` on one source.
4. Run now on one ATS source: jobs arrive, the run appears in run history, no host is hit faster than `SCRAPER_MIN_INTERVAL_SECONDS`.
5. `manage.py import_company_boards backend/apps/scraper/discovery/fixtures/sample_boards.csv`: sources appear paused.
6. Turn on `SCRAPER_NEAR_DUP_ENABLED` and check logs for near-duplicate merges on one run.
7. Press Stop all (step-up code asked): scrape tasks stop.

## Roll back
Switch off `scraper_control_center`, `SCRAPER_REQUIRE_COMPLIANCE`, `SCRAPER_NEAR_DUP_ENABLED` (env change and restart). Migrations only add columns and one table, so the old code runs on the new schema; do not reverse them unless the owner agrees. Revert the PRs if needed. Return to the previous sha as in `deploy/RELEASE_CHECKLIST.md` ("Rollback in one line") and `deploy/DEPLOY_RUNBOOK.md` section 6.

## Owner decisions needed
1. Approve the dependencies for the optional runners (ScrapeGraphAI for tier 4, Browser Use for tier 5), or say they are out of scope. Task 8 stays unbuilt until then.
2. Provide or approve a live check of each new connector against one real board per platform (response shapes are from fixtures only).
3. Confirm the JSON-LD decision (no `extruct`, `docs/decisions/0003-jsonld-without-extruct.md`).
4. Merge #125 (three more connectors) after its CI is green on a current base.
5. Whether the review queue and claim-flow polish of task 9 are wanted now.

## Addendum: wave 2 (tasks 7, 8, 9, 10)

### Done
- Task 9: `CompanyAlias` (name and domain aliases) and `CompanyIdentityConflict` (review queue) in `jobs` migration 0021. `CompanyResolutionService` now reads domain aliases and name aliases and records a conflict when two signals point at two Company rows; the stronger signal still wins at ingestion. The near-duplicate matcher (`pipeline/deduplicator.py`) treats a Company and its linked aliases as one employer. Claim flow: a domain an admin linked as an alias counts as a known company domain (still never auto-approved).
- Admin routes (flag `scraper_control_center`): `scraping/identity/conflicts/` (list), `.../<uuid>/resolve/` (link, reassign, dismiss; reason and audit row required, permission `sources.manage`), `scraping/identity/aliases/` (list, add), `scraping/source-health/` (per-source freshness, yield per run, verified-link rate). Four new admin routes.
- Sources console: new "Company identity" tab and per-source health cards under Analytics.
- Task 7: two more connectors, `gem` (api.gem.com job board) and `polymer` (api.polymer.co). Fixtures and tests; registered in orchestrator, tasks, strategy router and the ATS fingerprint stage. Response shapes come from public documentation, not a live call: confirm on first live run, like #93 and #125.

### Task 8: BLOCKED on dependency approval
Tier-4 ScrapeGraphAI and tier-5 Browser Use are not built. They need new third-party dependencies (out-of-process images with their own requirements) and, for tier 4, an AI provider key routed through `apps/intelligence/gateway`. Owner input needed: approve or reject each dependency (a record goes in `docs/decisions/`) and the provider key decision. Until then the strategy router keeps those tiers off.

### Flag rows for the Lead to seed
No new flag. `scraper_control_center` (default OFF) already gates every new route. Resolution changes in `CompanyResolutionService` apply without a flag because they only act on rows an admin created; an empty alias table changes nothing, and conflict rows are only written when two signals disagree.
