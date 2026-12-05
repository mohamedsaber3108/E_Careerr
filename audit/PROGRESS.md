# E-Career progress tracker

Updated after every merge. Counts are top-level tasks in `.kiro/specs/*/tasks.md`.
A task counts as done only when its PR is merged into `development` with green CI.

Last release on main: `release-2026-12-05b` = `7a27deb` (PRs 79-81, 83, 84, 86, 88-100, 105, 106).
Merged into development, not yet on main: #104.
CI on release PR #107: Backend tests, type check/build and leak scan passed.

| Spec | Done / total | % | Status | PRs | Blocker |
|---|---|---|---|---|---|
| 00 audit and discovery | 6 / 10 | 60 | in progress | #76, #77 | Tasks 4-7 need CI tools or staging + test accounts |
| 01 admin foundation | 8 / 9 | 89 | in progress | #79, #80, #81 | Task 5: old admin tabs into console modules (agent running) |
| 01b AI model and key | 7 / 8 | 88 | in progress | #83 | Task 7 waits for spec 07 entitlements (agent running) |
| 02 direct apply links | 7 / 8 | 88 | in progress | #86, #88-#91, #95, #104 | Task 8 phase report (agent running) |
| 03 scraping expansion | 5 / 11 | 45 | in progress | #93, #94, #96, #97, #99, #105 | Tasks 1, 2, 3, 10 (agent running); task 7 more connectors; task 8 optional runners |
| 04 candidate/company admin | 0 / 7 | 0 | in progress | | agent running |
| 05 Rashid brain | 0 / 8 | 0 | in progress | | agent running |
| 06 job page and easy apply | 0 / 7 | 0 | in progress | | agent running behind flag; owner accepts design before switch-on |
| 07 pricing, entitlements, payments | 0 / 14 | 0 | in progress | | Tasks 1-4 agent running; live gateway needs bank/MPGS docs and credentials; prices and VAT are owner decisions |
| 08 tracking and win-back | 2 / 6 | 33 | in progress | #100, #106 | Tasks 1, 4, 5 agents running |
| 09 monitoring, security, voice | 1 / 7 | 14 | in progress | #98, #92 | Tasks 2, 3, 5, 6, 7 agents running; task 4 needs workflow edits by chat-3; error-tracking host is an owner decision |
| 10 go-live completeness | 0 / 9 | 0 | not started | | Runs last |

**Overall: 36 / 112 tasks = 32%.**

## Live-ready after the deploy of 7a27deb
Staff permissions and MFA, kill switches, approvals, alerts, exports, user detail, `/admin/console`,
API docs locked, AI Model & API Key section with one gateway, Apply only for verified direct links,
Rashid websockets. Off by default until verified: posting-presence check, re-verification schedule,
employer resolver, robots gate, JSON-LD, near-duplicates, synthetic monitoring, event ingestion,
behaviour-based recommendations.

## Needs the owner
- Run the deploy block and send the last lines.
- AI provider and model; type the key in the console.
- Payment gateway docs and credentials; final prices and VAT.
- Staging URL and test accounts for CI-only checks.
- Error-tracking host choice (GlitchTip or other).
- Design acceptance for the new job page.
- Overlap of old liveness tasks with the new re-verification task before enabling it.
