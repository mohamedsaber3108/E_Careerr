# E-Career go-live status report

Written after specs 00, 01 and 01b. Base: `origin/main` at `80c35f3` (PR 76 and 77 merged).
Stack head: `ecareer/feat-ai-gateway-models` at `ea9f08a` (contains PRs 79, 80, 83 work).

## Verdict

**NOT ready for go-live.** Specs 02 to 10 have not been started. The admin foundation (permissions, staff MFA, kill switches, approvals, alerts, exports) and the AI model and key gateway are built and tested. The hard go-live requirements below are not met yet.

| Hard requirement | State |
|---|---|
| Every feature wired DB to API to UI to admin | Not met. Spec 10 registry test and no-stubs scan do not exist yet. |
| Feature catalogue, packages, limits, grants | Partly. Kill switches and per-user/company grants exist (spec 01). No catalogue, package matrix or entitlement engine (specs 04, 07). |
| Prices, packages, coupons editable in admin | Not met (spec 07). |
| "AI Model & API Key" section, encrypted, write-only, one gateway | Met for the gateway and section (spec 01b). Agents are Bedrock only, voice is AWS only. `ai_credits` charge waits for spec 07. |
| No mock provider in production | Met. Startup fails if a mock switch is on with DEBUG off (PR 83). |
| No stubs, no "coming soon" | Not met. AlexBank live path is `AlexBankNotImplemented`. Scrapling tier 3 is unavailable. Government tile is hidden behind a flag, not removed. |
| Direct-apply links release gate | Not re-verified on a data sample. Spec 02 not started. |
| `audit/GO_LIVE_REPORT.md` with zero unwired features | Not written (spec 10). |

## Specs

Task counts come from `.kiro/specs/*/tasks.md` (the pack ships them all unchecked, so "done" is from my work, not the checkbox).

| Spec | Tasks | State | Done | Remaining |
|---|---|---|---|---|
| 00 audit and discovery | 17 | Mostly done | Discovery docs, route inventory (1269 routes), frontend call match (255 of 259), baseline, bandit, authz matrix, F-001 fixed | Playwright per role, Schemathesis, Postgres migrate from zero, gitleaks, trivy, osv, syft, semgrep, knip, depcheck, madge, limits tests, 200-job redirect sample. All need CI or staging. |
| 01 admin foundation | 17 | Mostly done | Tasks 1 to 4, 6 to 9 done, 5 partial | Move old `AdminDashboard.tsx` tabs into modules, docked AI chat slot, audit tab on company and job pages, Playwright per module, `campaigns` flag has no endpoints, QR code (needs a pinned `qrcode` dependency), first-enrolment hardening |
| 01b AI model and key | 8 | Done except task 7 | Tasks 1 to 6 and 8 | Task 7 (`ai_credits` charge) goes to spec 07 |
| 02 direct apply links | 8 | Not started | | All |
| 03 scraping expansion | 11 | Not started | | All |
| 04 candidate and company admin | 7 | Not started | | All |
| 05 Rashid brain | 8 | Not started | | All (non-Bedrock agents land here) |
| 06 job experience and easy apply | 7 | Not started | | All |
| 07 pricing, entitlements, payments | 14 | Not started | | All |
| 08 tracking and win-back | 6 | Not started | | All |
| 09 monitoring, security, voice | 7 | Not started | | All (non-AWS voice lands here) |
| 10 go-live completeness | 9 | Not started | | All. Final gate. |

## Branches and PRs

All PRs target `main`, not `development`. Production follows `main`, and `origin/development` is fully contained in `main`, so a PR into `development` would add nothing. Do not create duplicates.

| PR | Branch | Head | Purpose | State |
|---|---|---|---|---|
| 76 | `ecareer/fix-quick-apply-main` | `7391dff` | F-001: quick apply used GET where the API needs POST | merged |
| 77 | `ecareer/chore-audit-phase-00-main` | `3e75b4d` | Phase 00 audit docs and Government tile switch | merged |
| 79 | `ecareer/feat-admin-permission-gate` | `a2efd2d` | Permission gate on every admin view, custom roles, staff TOTP MFA, step-up, Django admin MFA | open |
| 80 | `ecareer/feat-feature-kill-switches` | `41ff15c` | Kill switches, approvals, alerts, exports, user detail, `/admin/console` | open, stacked on 79 |
| 81 | `ecareer/fix-api-docs-staff-only` | `71c2828` | `/api/docs`, `/api/schema/`, `/api/redoc/` and `/api-docs` staff plus MFA only, `openapi.yaml` moved out of `public/` | open, stacked on 79 |
| 82 | `ecareer/fix-api-docs-frontend-lock` | `f8e6b38` | Redundant, folded into 81 | open, close it |
| 83 | `ecareer/feat-ai-gateway-models` | `ea9f08a` | AI gateway, admin API and section, startup guards, single-gateway guard test | open, stacked on 79 and 80 |
| this | `ecareer/docs-status-and-runbook` | see PR | This report and `deploy/DEPLOY_RUNBOOK.md` | docs only |

