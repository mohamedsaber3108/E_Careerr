# Phase 00 report: audit and discovery

Branch: `ecareer/chore-audit-phase-00-main` (from `origin/main` 5f82a0f). Measurements were taken on `origin/development` 027d827; `git log origin/main..origin/development` is empty, so main contains all of it. Fix branch: `ecareer/fix-quick-apply-main`. Nothing pushed yet.

## Done
- Spec files, steering and plan docs added to the repo (`.kiro/specs`, `docs/kiro-plan`). Steering folder stays git-excluded.
- Scope file (local only, destructive flags off) and owner checklist in `.audit/` (git-ignored).
- Route inventory from the Django resolver (1269 routes) and frontend call check (259 calls).
- Five discovery documents, design tokens, extensions proposal in `audit/discovery/`.
- Baseline run: tsc, eslint, build, vitest, pytest, bandit.

## Not done (and why)
- Playwright journeys, IDOR matrix, Schemathesis, migrations from zero on Postgres, limits tests, 200-job redirect sample: need Postgres, Redis, a seeded DB and a browser server. Not available on this host. Run them in CI or on staging.
- gitleaks, trivy, osv-scanner, syft, semgrep, knip, depcheck, madge: not installed here. Recorded as not-tested.
- P0/P1 fixes: only F-001 fixed. F-003, F-006, F-007 are planned inside specs 01, 01b, 09 where their design lives.
- `.audit/reports/00` to `13`: not written as separate files. This report and `audit/discovery/*` hold the content.

## Results
| Check | Result |
|---|---|
| tsc | pass |
| eslint | 0 errors, 335 warnings |
| vite build | pass |
| vitest | 211 pass |
| pytest | 2976 pass, 4 fail (known, CI deselects), 6 skip |
| bandit | 100 issues, none exploitable shown |

## Migrations
None.

## How to verify
Open `audit/discovery/*`. Rerun: `python .audit/tests/routes_inventory.py` and `fe_api_match.py` (set a throwaway `FIELD_ENCRYPTION_KEY`).

## Roll back
Revert the commits. They add docs only, plus a one-line frontend fix.

## Decisions needed from you
1. Remove the "Coming soon" Government tile, or give it a target (spec 10).
2. Restrict public API docs (`/api/docs/`) in production? Default taken, owner may change: yes, restrict.
3. Test accounts and a staging URL, if you want the dynamic checks (see `.audit/state/owner-checklist.md`).
4. Payment gateway docs for spec 07 (MPGS code exists; AlexBank live path is a stub).

## Conflict to resolve before push
The pack says "never git push". You asked me to upload to GitHub. Workspace rules allow only a feature branch push to origin, never to main or development. I will push feature branches only, after the specs you approve, and open PRs to `development`.
