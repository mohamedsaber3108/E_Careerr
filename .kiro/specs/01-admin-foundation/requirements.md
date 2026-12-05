# Requirements Document — 01 Admin Foundation

## Introduction
Turn the admin area into a control plane that manages every feature and user, built on the existing `AdminDashboard.tsx`, `components/admin/*`, `apps/core/admin_*` and `admin-api` endpoints. Adopted from the owner's admin spec (#[[file:docs/kiro-plan/reference/USAM_Super_Admin_Control_Plane_Master_Spec.md]] §3–6, §17, §20–21, §26) **excluding** anything USAM-specific (education, freelancing, kids, communities, cross-product identity, USAM branding).

## Requirements

### Requirement 1 — Shell and module registry
**User Story:** As an admin, I want one consistent, fast dashboard, so that I can run the whole platform from it.
#### Acceptance Criteria
1. THE admin shell SHALL provide a collapsible sidebar, global search + command palette (Ctrl/Cmd+K), environment badge, notification bell, approvals inbox, docked AI chat slot, Dark/Light, Arabic/English with real RTL.
2. Admin modules SHALL register in a module registry; a module SHALL appear only WHEN its feature flag is on AND the user holds its view permission AND its backend health check passes.
3. `AdminDashboard.tsx` SHALL be split into modules under `frontend/src/pages/admin/` incrementally; each existing tab keeps working until its module replacement passes tests.

### Requirement 2 — Roles and permissions
**User Story:** As the super admin, I want custom roles from a permission catalogue, so that each staff member only does their job.
#### Acceptance Criteria
1. THE system SHALL store permissions as resource × action × scope (e.g. `jobs.publish.all`, `sources.run.assigned`, `payments.refund.lt_threshold`) in a catalogue with human-readable descriptions (AR/EN).
2. THE super admin SHALL create, clone, version and expire custom roles, preview "what can this role do?" and look up "who has this permission?".
3. Built-in editable templates: Super Admin, Career Operations Manager, Scraping Operator, Company Verification Agent, Support Agent, Finance Operator, Analyst, QA Operator, Pricing Manager.
4. EVERY admin API endpoint SHALL enforce permissions server-side; hiding a button is never authorization.
5. Candidate, company and staff permissions SHALL never mix.

### Requirement 3 — MFA, step-up and dual approval
#### Acceptance Criteria
1. WHEN a staff user signs in THEN the system SHALL require TOTP MFA (django-otp or equivalent).
2. Sensitive actions (bulk export, role escalation, refunds above threshold, price changes, mass publish/delete, heavy scraping config, payment settings) SHALL require step-up re-authentication.
3. WHERE dual approval is configured, the requester SHALL NOT approve their own request; approval SHALL re-check permissions at execution time.

### Requirement 4 — Audit log
#### Acceptance Criteria
1. EVERY admin write SHALL record actor, time, IP, action, target, before/after diff, reason.
2. Audit entries SHALL be append-only and searchable; visible on each user/company/job detail page.

### Requirement 5 — Feature flags and kill switches
#### Acceptance Criteria
1. THE admin SHALL turn any feature on/off globally, per audience, per plan, per company or per user: scraping, Rashid, voice, recommendations, assisted apply, checkout, campaigns, admin AI agent.
2. WHEN a kill switch is off THEN the backend SHALL refuse the feature's endpoints with a clear message and the UI SHALL hide or disable entry points.

### Requirement 6 — Notifications and approvals inbox
#### Acceptance Criteria
1. THE system SHALL raise admin notifications with severity (info/warning/high/critical), dedupe repeated alerts, and support assign / acknowledge / snooze / resolve with notes.
2. Categories: payments, users, scraping/source failures, broken apply links, technical health, security, AI budget/failures, approvals.
3. A single approvals queue SHALL show context, risk, affected records, requester and expiry.

### Requirement 7 — Users directory and detail
#### Acceptance Criteria
1. THE admin SHALL search/filter candidates, companies, team members and staff with server-side pagination and saved views.
2. The user detail page SHALL show overview, profile, CVs, applications, activity timeline, plan & entitlements & grants, payments, Rashid usage (metadata only), consents, sessions, notes, audit.
3. Actions: suspend/reactivate, send password reset (never view passwords), grant/revoke plan or feature with reason + expiry, add note — all audited.

### Requirement 8 — Data exports
#### Acceptance Criteria
1. Exports SHALL require a reason, show a preview count, run asynchronously, mask sensitive fields, watermark, use expiring links, and be audited; above a threshold they need approval.
