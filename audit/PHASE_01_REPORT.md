# Phase 01 report: admin foundation

Branches (both from `origin/main` 2b096f8 line, nothing pushed to main):
- `ecareer/feat-admin-permission-gate`, PR 79: tasks 1.1 to 1.3, 2.1, 2.2 (roles, permission gate, staff MFA, step-up).
- `ecareer/feat-feature-kill-switches`, stacked on PR 79: tasks 2.3, 4, 5, 6, 7, 8 and the CI proposal. Merge PR 79 first.

## Done (each item has tests)
| Task | What now exists | Evidence |
|---|---|---|
| 1.1 Catalogue | Permission codes grew from 18 to 24 (added finance.manage, pricing.manage, notifications.manage, admin.copilot, approvals.decide, exports.run). Arabic labels for every code. Role templates: Career Operations Manager, Pricing Manager, QA Operator added to the existing bundles. `seed_role_templates` makes editable copies. | `rbac.py`, `tests_custom_roles.py` |
| 1.2 Gate | Every endpoint that used `IsAdminRole` is now decided by the catalogue (`VIEW_PERMISSIONS`, `MODULE_PERMISSIONS`). A test fails if a new admin view has no entry. Existing `role=admin` users keep access: every mapped code is in the Level 2 bundle (test). | `tests_admin_permission_map.py` |
| 1.3 Role builder | Custom roles (create, edit with versions and history, clone, activate), expiry on assignments, preview "what can this role do", reverse lookup "who has this permission". A role can only hold permissions its creator holds. Console screen included. | `custom_role_views.py`, `RolesModule.tsx` |
| 2.1 MFA | Staff TOTP without a new package (RFC 6238 vector test). Secret encrypted at rest. Sign-in has a second step. Recovery codes (single use). Replay of a used code is refused. Admin APIs refuse a staff session without the MFA claim (`mfa_required`) or without a device (`mfa_enroll_required`). A Super Admin can reset a lost device, audited. Frontend: code step on the login page, enrolment dialog. | `accounts/mfa.py`, `tests_mfa.py` (7), `MfaDialogs.tsx` |
| 2.2 Step-up | A fresh code opens a 10 minute window. Required for role changes, custom roles, refunds and decisions, transaction exports, GDPR export and delete, MFA reset, flag-sensitive grants, exports. The client asks for the code and repeats the call. | `RequiresStepUp`, `mfa.test.ts` |
| 2.3 Approvals | `ApprovalRequest`, registry of actions, requester can never approve, approver permission and requester permission re-checked at execution, expiry, audit, inbox UI. First action: `export.large`. | `approvals.py`, `tests_approvals_notifications_exports.py` |
| 3 Audit | Existing middleware audits every admin write. New writes record before/after and reason in the same transaction (503 when the audit row cannot be written). User detail shows the user's audit rows. | tests per view |
| 4 Switches | **Finding: the old flags were never read by the backend.** Now `core.flags.is_enabled` and `FeatureEnabled(key)` enforce kill switches on: rashid (REST and websocket), voice, recommendations (4 views), assisted_apply, checkout (2), admin_agent, scraping (2 tasks). Overrides per user, company, plan, audience with expiry and audit. The global switch is absolute. Migration seeds the 8 rows as ON. | `flags.py`, `tests_flags*.py` (39) |
| 5 Console | `/admin/console`: collapsible sidebar, Ctrl/Cmd+K palette (modules and user search), environment badge, alerts bell, approvals count, theme and language (RTL). Module registry shows a module only if its permission is held, its switch is on and its health probe passes. | `AdminConsole.tsx`, `moduleRegistry.ts` |
| 6 Alerts | Severity, dedupe (open rows only), acknowledge, assign, snooze, resolve with note. Producers: failed source, dead apply links in the daily check, rejected payment webhook, approvals, failed export. | `admin_notifications.py` |
| 7 Users | Directory with search, role, state, ordering, paging and saved views. Detail: overview, applications, orders, plans, feature grants, Rashid usage (metadata only), consents, sessions, notes, audit. Actions: suspend (also ends sessions), reactivate, reset e-mail, note, plan grant and revoke, feature grant and block. Staff can only be suspended by a Super Admin. | `admin_user_views.py` |
| 8 Exports | Preview count, reason, step-up, masked e-mails, watermark line, 24 h expiry, 15 minute signed link, owner-only download, audit, approval above 1000 rows. Kinds: users, jobs. | `exports.py` |
| CI | Authorization matrix and IDOR tests run inside the normal pytest step. Postgres migration job and scanners are written as a proposal for chat-3 (cannot edit workflows). | `tests_authz_matrix.py`, `docs/ci/PROPOSED_CI_CHECKS.md` |