Merge order: 79, 80, 81, 83, docs. Merge the parent into the child (no rebase) if main moves. Close 82.

Half-done work: none is committed. Items in "Remaining" above are not on any branch.

## Test results

| Check | Result | When |
|---|---|---|
| pytest, full stack head `ea9f08a` | 3966 passed, 6 skipped, 15 deselected, 0 failed | last full run on this head |
| pytest baseline, phase 00 | 2976 passed, 4 failed (Scrapling), 6 skipped | phase 00 |
| vitest | 246 passed in 40 files | rerun for this report on `ea9f08a` |
| `tsc --noEmit -p tsconfig.app.json` | exit 0 | rerun for this report |
| `vite build` | passed | last run on the stack |
| eslint, new files | 0 errors, warnings only | full-repo eslint not rerun on the final stack. Phase 00 baseline was 0 errors, 335 warnings. |
| `makemigrations --check` | clean | last full run |

The 4 Scrapling tests are deselected as in CI (scrapling is disabled in `backend/requirements.txt` line 71, F-002). No new failures since phase 00.

Cannot run on this host, so CI or staging only: Playwright, IDOR per role, Postgres and pgvector tests, gitleaks, trivy, osv, semgrep, load tests. Proposed jobs are in `docs/ci/PROPOSED_CI_CHECKS.md` (in PR 80). I cannot edit `.github/workflows/`.

## Migrations (all additive)

| App | Migration | Notes |
|---|---|---|
| accounts | `0006_staff_mfa`, `0007_staff_mfa_lock` | new tables and columns |
| core | `0010_custom_role_and_expiry`, `0011_feature_override`, `0013_approvals_notifications_exports`, `0014_admin_user_note` | new tables and columns |
| core | `0012_seed_core_feature_flags` | data: 8 flags ON, `checkout` OFF. `get_or_create`, reverse is a no-op |
| core | `0015_seed_government_audience_switch` | data: flag OFF. Reverse is a no-op |
| intelligence | `0002_ai_gateway` | new tables |

Reversible in the sense that no existing column or table is changed or dropped. Reversing a schema migration drops only the new tables. The two seed migrations do not remove their rows on reverse. No live data is rewritten.

## Working end to end

- Staff permission gate on every admin view, custom roles, expiry, clone, preview, holders.
- Staff TOTP MFA with login code step, recovery codes, lock after 5 wrong codes, step-up for risky actions, Django admin MFA.
- Kill switches enforced for rashid (REST and websocket), voice, recommendations, assisted_apply, checkout, admin_agent and scraping.
- Approvals queue, staff alerts, controlled exports, user detail and actions, fail-closed audit.
- `/admin/console` shell with modules: users, roles, switches, approvals, alerts, exports, AI model and key.
- AI gateway: providers Anthropic, OpenAI-compatible, Google, Bedrock. Routes, fallback, budgets with hard stop, usage, encrypted write-only key, test call. Gateway is OFF by default, so behaviour stays Bedrock with server credentials until a Super Admin turns it on.
- Staff-only API docs. Startup guards for the encryption key and mock providers.

## Partial

- Old `AdminDashboard.tsx` tabs are not behind the new console modules.
- AI gateway: agents Bedrock only, voice AWS only, no vision caller, Google embeddings unsupported (vector size must be 1024).
- Outreach (`campaigns` flag) has no endpoints.
- Findings still open: F-002, F-005 (JWT in localStorage), F-010 to F-014. Closed: F-001, F-003, F-006, F-007, F-009 (see `audit/discovery/RISK_AND_SECURITY_AUDIT.md`).

## Blocked, needs the owner

| Item | Needed |
|---|---|
| AI provider and model | Choose the provider, then type the key in the admin console (it is not an env var) |
| Payment gateway | MPGS credentials or the AlexBank spec. Payments stay off until then. |
| Playwright, IDOR, load tests | Staging URL and test accounts, and CI jobs installed by chat-3 |
| First-enrolment hardening for MFA | Decision |
| Government tile | Decision: keep hidden or build the page |
| Spec 07 | Final prices, VAT treatment, priority regions (see MASTER_PLAN decisions) |

## Stub scan (non-test code, rerun for this report)

Files matching `NotImplementedError` or "coming soon": `backend/apps/career/cv_parser_views.py` (a comment), `frontend/src/components/landing/AudienceSwitcher.tsx` (the hidden Government tile). Not counted here: `AlexBankNotImplemented` in payments, which is a real stub.

## Decisions for the owner

1. Approve the merge order and the choice of `main` as the PR base.
2. Provide the items in the blocked table.
3. Say whether to start spec 02 (direct apply links) next.
