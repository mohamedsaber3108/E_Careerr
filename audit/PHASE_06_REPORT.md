# Phase 06 report: job experience and easy apply

Spec: `06-job-experience-easy-apply`. Everything new is behind the flag `new_job_page` (default OFF; no flag row means off).
Task 1 is in PR 118 (branch `ecareer/06-job-page`). Tasks 2 to 7 are on `ecareer/06-job-page-2`, stacked on it.

## Done

| Task | What | Where |
|---|---|---|
| 2 | AI summary per job and language, cached in `JobAISummary`, built once by a worker through `apps.intelligence.gateway` (task `fast`). Skipped when the gateway is off or has no route for `fast`. Page shows it with an AI label; the original description stays collapsed. | `apps/jobs/job_summary.py`, `tasks.py`, `JobSummary.tsx` |
| 3 | `GET /api/v1/search/grouped/`: "Ready to apply now" (all skills matched, score 60 or more, `can_apply_direct`), "One skill away", "Next step in your path" (title fits a target role). Each job appears once. Scores from `UnifiedMatchingEngine`. | `apps/search/grouped.py`, `grouped_views.py`, `GroupedJobs.tsx`, mounted in `pages/Jobs.tsx` when no filter is set |
| 4 | On-platform jobs: one-click Quick Apply button into the existing form; server kill switch `native_quick_apply` (free, default on). External jobs: review, prepare (existing `assisted_apply` endpoint), then a plain link to the verified URL (`applyHref`, i.e. `can_apply_direct`). The platform never submits. | `ApplyAssistPanel.tsx`, `JobSubmitApplicationView` |
| 5 | Extension for Workable, SmartRecruiters, Teamtailor, Recruitee: shared `ats-common.js`, per-ATS `ats-selectors.js`, `content-ats.js`, manifest content scripts and host permissions (permissions stay `storage`, `activeTab`). Never submits, never overwrites typed values, only fills values the profile has. Fixture tests on saved HTML. | `browser-extension/**`, `frontend/src/extension/__tests__/atsFixtures.test.ts` |
| 6 | `ApplyClick` rows for signed-in users on tracked Apply clicks (only for `can_apply_direct` jobs). A worker task 2 hours later creates one in-app notification "Did you finish applying?". `POST /jobs/<slug>/apply-followup/` records the answer; "Yes" creates the `JobApplication` through the existing quick-apply service. Answers are private to the user. | `apps/jobs/apply_tracking.py`, `ApplyFollowUp.tsx` |
| 7 | axe-core check of the new parts in EN and RTL AR (no violations), this report. | `a11y.test.tsx` |

## Not done / limits
- **Lighthouse >= 85**: not measured. It needs a built app in a browser; this host has none. Run Lighthouse on `/app/jobs/<slug>` with the flag on.
- **Colour contrast and page-level axe rules**: jsdom cannot compute them. Check in a browser in light and dark.
- **Workday and iCIMS** extension support: not in this package (the task named four other ATSs).
- **Extension selectors** were written against fixtures made from the vendors' public markup conventions. They need one manual run on a live posting per ATS (`browser-extension/MANUAL_QA_TEST_PLAN.md`).
- **`assisted_apply` per-plan limit**: only the on/off switch exists today. The limit needs spec 07 entitlements.
- **Admin control of `native_quick_apply`**: the key works through the existing feature-flag system, but no `FeatureFlag` row is seeded (a core migration is not mine). Create the row in the admin flags page to get a visible switch.
- The job detail request is sent without sign-in (`auth: false`, unchanged), so per-user overrides of `new_job_page` do not reach the page; the global flag does.
- `axe-core` is a transitive dependency; add it to `devDependencies` when someone can run `npm install`.

## Migrations
`jobs/0020_ai_summary_apply_click.py`: creates `JobAISummary` and `ApplyClick` (both new tables, additive). `makemigrations --check` reports no changes.

## Tests run
- Backend: `apps/jobs` (all) + `apps/search/tests_grouped.py`: 228 passed, 1 skipped. Also `tests/integration/test_features.py`, `apps/jobs/tests_can_apply_direct.py`: pass. Earlier run with `apps/search/tests_facets.py` and `apps/core/tests_flags.py`: pass.
- Frontend: `src/components/job-page`, `src/pages/__tests__`, `src/extension`: all pass; `tsc --noEmit -p tsconfig.app.json`: clean.
- Not run: Playwright e2e, Lighthouse, any live ATS page, Celery with a real broker.

## How to verify
1. Create flag `new_job_page` and switch it on. Open a job page: summary appears after the worker has built it (needs an AI route for task `fast`).
2. Signed in with a profile: `/app/jobs` shows the grouped sections above the list.
3. Open an external job, press the employer link, wait 2 hours (or run `send_followup(<click id>)`), open the notification link, answer.
4. Load `browser-extension/` unpacked and follow the QA plan on one posting per ATS.

## Roll back
Switch `new_job_page` off (everything new disappears; `apply/` still tracks clicks quietly). Full revert: revert the branch; the two new tables stay empty and unused (remove with a later migration if wanted).

## Decisions needed from the owner
- AI provider, model and key for task `fast` (summaries do not run without it).
- Whether "Ready to apply now" should use 60 as the minimum score.
- Design acceptance before switching `new_job_page` on.
