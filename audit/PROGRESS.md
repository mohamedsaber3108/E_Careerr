# E-Career progress tracker

Updated after every merge. Counts are top-level tasks in `.kiro/specs/*/tasks.md`.
A task counts as done only when its PR is merged into `development` with tests.

Development head at last update: `0136431` (all open PRs 79-100 merged).
Local checks on that head: pytest 4086 passed, 0 failed, 6 skipped, 15 deselected (Scrapling, as in CI);
`makemigrations --check` clean; tsc ok; vitest 257 passed; eslint 0 errors; vite build ok.
Release PR: [#102](https://github.com/mohamedsaber3108/E_Careerr/pull/102) development to main.

| Spec | Done / total | % | Status | PRs | What blocks it |
|---|---|---|---|---|---|
| 00 audit and discovery | 6 / 10 | 60 | in progress | #76, #77 | Tasks 4 to 7 need CI tools or a staging server with test accounts (Playwright per role, Schemathesis, Postgres migrate from zero, gitleaks/trivy/semgrep, limits tests) |
| 01 admin foundation | 8 / 9 | 89 | in progress | #79, #80, #81 | Task 5 partial: old `AdminDashboard.tsx` tabs not yet moved into console modules |
| 01b AI model and key | 7 / 8 | 88 | in progress | #83 | Task 7 (`ai_credits` usage) needs the spec 07 entitlement engine |
| 02 direct apply links | 6 / 8 | 75 | in progress | #86, #88, #89, #90, #91, #95 | Task 7 metrics endpoint in progress; task 8 report after it |
| 03 scraping expansion | 5 / 11 | 45 | in progress | #93, #94, #96, #97, #99 | Tasks 1, 2, 3, 10 are admin UI on the console (now merged, can start); task 7 is batch 1 of connectors; task 8 optional runners |
| 04 candidate/company admin | 0 / 7 | 0 | not started | | Needs the console (merged) |
| 05 Rashid brain | 0 / 8 | 0 | not started | | Needs the AI gateway (merged) |
| 06 job page and easy apply | 0 / 7 | 0 | not started | | Owner accepts the design |
| 07 pricing, entitlements, payments | 0 / 14 | 0 | not started | | Tasks 1 to 4 (entitlements) can start; live gateway needs bank or MPGS docs and credentials |
| 08 tracking and win-back | 1 / 6 | 17 | in progress | #100 | Task 3 in progress |
| 09 monitoring, security, voice | 1 / 7 | 14 | in progress | #98, #92 | Task 3 (JWT cookies) can start now that 79 is merged |
| 10 go-live completeness | 0 / 9 | 0 | not started | | Runs last |

**Overall: 34 / 112 tasks = 30%.**

## Live-ready now (after #102 and a deploy)
- Staff permission gate, custom roles, staff MFA with step-up, Django admin MFA.
- Kill switches, approvals, alerts, controlled exports, user detail, `/admin/console`.
- API docs locked to staff with MFA; `/openapi.yaml` returns 404.
- AI Model & API Key section and one AI gateway (gateway off until the Super Admin turns it on).
- Apply button only for jobs with a verified direct link on a non-aggregator host.
- Off by default, ready to switch on after checks: posting-presence check, scheduled re-verification, employer resolver, robots gate, JSON-LD, near-duplicate detection, synthetic monitoring, event ingestion.

## Remaining
Specs 04, 05, 06, 07, 10 and the open tasks listed above. Full list: `docs/closeout/REMAINING.md`.

## Needs the owner
- AI provider and model, then type the key in the console.
- Payment gateway docs and credentials (MPGS or AlexBank). Payments stay off.
- Staging URL and test accounts for the CI-only checks.
- Decision: overlap of old liveness tasks with the new re-verification task before enabling it.
- Design acceptance for spec 06.
