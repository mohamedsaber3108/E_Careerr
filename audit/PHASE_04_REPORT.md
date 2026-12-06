# Phase 04 report: candidate and company administration (tasks 2, 3, 4, 6, 7)

Branch `ecareer/04-candidate-company-admin-2`, from `development` (task 1, PR 119, already merged). Task 5 (CMS) belongs to another package and is not covered here.

## Done
| Task | What now exists | Evidence |
|---|---|---|
| 2 Partial or broken | Quick-apply `prepare` and `record` looked the job up with the public uuid from the URL against the integer `id`, so they failed for every job. They now use `uuid`. The three employer endpoints that returned `str(e)` on an internal error (quick-apply x2, insider connections) now log the exception and return a fixed message (REMAINING.md row "Quick-apply endpoints return str(e)"). Matrix rows "no verify/suspend actions audited" for companies and users were closed by task 1 and spec 01 task 7. | `apps/employers/tests_error_text.py` (4) |
| 3 Candidates | `GET admin-api/candidates/drop-offs/?flag=no_cv_3d,no_apply_14d,inactive_30d` (counts and paged rows), `GET candidates/<id>/` (profile, skills, CV status and versions, applications, alerts, interviews, talent score, goals, active flags; a section that fails reads null), `POST candidates/<id>/nudge/` (one in-app message in English and Arabic, once per kind per 7 days, reason and audit row in one transaction). Employer and staff accounts answer 404. Console module "Candidates". | `apps/core/tests_admin_candidates.py` (7), `CandidatesModule.test.tsx` (3) |
| 4 Companies | `GET admin-api/companies/<uuid>/overview/`: team (owners, members, pending invites, active seats), jobs by status and expired, applicants by stage (counts only, no identities), plan and usage, listing quality score 0-100, median response time, hiring funnel. Shown in the Companies module as "Company insights". | `apps/core/tests_admin_company_overview.py` (5), `CompaniesModule.test.tsx` (3) |
| 6 Upgrades | Nothing to build in this package. `audit/discovery/EXTENSIONS_PROPOSAL.md` lists no browser-extension item and no candidate or company item. Its ranks 1-4 and 9 belong to specs 01, 01b and 09; 5 to spec 02; 6 to spec 07; 7 to spec 03. | read of the file |

## Decisions and definitions
- Permissions added to `rbac.PERMISSIONS` (with Arabic labels): `candidates.view`, `candidates.manage`, `employers.view`. Bundles: `support_agent` gets both candidate codes, `employer_verifier` gets `employers.view`. All three are in the Level 2 admin bundle automatically. Candidate and company codes are separate.
- Switches, read with default OFF (a missing row means off, on the API and in the console menu): `candidate_admin`, `company_admin_insights`.
- Drop-off rules: no CV = joined 3+ days ago with no CV file on either profile model and no resume. No apply = joined 14+ days ago with no application. Inactive = last sign-in (sign-up date when never signed in) 30+ days ago. Active job seekers only.
- Listing quality (fixed weights): description 300+ chars 25, requirements 100+ chars 20, salary range 20, verified apply link 25, location 10.
- Step-up: not required for the nudge (low risk, rate limited, audited) or the read endpoints. Task 1 actions already require it.

## Migrations
`employers 0010_jobapplication_first_response_at` (nullable field, set once by `JobApplication.save` when the status first leaves `applied`). Older applications stay empty: no earlier timestamp exists, so the response-time figure counts only new responses and says so in the response. `employers 0011` and `users 0006` were not needed. `makemigrations --check`: no changes.

## Routes
+3 candidate routes, +1 company overview route. `test_route_permissions.py` count 102 -> 106.

## Tests run
| Check | Result |
|---|---|
| `apps/employers` + new admin tests + route permissions + permission map + authz matrix | 2760 passed |
| `apps/core` custom roles, admin users, companies, route permissions | 2608 passed |
| `npx vitest run src/pages/admin` | 56 passed |
| `npx tsc --noEmit -p tsconfig.app.json` | no errors |

## Not done
- Task 1 gaps outside the matrix rows above were not re-audited here.
- AI CV feedback per user: no feedback is stored anywhere (it is computed on demand), so there is nothing to show. Needs a stored result from the CV feedback feature first.
- Education and experience are shown as stored on `UserProfile`; there is no separate experience table.
- Admin actions for company team changes (remove member, change role): read only for now.
- Company data export and candidate export kinds for the exports module (spec 01 task 8 lists only users and jobs).
- Playwright checks in AR and EN: need a seeded server.

## For the core-seeds package (no core migration was created here)
Seed these `FeatureFlag` rows, OFF: `candidate_admin`, `company_admin_insights`. Turn them on after the owner has looked at the screens.

## How to verify
Turn on `candidate_admin`, open `/admin/console`, Candidates: the three tabs show counts that match `GET admin-api/candidates/drop-offs/`. Turn on `company_admin_insights`, Companies, "Company insights" on a row.

## Roll back
Switch both flags off (hides module and answers 403). Code revert is safe: the only schema change is one nullable column.

## Decisions needed from the owner
- Whether the nudge text (fixed, bilingual) is acceptable, and whether it should also go by e-mail.
- Whether the drop-off thresholds (3, 14, 30 days) are final.
