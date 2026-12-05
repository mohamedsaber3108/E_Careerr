# Requirements Document — 10 Go-Live Completeness Gate (mandatory, final)

## Introduction
The owner is launching. Every feature in the platform must work end to end, be included in packages, and be controlled from the admin dashboard. This spec is the final sweep and gate. It runs after specs 00–09 and must pass before the work is declared done.

## Requirements

### Requirement 1 — Feature registry is complete
1. THE feature catalogue (spec 07) SHALL contain an entry for EVERY user-facing capability: every route in `frontend/src/App.tsx`, every employer page, every AI capability, every notification/alert type, the browser extension, and every admin-controllable background feature (scraping, verification, recommendations, campaigns).
2. An automated test SHALL fail IF any frontend route or any non-admin API endpoint is not mapped to a catalogue feature (or explicitly marked `public_always` such as legal pages, login, health).

### Requirement 2 — Every feature wired end to end
1. FOR EACH catalogue feature, THE system SHALL have: working UI → API → service → DB, server-side entitlement check, kill switch, admin view/control, AR/EN strings, and at least one passing end-to-end or integration test.
2. THE codebase SHALL contain no production code path that raises `NotImplementedError`, returns hard-coded/fake data, renders "coming soon", or uses a mock provider. A scan test SHALL enforce this (allow-list only for tests and abstract base classes).
3. IF a feature cannot be completed without an owner input THEN it SHALL be listed as BLOCKED in the go-live report with the exact input needed; it SHALL be hidden behind its kill switch (off) rather than shown broken.

### Requirement 3 — Every feature sellable and controllable
1. EVERY catalogue feature SHALL be assignable to packages with a value (bool/limit/level) and visible in the admin feature matrix.
2. THE admin SHALL be able, for every feature, to: switch it on/off globally, include/exclude it per package, change its limits, and grant it to a user, a company, a segment or everyone.
3. The public pricing page and billing pages SHALL list every sellable feature from the catalogue (no hard-coded feature lists in the frontend).

### Requirement 4 — Go-live checklist
1. Production settings check: `DEBUG=False`, allowed hosts, HTTPS/HSTS, secure cookies, `FIELD_ENCRYPTION_KEY` set, no mock providers, Celery beat running, backups configured, error tracking connected.
2. Payment gateway live path verified in sandbox; production smoke payment performed by the owner.
3. AI key configured from the admin section and "Test connection" passes.
4. Full test suite, Playwright journeys for every role, and the AUDIT.md release-gate items pass.
5. Report `audit/GO_LIVE_REPORT.md`: every feature with status (LIVE / BLOCKED + reason), packages it belongs to, admin controls, tests.
