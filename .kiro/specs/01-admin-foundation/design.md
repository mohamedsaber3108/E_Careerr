# Design — 01 Admin Foundation

## Backend (`apps/core` + new `apps/adminplane` if cleaner; prefer extending `core`)
- Models (additive migrations): `Permission(code, resource, action, scope, label_en, label_ar, sensitive)`, `Role(name, description, version, is_template)`, `RolePermission`, `StaffRoleAssignment(user, role, expires_at, granted_by, reason)`, `AdminAuditLog(actor, ip, action, target_type, target_id, before, after, reason, created_at)` (append-only), `FeatureFlag(key, scope_type, scope_id, enabled, updated_by)`, `AdminNotification(category, severity, dedupe_key, first_seen, last_seen, count, status, assignee, entity_ref)`, `ApprovalRequest(action, payload, requested_by, approver, status, expires_at)`, `ExportJob`.
- Reuse existing: `IsAdminRole` permission class → replace internals with catalogue checks via a `HasAdminPermission("jobs.publish")` class; keep `IsAdminRole` working as a coarse gate.
- Middleware/decorator `@audited(action="...")` for admin views.
- MFA: `django-otp` + `django-otp-plugins` TOTP; enforce for `is_staff` users at JWT issuance (`apps/accounts`). Step-up = re-verify TOTP within N minutes, stored in session claim.
- Feature flag service `core.flags.is_enabled(key, user=None, company=None)` with caching and invalidation; also used by the pricing entitlement engine (spec 07).

## Frontend
- `frontend/src/pages/admin/` with `AdminShell.tsx`, `moduleRegistry.ts`, one folder per module (overview, users, companies, jobs, sources, pricing, payments, ai, notifications, approvals, monitoring, settings, audit).
- Command palette with `cmdk` (already common with shadcn) — permission-filtered results from a server search endpoint.
- i18n keys under `admin.*` in both languages.

## Migration strategy
Move one tab at a time from `AdminDashboard.tsx` into a module; route `/admin` renders the shell; old components are imported, not rewritten.