## Not done
- Moving the old `AdminDashboard.tsx` tabs into modules. The console is new and additive; `/admin` still works. Each old tab moves in later specs (04) when it gets its upgrade.
- Docked AI chat slot in the console: waits for spec 05 and the 01b gateway. No empty placeholder was added.
- Audit tab on company and job detail pages (user page done).
- Django admin site (`/<ADMIN_URL>/`) does not require MFA. Plan: spec 09.
- Playwright test per module in AR and EN. Needs a seeded server (CI job from the proposal). Unit tests cover Arabic empty states only.
- Flag `campaigns`: no endpoint exists (the outreach module is not wired). It stays seeded and unused until spec 04 decides to wire or remove outreach.
- Saved views are stored in the browser, not on the server.
- Export kinds: only users and jobs. More kinds arrive with the modules in spec 04.

## Migrations (additive)
core 0010 custom role and expiry, 0011 feature override, 0012 seed 8 switches (data), 0013 approvals, alerts, exports, 0014 admin user note. accounts 0006 staff MFA. `makemigrations --check`: no drift.

## Tests run here
| Check | Result |
|---|---|
| Backend full suite (4 Scrapling tests deselected as in CI) | 3646 passed, 6 skipped |
| Frontend vitest | 227 passed |
| tsc (app config), vite build | pass |
| eslint on new files | 0 errors |
| bandit on core and accounts | 3 high (old MD5 cache keys, F-012), 1 medium (old), none in new code |
Not run here: Postgres, Redis, browser journeys, CI itself.

## Decisions taken (default taken, owner may change)
1. `ADMIN_MFA_REQUIRED` is ON by default in production settings. Break-glass: set `ADMIN_MFA_REQUIRED=false` in the server env and restart.
2. A staff user with no device can still sign in with a password, but admin APIs refuse until enrolment. Risk: whoever holds a staff password before the owner enrols could enrol their own device. **Enrol every staff account right after deploy.**
3. Step-up window is per user, not per browser session.
4. Export threshold 1000 rows (`EXPORT_APPROVAL_THRESHOLD`), file life 24 h (`EXPORT_TTL_HOURS`).
5. Kill switches default to ON when a key has no row (the feature is live today).

## How to verify
Backend: `pytest apps/core apps/accounts -q`. Frontend: `npx vitest run src/pages/admin src/services`. Console: sign in as an admin, open `/admin/console`, enrol the authenticator, switch `voice` off and call a voice endpoint (403 `feature_disabled`).

## Roll back
Revert the PRs. All migrations are additive. To lock nobody out during a rollout set `ADMIN_MFA_REQUIRED=false`.

## Needs from the owner
1. Confirm MFA default ON in production (decision 1).
2. Name who enrols first: the Super Admin account must enrol the moment the release is live.
3. For spec 01b: the preferred AI provider and model names. The key is typed in the admin UI only.

## How a staff member turns on two-step sign-in (right after the deploy)
Do this for every staff account, Super Admin first. It takes two minutes. Until a staff account has done it, the admin APIs answer 403 `mfa_enroll_required` for that account.
1. Open `https://<site>/login` and sign in with e-mail and password as usual.
2. Open `https://<site>/admin/console`. A window "Set up two-step sign-in" opens by itself. (It also opens from the old `/admin` page the first time an admin call is refused.)
3. In an authenticator app (Google Authenticator, Microsoft Authenticator, Authy or 1Password) choose "Enter a setup key". Type the key from the window. Any account name is fine.
4. Type the 6-digit code the app shows and press "Confirm and turn on".
5. The window shows 8 recovery codes once. Save them in a password manager. Each works one time.
6. The page reloads. From now on, sign-in asks for the code after the password. Sensitive actions (role changes, refunds, exports, AI key) ask for a fresh code and repeat the action after it is accepted.

Lost phone:
- Another Super Admin opens `/admin/console/users`, picks the user, presses "Reset authenticator". The user enrols again at next sign-in.
- Last Super Admin locked out: on the server, as the app user, run `python manage.py reset_staff_mfa --email <address> --reason "<why>"`. It is written to the audit log with actor `cli`.
- Emergency switch for everyone: set `ADMIN_MFA_REQUIRED=false` in the server environment and restart the app. Turn it back on after.

## Deploy notes added after the PR 80 judges
- Export files are now written to `EXPORT_ROOT` (default `<backend>/private_exports`, mode 0700), not under the media folder. nginx serves `/media/` to everybody (`deploy/nginx.conf`, `alias /var/www/usam/media/`), so exports must never go there. The app user must be able to create the folder. Setting `EXPORT_ROOT` inside `MEDIA_ROOT` makes the export fail on purpose.
- Payments stay OFF twice over: the `checkout` switch is seeded OFF and `PAYMENTS_ENABLED` must be true. Turn both on to take payments.
- Exports: 5 requests per hour per user (`admin_exports` rate) and at most 3 waiting or running (`EXPORT_MAX_PENDING`).
- The step-up error code is `step_up_required` (the judges wrote `mfa_step_up_required`).
