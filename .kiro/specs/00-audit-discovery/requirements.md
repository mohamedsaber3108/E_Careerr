# Requirements Document — 00 Audit & Discovery

## Introduction
Before any development, run a full audit of E-Career using the method in #[[file:docs/kiro-plan/reference/AUDIT.md]] (profile **Standard**: phases 1–7 plus 10–11, no large load, no active DAST) and produce the Phase 0 discovery deliverables required by #[[file:docs/kiro-plan/reference/USAM_CAREER_MASTER_SPEC.md]] §1. Every existing feature is inventoried, tested and classified, and every problem found becomes a tracked finding with a fix plan. Nothing is deleted. Production is read-only.

## Requirements

### Requirement 1 — Scope and safety
**User Story:** As the owner, I want the audit to be safe and scoped, so that nothing in production breaks.
#### Acceptance Criteria
1. WHEN the audit starts THEN the system SHALL create `.audit/` (git-ignored) and `.audit/scope.yml` with `environment.kind: local`, `allowed_hosts: [localhost, 127.0.0.1]`, and all destructive flags `false`.
2. IF a target host is not local/staging THEN the agent SHALL stop and ask the owner before sending any request.
3. The agent SHALL never read or print `backend/.env` or any secret; only env var names.
4. The agent SHALL record test accounts needed (≥2 candidates, ≥2 companies with 2 team members each, 1 admin, 1 staff per role) in `.audit/state/owner-checklist.md` and create them only in the local database.

### Requirement 2 — Discovery inventory
**User Story:** As the owner, I want a complete map of what exists, so that upgrades build on reality.
#### Acceptance Criteria
1. THE agent SHALL produce the ten AUDIT.md §3.2 artifacts in `.audit/` and the five Career-spec documents in `audit/discovery/`: `PRODUCT_INVENTORY.md`, `CURRENT_ARCHITECTURE.md`, `ADMIN_CAPABILITY_MATRIX.md`, `INTEGRATION_GAP_REPORT.md`, `RISK_AND_SECURITY_AUDIT.md`.
2. `PRODUCT_INVENTORY.md` SHALL list every frontend route in `frontend/src/App.tsx` (≈60) and every backend endpoint under `/api/v1/` with: audience, data source, API, permission class, throttle, test coverage, and status `works | partial | broken | missing` backed by evidence (test run, request/response, or file:line).
3. THE agent SHALL verify every frontend API call in `frontend/src/services/*.ts` and pages matches a real backend route, method and response shape. The initial static pass found 33 calls that need verification (see #[[file:docs/kiro-plan/discovery/INITIAL_FINDINGS.md]]).
4. THE agent SHALL extract design tokens (colours, fonts, radii, shadows, motion) from `frontend/tailwind.config.ts`, `index.css` and `DESIGN_SYSTEM.md` into `audit/discovery/DESIGN_TOKENS.md`.
5. THE agent SHALL list every Celery beat schedule, management command, webhook and external service.

### Requirement 3 — Build, tests and static analysis
**User Story:** As the owner, I want measured quality, so that I know what is really broken.
#### Acceptance Criteria
1. THE agent SHALL run backend `pytest` and frontend `typecheck`, `lint`, `build`, `vitest`, and record results in `.audit/state/baseline.json`.
2. THE agent SHALL run the required AUDIT.md §5 chain where installable: gitleaks, trivy fs, osv-scanner, syft SBOM, semgrep, bandit, knip, depcheck, madge. A tool that cannot run SHALL be recorded as `not-tested` with the exact error.
3. Build or test failures SHALL become findings with severity and evidence.

### Requirement 4 — Functional, authorization and data checks (local)
#### Acceptance Criteria
1. THE agent SHALL run Playwright journeys as every role locally: signup with consent, CV build/upload, search, job detail, apply click (redirect check only), save, alerts, Rashid chat, interview practice, company register, post job, applicants, talent search, team invite, billing checkout in **sandbox/mock** provider, admin pages.
2. THE agent SHALL build an authorization matrix (role × endpoint) and test IDOR with two same-role accounts.
3. THE agent SHALL run Schemathesis against `/api/schema/` on the local server.
4. THE agent SHALL run migrations from zero on a local Postgres and check for drift (`makemigrations --check`).
5. THE agent SHALL test rate limits and plan quotas server-side (AUDIT.md §9).

### Requirement 5 — Findings, fixes and reports
#### Acceptance Criteria
1. Findings SHALL use the AUDIT.md §14 schema in `.audit/findings.json` with stable deduplication keys.
2. Critical/high findings SHALL be fixed one per branch `audit/fix-<ID>` with a regression test; medium/low go into the remediation plan.
3. Reports `00`–`13` SHALL be written to `.audit/reports/`, each with a "Not tested" section, plus `audit/discovery/EXTENSIONS_PROPOSAL.md` ranked by impact × effort.
4. THE agent SHALL never use the forbidden claims in AUDIT.md §15.
