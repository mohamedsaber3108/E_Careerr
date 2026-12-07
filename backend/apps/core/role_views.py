"""
CAR-ADM-02 step 2 / O19-11.2: give and take admin roles (rbac.py bundles).

GET  /admin-api/roles/                      roles.view   catalogue, rows, implicit holders
POST /admin-api/roles/assignments/          roles.manage {user_id, role, reason}
DELETE /admin-api/roles/assignments/<id>/   roles.manage {reason}

Rules (least privilege, no self-escalation):
- Only rbac bundles that live in AdminRoleAssignment rows can be given.
  "super_admin" (is_superuser) and "admin" (user.role) are never given here.
- Nobody changes their own roles: grant or revoke on yourself is refused,
  even for a Super Admin.
- The target must be an active user. A reason is required.
- Every grant and revoke writes an audit row with before and after
  (AuditMiddleware also logs the request itself). The row is written in the
  same transaction: if it cannot be written, the change is rolled back and
  the API answers 503, so no role change exists without its audit row.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.audit import AuditWriteFailed, record, record_strict
from apps.core.models import AdminRoleAssignment

IMPLICIT_ROLES = ("super_admin", "admin")
GRANTABLE_ROLES = [key for key in rbac.ROLE_BUNDLES if key not in IMPLICIT_ROLES]


def _fail(message: str, code: str, http_status: int, field: str | None = None) -> Response:
    errors = {"code": code}
    if field:
        errors["field"] = field
    return Response({"success": False, "data": None, "message": message, "errors": errors}, status=http_status)


_AuditWriteFailed = AuditWriteFailed


class _AlreadyGone(Exception):
    pass


def _audited(**kwargs):
    """record() never raises; here a missing row must undo the change."""
    record_strict(**kwargs)


def _body(request) -> dict:
    data = getattr(request, "data", None)
    return data if isinstance(data, dict) else {}


def _audit_down() -> Response:
    return _fail("The change was not saved because the audit log could not be written. Try again.",
                 "audit_unavailable", status.HTTP_503_SERVICE_UNAVAILABLE)


def _ok(data, http_status=status.HTTP_200_OK) -> Response:
    return Response({"success": True, "data": data, "message": "", "errors": None}, status=http_status)


def _row(a: AdminRoleAssignment) -> dict:
    return {
        "id": a.id,
        "user_id": a.user_id,
        "user_email": a.user.email,
        "role": a.role,
        "granted_by_email": a.granted_by.email if a.granted_by_id else "",
        "reason": a.reason,
        "created_at": a.created_at.isoformat(),
        "expires_at": a.expires_at.isoformat() if a.expires_at else None,
        "resource_limits": a.resource_limits or {},
    }


def clean_resource_limits(raw):
    """Return (limits, error). {"sources": [uuid], "companies": [uuid]}; every id must exist. Empty lists are dropped."""
    import uuid as _uuid

    if raw in (None, "", {}):
        return {}, None
    if not isinstance(raw, dict):
        return None, "resource_limits must be an object."
    out = {}
    for kind, ids in raw.items():
        if kind not in rbac.RESOURCE_KINDS:
            return None, f"Unknown resource kind: {kind!s}"
        if not isinstance(ids, list) or len(ids) > 500:
            return None, f"{kind} must be a list of at most 500 ids."
        clean = []
        for x in ids:
            try:
                clean.append(str(_uuid.UUID(str(x))))
            except ValueError:
                return None, f"Not a valid id in {kind}: {str(x)[:40]}"
        clean = sorted(set(clean))
        if not clean:
            continue
        if kind == "sources":
            from apps.jobs.models import Source as Model
        else:
            from apps.jobs.models import Company as Model
        found = {str(u) for u in Model.objects.filter(uuid__in=clean).values_list("uuid", flat=True)}
        missing = [c for c in clean if c not in found]
        if missing:
            return None, f"Unknown {kind} id: {missing[0]}"
        out[kind] = clean
    return out, None


class AdminRolesView(APIView):
    """Role catalogue, explicit assignments and implicit holders (read only)."""

    permission_classes = [rbac.HasAdminPermission("roles.view")]

    def get(self, request):
        User = get_user_model()
        roles = [
            {
                "key": key,
                "label": label,
                "level": level,
                "permissions": rbac.bundle_permissions(key) if key != "super_admin" else perms,
                "grantable": key in GRANTABLE_ROLES,
            }
            for key, (level, label, perms) in rbac.ROLE_BUNDLES.items()
        ]
        rows = AdminRoleAssignment.objects.select_related("user", "granted_by").order_by("user__email", "role")
        implicit = []
        for u in User.objects.filter(is_active=True, is_superuser=True).order_by("email"):
            implicit.append({"user_id": u.pk, "user_email": u.email, "role": "super_admin", "source": "is_superuser"})
        for u in User.objects.filter(is_active=True, role="admin").order_by("email"):
            implicit.append({"user_id": u.pk, "user_email": u.email, "role": "admin", "source": "user_role"})
        return _ok({
            "roles": roles,
            "assignments": [_row(a) for a in rows],
            "implicit": implicit,
            "can_manage": rbac.has_admin_permission(request.user, "roles.manage"),
            "me": request.user.pk,
        })


class AdminRoleAssignmentCreateView(APIView):
    permission_classes = [rbac.HasAdminPermission("roles.manage"), RequiresStepUp]

    def post(self, request):
        User = get_user_model()
        body = _body(request)
        role = str(body.get("role") or "").strip()
        reason = str(body.get("reason") or "").strip()
        try:
            user_id = int(body.get("user_id"))
        except (TypeError, ValueError):
            return _fail("user_id must be a number.", "bad_user", status.HTTP_400_BAD_REQUEST, "user_id")

        if role in IMPLICIT_ROLES:
            return _fail("This role is not given here.", "role_not_grantable", status.HTTP_400_BAD_REQUEST, "role")
        custom_id = rbac._custom_role_id(role)
        if custom_id is not None:
            from apps.core.models import CustomRole

            if not CustomRole.objects.filter(pk=custom_id, active=True, builtin_key="").exists():
                return _fail("Unknown role.", "unknown_role", status.HTTP_400_BAD_REQUEST, "role")
        elif role not in GRANTABLE_ROLES:
            return _fail("Unknown role.", "unknown_role", status.HTTP_400_BAD_REQUEST, "role")
        expires_at = None
        raw_exp = body.get("expires_at")
        if raw_exp:
            from django.utils import timezone
            from django.utils.dateparse import parse_datetime

            expires_at = parse_datetime(str(raw_exp))
            if expires_at is None:
                return _fail("expires_at must be an ISO date and time.", "bad_expiry",
                             status.HTTP_400_BAD_REQUEST, "expires_at")
            if timezone.is_naive(expires_at):
                expires_at = timezone.make_aware(expires_at)
            if expires_at <= timezone.now():
                return _fail("expires_at must be in the future.", "bad_expiry",
                             status.HTTP_400_BAD_REQUEST, "expires_at")
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        limits, err = clean_resource_limits(body.get("resource_limits"))
        if err:
            return _fail(err, "bad_resource_limits", status.HTTP_400_BAD_REQUEST, "resource_limits")
        # Nobody can give a role that holds a permission they do not hold themselves.
        missing = sorted(set(rbac.role_permissions(role)) - rbac.user_permissions(request.user))
        if missing:
            record(request=request, action="roles.grant", target=f"user:{user_id} role:{role}", result="denied",
                   status_code=403, reason="exceeds_granter_permissions: " + ", ".join(missing)[:300])
            return _fail("You cannot give a role that holds permissions you do not hold: " + ", ".join(missing),
                         "exceeds_your_permissions", status.HTTP_403_FORBIDDEN, "role")
        if user_id == request.user.pk:
            record(request=request, action="roles.grant", target=f"user:{user_id} role:{role}",
                   result="denied", status_code=403, reason="self_escalation_blocked")
            return _fail("You cannot change your own roles.", "self_escalation_blocked", status.HTTP_403_FORBIDDEN)
        target = User.objects.filter(pk=user_id, is_active=True).first()
        if target is None:
            return _fail("No active user with this id.", "bad_user", status.HTTP_400_BAD_REQUEST, "user_id")

        try:
            with transaction.atomic():
                # Lock the target so "before" is read in the same transaction as the write.
                # The unique (user, role) constraint decides a race: the loser gets IntegrityError.
                target = User.objects.select_for_update().filter(pk=target.pk, is_active=True).first()
                if target is None:
                    return _fail("No active user with this id.", "bad_user", status.HTTP_400_BAD_REQUEST, "user_id")
                before = sorted(rbac.user_roles(target))
                a = AdminRoleAssignment.objects.create(
                    user=target, role=role, granted_by=request.user, reason=reason[:300],
                    expires_at=expires_at, resource_limits=limits
                )
                _audited(request=request, action="roles.grant", target=f"user:{target.pk} role:{role}",
                         result="allowed", status_code=201, reason=reason[:500],
                         before={"roles": before}, after={"roles": sorted(rbac.user_roles(target)),
                                                          "resource_limits": limits})
        except IntegrityError:
            return _fail("The user already holds this role.", "already_held", status.HTTP_409_CONFLICT)
        except _AuditWriteFailed:
            return _audit_down()
        a = AdminRoleAssignment.objects.select_related("user", "granted_by").get(pk=a.pk)
        from apps.accounts.admin_session import revoke_user_sessions

        revoke_user_sessions(target)  # P01: a role change signs the target out; they sign in again with the new role
        return _ok(_row(a), status.HTTP_201_CREATED)


class AdminRoleAssignmentDetailView(APIView):
    permission_classes = [rbac.HasAdminPermission("roles.manage"), RequiresStepUp]

    def patch(self, request, assignment_id: int):
        """Change the resource limits of one assignment: {resource_limits, reason}."""
        a = AdminRoleAssignment.objects.select_related("user").filter(pk=assignment_id).first()
        if a is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        body = _body(request)
        reason = str(body.get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        if a.user_id == request.user.pk:
            record(request=request, action="roles.limits", target=f"user:{a.user_id} role:{a.role}",
                   result="denied", status_code=403, reason="self_change_blocked")
            return _fail("You cannot change your own roles.", "self_escalation_blocked", status.HTTP_403_FORBIDDEN)
        limits, err = clean_resource_limits(body.get("resource_limits"))
        if err:
            return _fail(err, "bad_resource_limits", status.HTTP_400_BAD_REQUEST, "resource_limits")
        try:
            with transaction.atomic():
                before = a.resource_limits or {}
                a.resource_limits = limits
                a.save(update_fields=["resource_limits"])
                _audited(request=request, action="roles.limits", target=f"user:{a.user_id} role:{a.role}",
                         result="allowed", status_code=200, reason=reason[:500], before={"resource_limits": before},
                         after={"resource_limits": limits})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_row(a))

    def delete(self, request, assignment_id: int):
        a = AdminRoleAssignment.objects.select_related("user").filter(pk=assignment_id).first()
        if a is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        reason = str(_body(request).get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        if a.user_id == request.user.pk:
            record(request=request, action="roles.revoke", target=f"user:{a.user_id} role:{a.role}",
                   result="denied", status_code=403, reason="self_change_blocked")
            return _fail("You cannot change your own roles.", "self_escalation_blocked", status.HTTP_403_FORBIDDEN)
        target = a.user
        role = a.role
        try:
            with transaction.atomic():
                get_user_model().objects.select_for_update().filter(pk=target.pk).first()
                before = sorted(rbac.user_roles(target))
                # Delete by pk and count: only one of two racing revokes sees 1.
                deleted, _ = AdminRoleAssignment.objects.filter(pk=a.pk).delete()
                if deleted != 1:
                    raise _AlreadyGone
                _audited(request=request, action="roles.revoke", target=f"user:{target.pk} role:{role}",
                         result="allowed", status_code=200, reason=reason[:500],
                         before={"roles": before}, after={"roles": sorted(rbac.user_roles(target))})
        except _AlreadyGone:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        except _AuditWriteFailed:
            return _audit_down()
        from apps.accounts.admin_session import revoke_user_sessions

        revoke_user_sessions(target)
        return _ok({"id": assignment_id, "user_id": target.pk, "role": role})
