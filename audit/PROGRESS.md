# E-Career progress tracker

Updated after every merge. Counts are top-level tasks in `.kiro/specs/*/tasks.md` (104 tasks in total).
A task counts as done when its code and a test are on `main` and, where the task needs it, it was checked on the live server.

Live on jobs.usamif.com since 2026-12-07 16:50 UTC: `b68394e` (= main `817016e`, tag `release-2026-12-07b`).
Deploy result: 12/12 smoke checks, 39 additive migrations, direct-apply gate passed, `native_quick_apply` ON, `entitlements_enforced` OFF, payments OFF.

| Spec | Done / total | % | Left |
|---|---|---|---|
| 00 audit and discovery | 10 / 10 | 100 | |
| 01 admin foundation | 9 / 9 | 100 | |
| 01b AI model and key | 8 / 8 | 100 | Owner enters the provider key in the console |
| 02 direct apply links | 8 / 8 | 100 | Live gate: 8078 jobs with Apply, all verified, 0 offenders; baseline saved |
| 03 scraping expansion | 11 / 11 | 100 | Tier 4/5 runners need Python 3.11+ on the server (switches OFF) |
| 04 candidate/company admin | 7 / 7 | 100 | |
| 05 Rashid brain | 8 / 8 | 100 | |
| 06 job page and easy apply | 7 / 7 | 100 | |
| 07 pricing, entitlements, payments | 13 / 14 | 93 | Task 8: one sandbox payment end to end needs PAYMENTS_ENABLED on in test mode. AlexBank TEST gateway reachable and credentials accepted (task 0 closed) |
| 08 tracking and win-back | 6 / 6 | 100 | |
| 09 monitoring, security, voice | 7 / 7 | 100 | GlitchTip DSN optional (error tracking off until set) |
| 10 go-live completeness | 9 / 9 | 100 | Live `check --deploy`: no errors |

**Overall: 103 / 104 tasks = 99%.**

## Owner follow-ups (not tasks)
- Replace the weak `SECRET_KEY` (security.W009), then restart the four services.
- Add `DJANGO_ENVIRONMENT=production`.
- Publish the new privacy version in the Legal admin (EN and AR).
- Enter the AI provider key in the AI Model & API Key section.
- After go-live: move the server to Python 3.12 (`deploy/PYTHON312_UPGRADE.md`), then Pillow 13 and the tier 4/5 runners.
- Later: Django 5.2 for the remaining DRF and Django advisories.
