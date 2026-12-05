"""
Spec 01 task 4: grant or block a feature for one user, company, plan or audience.

GET    /admin-api/feature-flags/<uuid>/overrides/        system.flags
POST   /admin-api/feature-flags/<uuid>/overrides/        system.flags {scope_type, scope_id, enabled, reason, expires_at?}
DELETE /admin-api/feature-flags/<uuid>/overrides/<id>/   system.flags {reason}

Every change is audited in the same transaction (503 and rollback when the audit row cannot be written).
The global switch stays a kill switch: an ON override has no effect while the flag is off.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.models import FeatureFlag, FeatureOverride
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

SCOPES = {c for c, _ in FeatureOverride.SCOPE_CHOICES}
AUDIENCES = {"visitor", "candidate", "employer", "admin"}


def _row(o: FeatureOverride) -> dict:
    return {
        "id": o.pk, "scope_type": o.scope_type, "scope_id": o.scope_id, "enabled": o.enabled,
        "reason": o.reason, "expires_at": o.expires_at.isoformat() if o.expires_at else None,
        "updated_at": o.updated_at.isoformat(),
    }


class FlagOverrideListCreateView(APIView):
    def get_permissions(self):
        perms = [rbac.HasAdminPermission("system.flags")()]
        if self.request.method == "POST":
            perms.append(RequiresStepUp())
        return perms

    def get(self, request, uuid):
        flag = FeatureFlag.objects.filter(uuid=uuid).first()
        if flag is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        return _ok({"flag": flag.key, "global_enabled": flag.is_enabled,
                    "overrides": [_row(o) for o in flag.overrides.all()]})

    def post(self, request, uuid):
        flag = FeatureFlag.objects.filter(uuid=uuid).first()
        if flag is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        body = _body(request)
        scope_type = str(body.get("scope_type") or "")
        scope_id = str(body.get("scope_id") or "").strip()
        reason = str(body.get("reason") or "").strip()
        if scope_type not in SCOPES:
            return _fail("Unknown scope_type.", "bad_scope", status.HTTP_400_BAD_REQUEST, "scope_type")
        if not scope_id or len(scope_id) > 64:
            return _fail("scope_id is required.", "bad_scope", status.HTTP_400_BAD_REQUEST, "scope_id")
        if scope_type == "audience" and scope_id not in AUDIENCES:
            return _fail("Unknown audience.", "bad_scope", status.HTTP_400_BAD_REQUEST, "scope_id")
        if not isinstance(body.get("enabled"), bool):
            return _fail("enabled must be true or false.", "bad_enabled", status.HTTP_400_BAD_REQUEST, "enabled")
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        expires_at = None
        if body.get("expires_at"):
            expires_at = parse_datetime(str(body["expires_at"]))
            if expires_at is None:
                return _fail("expires_at must be an ISO date and time.", "bad_expiry",
                             status.HTTP_400_BAD_REQUEST, "expires_at")
            if timezone.is_naive(expires_at):
                expires_at = timezone.make_aware(expires_at)
        try:
            with transaction.atomic():
                existing = FeatureOverride.objects.filter(flag=flag, scope_type=scope_type, scope_id=scope_id).first()
                before = {"enabled": existing.enabled} if existing else None
                obj, _created = FeatureOverride.objects.update_or_create(
                    flag=flag, scope_type=scope_type, scope_id=scope_id,
                    defaults={"enabled": body["enabled"], "reason": reason[:300], "expires_at": expires_at,
                              "updated_by": request.user},
                )
                _audited(request=request, action="flags.override.set",
                         target=f"flag:{flag.key} {scope_type}:{scope_id}", result="allowed", status_code=200,
                         reason=reason[:500], before=before, after={"enabled": obj.enabled})
        except IntegrityError:
            return _fail("Try again.", "conflict", status.HTTP_409_CONFLICT)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_row(obj), status.HTTP_201_CREATED)


class FlagOverrideDetailView(APIView):
    permission_classes = [rbac.HasAdminPermission("system.flags"), RequiresStepUp]

    def delete(self, request, uuid, override_id: int):
        reason = str(_body(request).get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                o = FeatureOverride.objects.select_related("flag").filter(pk=override_id, flag__uuid=uuid).first()
                if o is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                key, scope = o.flag.key, f"{o.scope_type}:{o.scope_id}"
                was = o.enabled
                o.delete()
                _audited(request=request, action="flags.override.remove", target=f"flag:{key} {scope}",
                         result="allowed", status_code=200, reason=reason[:500],
                         before={"enabled": was}, after=None)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": override_id})
