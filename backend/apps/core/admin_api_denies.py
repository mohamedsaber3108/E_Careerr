"""P01: permission deny rules API under /admin-api/roles/denies/.

GET    /admin-api/roles/denies/?user_id=   roles.view
POST   /admin-api/roles/denies/            roles.manage + step-up {user_id, permission, reason, expires_at?}
DELETE /admin-api/roles/denies/<id>/       roles.manage + step-up {reason}
Behind the switch `staff_permission_denies` (default OFF). Every write is audited in the same transaction.
Nobody can leave the platform without a holder of roles.manage: a deny of roles.manage is refused when it would
remove the last active holder (this includes denying yourself the last one).
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import permission_denies as pd
from apps.core import rbac
from apps.core.flags import FeatureEnabled
from apps.core.models import AdminRoleAssignment, StaffPermissionDeny
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

GATE = FeatureEnabled(pd.FLAG, default=False)
MAX_DAYS = 3650


def _row(d: StaffPermissionDeny) -> dict:
    return {
        "id": d.pk, "user_id": d.user_id, "user_email": d.user.email, "permission": d.permission,
        "label": rbac.PERMISSIONS.get(d.permission, d.permission),
        "label_ar": rbac.PERMISSION_LABELS_AR.get(d.permission, rbac.PERMISSIONS.get(d.permission, d.permission)),
        "reason": d.reason, "expires_at": d.expires_at.isoformat() if d.expires_at else None,
        "created_by": d.created_by.email if d.created_by_id else "", "created_at": d.created_at.isoformat(),
    }


def _other_holders(code: str, excluded_user_id: int) -> bool:
    """True when some other active user still holds `code` (denies already counted).

    Only users who can hold an admin role are scanned (superusers, role=admin, or with a role row). Their rows are
    locked in primary-key order, so two concurrent denies of the last holders run one after the other and the second
    sees the first one's deny. Call it inside transaction.atomic().
    """
    User = get_user_model()
    admin_ids = AdminRoleAssignment.objects.values("user_id")
    candidates = (User.objects.filter(is_active=True).exclude(pk=excluded_user_id)
                  .filter(Q(is_superuser=True) | Q(role="admin") | Q(pk__in=admin_ids))
                  .select_for_update().order_by("pk"))
    for u in candidates:
        if rbac.user_roles(u) and rbac.has_admin_permission(u, code):
            return True
    return False


class DenyListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [GATE(), rbac.HasAdminPermission("roles.manage")(), RequiresStepUp()]
        return [GATE(), rbac.HasAdminPermission("roles.view")()]

    def get(self, request):
        qs = pd.active_denies().select_related("user", "created_by")
        uid = request.query_params.get("user_id")
        if uid:
            if not uid.isdigit():
                return _fail("user_id must be a number.", "bad_user", status.HTTP_400_BAD_REQUEST, "user_id")
            qs = qs.filter(user_id=int(uid))
        return _ok({"results": [_row(d) for d in qs[:300]]})

    def post(self, request):
        body = _body(request)
        reason = str(body.get("reason") or "").strip()
        code = body.get("permission")
        uid = body.get("user_id")
        if not isinstance(uid, int) or isinstance(uid, bool):
            return _fail("user_id is required.", "bad_user", status.HTTP_400_BAD_REQUEST, "user_id")
        if not isinstance(code, str) or code not in rbac.PERMISSIONS:
            return _fail("Unknown permission.", "unknown_permission", status.HTTP_400_BAD_REQUEST, "permission")
        if len(reason) < 3:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        expires = None
        if body.get("expires_at"):
            expires = parse_datetime(str(body["expires_at"]))
            if expires is None or timezone.is_naive(expires):
                return _fail("Use an ISO date and time with a time zone.", "bad_expiry", status.HTTP_400_BAD_REQUEST,
                             "expires_at")
            if expires <= timezone.now() or (expires - timezone.now()).days > MAX_DAYS:
                return _fail("The expiry must be in the future and within ten years.", "bad_expiry",
                             status.HTTP_400_BAD_REQUEST, "expires_at")
        target = get_user_model().objects.filter(pk=uid, is_active=True).first()
        if target is None:
            return _fail("User not found.", "not_found", status.HTTP_404_NOT_FOUND, "user_id")
        try:
            with transaction.atomic():
                if code == "roles.manage" and not _other_holders("roles.manage", target.pk):
                    return _fail("This would remove the last person who can manage roles.",
                                 "last_role_manager", status.HTTP_409_CONFLICT, "permission")
                d, created = StaffPermissionDeny.objects.update_or_create(
                    user=target, permission=code,
                    defaults={"reason": reason[:500], "expires_at": expires, "created_by": request.user},
                )
                _audited(request=request, action="roles.deny.set", target=f"user:{target.pk} permission:{code}",
                         result="allowed", status_code=201 if created else 200, reason=reason[:500],
                         before=None, after={"permission": code, "expires_at": expires.isoformat() if expires else None})
        except _AuditWriteFailed:
            return _audit_down()
        d.refresh_from_db()
        return _ok(_row(d), status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class DenyDetailView(APIView):
    permission_classes = [GATE, rbac.HasAdminPermission("roles.manage"), RequiresStepUp]

    def delete(self, request, deny_id: int):
        reason = str(_body(request).get("reason") or "").strip()
        if len(reason) < 3:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                d = StaffPermissionDeny.objects.select_for_update().filter(pk=deny_id).first()
                if d is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                info = {"permission": d.permission, "user": d.user_id}
                target = f"user:{d.user_id} permission:{d.permission}"
                d.delete()
                _audited(request=request, action="roles.deny.remove", target=target, result="allowed",
                         status_code=200, reason=reason[:500], before=info, after=None)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"deleted": True})
