# E-Career progress tracker

Updated after every merge. Counts are top-level tasks in `.kiro/specs/*/tasks.md` (104 tasks in total).
A task counts as done when its code and a test exist on `development` or on the batch-5 integration branch.
Status is measured against code and tests on the branches (read-only count, 2026-12-06 15:58 UTC), not against the tasks.md checkboxes.

Last release on main: `release-2026-12-06b` = `8bf3fc2` (batch 4, PR #144 via release PR #146). Deploy of 8bf3fc2 not yet confirmed by the owner.
Waiting to merge: batch 5 (`ecareer/integration-batch5`, P01-P11 work since #144).

| Spec | Done / total | % | Left, and the owner input needed |
|---|---|---|---|
| 00 audit and discovery | 7 / 10 | 70 | Task 4 supply-chain scanners (in progress); task 5 role crawl + API contract run; task 6 Postgres from-zero migrate (CI) |
| 01 admin foundation | 9 / 9 | 100 | |
| 01b AI model and key | 8 / 8 | 100 | Owner types the provider key in the console |
| 02 direct apply links | 6 / 8 | 75 | Tasks 1 and 8: baseline and gate run on the production database (`direct_apply_report`, `direct_apply_gate --strict`) |
| 03 scraping expansion | 10 / 11 | 91 | Task 8: owner approves or rejects ScrapeGraphAI / Browser Use and the tier-4 AI key |
| 04 candidate/company admin | 7 / 7 | 100 | |
| 05 Rashid brain | 8 / 8 | 100 | AI route and key are the owner's |
| 06 job page and easy apply | 6 / 7 | 86 | Task 7: Lighthouse >= 85 needs a browser run |
| 07 pricing, entitlements, payments | 11 / 14 | 79 | Tasks 0, 8: AlexBank API docs + sandbox credentials (or MPGS); task 13 payment browser spec (in progress) |
| 08 tracking and win-back | 6 / 6 | 100 | Owner: win-back discount offers, PostHog decision |
| 09 monitoring, security, voice | 4 / 7 | 57 | Task 2: GlitchTip host and DSN; task 4: CI security chain needs a workflow edit (token has no workflow scope); task 6: Pipecat / voice vendor decision |
| 10 go-live completeness | 7 / 9 | 78 | Task 4: four views without a kill switch and eight unseeded flags (fixed in batch 5); task 8: full release check run |

**Overall: 89 / 104 tasks = 86%.**

## By area

| Area | Specs | Done / total | % |
|---|---|---|---|
| Admin / Super Admin | 01, 04 | 16 / 16 | 100 |
| Jobs (scraping, direct apply, job page, easy apply) | 02, 03, 06 | 22 / 26 | 85 |
| Rashid AI + model key | 01b, 05 | 16 / 16 | 100 |
| Pricing, entitlements, payments | 07 | 11 / 14 | 79 |
| Tracking, monitoring, security, voice | 08, 09 | 10 / 13 | 77 |
| Go-live checks | 10 | 7 / 9 | 78 |
| Audit | 00 | 7 / 10 | 70 |

Website/CMS and UX/UI (RTL AR+EN, mobile, a11y) have no separate spec count. Status: landing and public pages
checked (titles, hreflang, axe en/ar), contrast test 130/130, logical RTL guard test, i18n parity tests;
open: browser-only checks (real 375 px layout, Lighthouse).

## Owner items
AlexBank docs and credentials; AI provider key; GlitchTip DSN; extension store URL; MONITORING_BACKUP_MARKER_PATH;
public job pages decision; sign-up email-existence decision; verified-email rule; prices and plan-value approval;
cookie-mode domain/CORS; Pipecat; ScrapeGraphAI / Browser Use; staging URL + test accounts.
