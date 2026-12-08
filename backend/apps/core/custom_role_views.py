"""
Spec 01 task 1.3: custom staff roles built from the permission catalogue.

GET   /admin-api/roles/custom/                        roles.view
POST  /admin-api/roles/custom/                        roles.manage {name, description, permissions, reason}
PATCH /admin-api/roles/custom/<id>/                   roles.manage {permissions?, description?, active?, reason}
POST  /admin-api/roles/custom/<id>/clone/             roles.manage {name, reason}
GET   /admin-api/roles/custom/<id>/preview/           roles.view   what can this role do, who holds it
GET   /admin-api/roles/permissions/<code>/holders/    roles.view   who has this permission

Least privilege: a role can only contain permissions its creator holds, so
nobody can hand out more than they have. Every write is audited in the same
transaction and rolled back (503) when the audit row cannot be written.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.audit import record
from apps.core.models import AdminRoleAssignment, CustomRole
from apps.core.role_views import (
    _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok,
)

MAX_PERMISSIONS = len(rbac.PERMISSIONS)


def _describe(role: CustomRole) -> dict:
    return {
        "id": role.pk,
        "key": f"{rbac.CUSTOM_PREFIX}{role.pk}",
        "name": role.name,
        "description": role.description,
        "version": role.version,
        "is_template": role.is_template,
        "active": role.active,
        "permissions": list(role.permissions),
        "scopes": dict(role.scopes or {}),
        "builtin_key": role.builtin_key,
        "cloned_from": role.cloned_from_id,
        "updated_at": role.updated_at.isoformat(),
    }


def _clean_permissions(raw, user):
    """Return (codes, error). Codes must exist and be held by the caller."""
    if not isinstance(raw, list) or not raw:
        return None, "permissions must be a non-empty list."
    codes = []
    for c in raw:
        if not isinstance(c, str) or c not in rbac.PERMISSIONS:
            return None, f"Unknown permission: {c!s}"
        if c not in codes:
            codes.append(c)
    mine = rbac.user_permissions(user)
    missing = [c for c in codes if c not in mine]
    if missing:
        return None, "You cannot give permissions you do not hold: " + ", ".join(missing)
    return codes, None


def _clean_scopes(raw, codes):
    """Return (scopes, error). Only codes in the role, and only the narrowing rbac really enforces, are accepted."""
    from decimal import Decimal, InvalidOperation

    if raw in (None, ""):
        return {}, None
    if not isinstance(raw, dict):
        return None, "scopes must be an object."
    out = {}
    for code, e in raw.items():
        if code not in codes:
            return None, f"Scope given for a permission the role does not hold: {code!s}"
        if not isinstance(e, dict):
            return None, f"Bad scope entry for {code}."
        scope = str(e.get("scope") or "all")
        if scope not in rbac.SCOPE_RANK:
            return None, f"Unknown scope for {code}: {scope}"
        if scope != "all" and scope not in rbac.SCOPABLE.get(code, ()):
            return None, f"{code} cannot be limited to the {scope} scope: no action checks it."
        entry = {}
        if scope != "all":
            entry["scope"] = scope
        cap = e.get("max_amount")
        if cap not in (None, ""):
            if code not in rbac.THRESHOLD_CODES:
                return None, f"{code} has no amount limit."
            try:
                value = Decimal(str(cap))
            except InvalidOperation:
                return None, f"max_amount of {code} must be a number."
            if not value.is_finite() or value <= 0:
                return None, f"max_amount of {code} must be above zero."
            entry["max_amount"] = int(value) if value == value.to_integral_value() else str(value)
        if entry:
            out[code] = entry
    return out, None


def _holders(role_key: str):
    """Active, not expired assignments of one role key."""
    now = timezone.now()
    return AdminRoleAssignment.objects.filter(role=role_key).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).select_related("user")


class CustomRoleListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [rbac.HasAdminPermission("roles.manage")(), RequiresStepUp()]
        return [rbac.HasAdminPermission("roles.view")()]

    def get(self, request):
        return _ok({
            "roles": [_describe(r) for r in CustomRole.objects.filter(builtin_key="")],
            "builtin_roles": [_describe(r) for r in CustomRole.objects.exclude(builtin_key="")],
            "permissions": [
                {"code": c, "label": label, "label_ar": rbac.PERMISSION_LABELS_AR.get(c, label)}
                for c, label in rbac.PERMISSIONS.items()
            ],
        })

    def post(self, request):
        body = _body(request)
        name = str(body.get("name") or "").strip()
        reason = str(body.get("reason") or "").strip()
        if not name or len(name) > 80:
            return _fail("A name of 1 to 80 characters is required.", "bad_name", status.HTTP_400_BAD_REQUEST, "name")
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        codes, err = _clean_permissions(body.get("permissions"), request.user)
        if err:
            return _fail(err, "bad_permissions", status.HTTP_400_BAD_REQUEST, "permissions")
        scopes, err = _clean_scopes(body.get("scopes"), codes)
        if err:
            return _fail(err, "bad_scopes", status.HTTP_400_BAD_REQUEST, "scopes")
        try:
            with transaction.atomic():
                role = CustomRole.objects.create(
                    name=name, description=str(body.get("description") or "")[:300],
                    permissions=codes, scopes=scopes, created_by=request.user,
                )
                _audited(request=request, action="roles.custom.create", target=f"custom_role:{role.pk}",
                         result="allowed", status_code=201, reason=reason[:500],
                         before=None, after={"name": name, "permissions": codes, "scopes": scopes})
        except IntegrityError:
            return _fail("A role with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_describe(role), status.HTTP_201_CREATED)


class CustomRoleDetailView(APIView):
    permission_classes = [rbac.HasAdminPermission("roles.manage"), RequiresStepUp]

    def patch(self, request, role_id: int):
        body = _body(request)
        reason = str(body.get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                role = CustomRole.objects.select_for_update().filter(pk=role_id).first()
                if role is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if role.builtin_key and "active" in body:
                    return _fail("A built-in role cannot be switched off. Reset or edit it.", "builtin_always_on",
                                 status.HTTP_400_BAD_REQUEST, "active")
                before = {"permissions": list(role.permissions), "scopes": dict(role.scopes or {}),
                          "active": role.active, "version": role.version}
                if "permissions" in body or "scopes" in body:
                    codes = list(role.permissions)
                    if "permissions" in body:
                        codes, err = _clean_permissions(body.get("permissions"), request.user)
                        if err:
                            return _fail(err, "bad_permissions", status.HTTP_400_BAD_REQUEST, "permissions")
                    if "scopes" in body:
                        scopes, err = _clean_scopes(body.get("scopes"), codes)
                    else:  # keep the old limits for codes that stay in the role
                        scopes, err = {c: e for c, e in (role.scopes or {}).items() if c in codes}, None
                    if err:
                        return _fail(err, "bad_scopes", status.HTTP_400_BAD_REQUEST, "scopes")
                    if codes != list(role.permissions) or scopes != (role.scopes or {}):
                        role.history = list(role.history) + [{
                            "version": role.version, "permissions": list(role.permissions),
                            "scopes": dict(role.scopes or {}),
                            "at": timezone.now().isoformat(), "by": request.user.pk,
                        }]
                        role.permissions = codes
                        role.scopes = scopes
                        role.version += 1
                if "description" in body:
                    role.description = str(body.get("description") or "")[:300]
                if "active" in body:
                    role.active = bool(body.get("active"))
                role.save()
                _audited(request=request, action="roles.custom.update", target=f"custom_role:{role.pk}",
                         result="allowed", status_code=200, reason=reason[:500], before=before,
                         after={"permissions": list(role.permissions), "scopes": dict(role.scopes or {}),
                                "active": role.active, "version": role.version})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_describe(role))


class CustomRoleResetView(APIView):
    """POST /roles/custom/<id>/reset/ {reason}: a built-in role row goes back to the code default (a new version)."""

    permission_classes = [rbac.HasAdminPermission("roles.manage"), RequiresStepUp]

    def post(self, request, role_id: int):
        reason = str(_body(request).get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                role = CustomRole.objects.select_for_update().filter(pk=role_id).exclude(builtin_key="").first()
                if role is None or role.builtin_key not in rbac.ROLE_BUNDLES:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                default = list(rbac.ROLE_BUNDLES[role.builtin_key][2])
                before = {"permissions": list(role.permissions), "scopes": dict(role.scopes or {}),
                          "version": role.version}
                if list(role.permissions) != default or role.scopes:
                    role.history = list(role.history) + [{
                        "version": role.version, "permissions": list(role.permissions),
                        "scopes": dict(role.scopes or {}), "at": timezone.now().isoformat(), "by": request.user.pk,
                        "reset": True,
                    }]
                    role.permissions, role.scopes = default, {}
                    role.version += 1
                    role.save()
                _audited(request=request, action="roles.custom.reset", target=f"custom_role:{role.pk}",
                         result="allowed", status_code=200, reason=reason[:500], before=before,
                         after={"permissions": default, "scopes": {}, "version": role.version})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_describe(role))


class CustomRoleCloneView(APIView):
    permission_classes = [rbac.HasAdminPermission("roles.manage"), RequiresStepUp]

    def post(self, request, role_id: int):
        body = _body(request)
        name = str(body.get("name") or "").strip()
        reason = str(body.get("reason") or "").strip()
        if not name or len(name) > 80:
            return _fail("A name of 1 to 80 characters is required.", "bad_name", status.HTTP_400_BAD_REQUEST, "name")
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        src = CustomRole.objects.filter(pk=role_id).first()
        if src is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        codes, err = _clean_permissions(list(src.permissions), request.user)
        if err:
            return _fail(err, "bad_permissions", status.HTTP_403_FORBIDDEN)
        try:
            with transaction.atomic():
                role = CustomRole.objects.create(
                    name=name, description=src.description, permissions=codes,
                    scopes={c: e for c, e in (src.scopes or {}).items() if c in codes},
                    cloned_from=src, created_by=request.user,
                )
                _audited(request=request, action="roles.custom.clone", target=f"custom_role:{role.pk}",
                         result="allowed", status_code=201, reason=reason[:500],
                         before=None, after={"from": src.pk, "permissions": codes})
        except IntegrityError:
            return _fail("A role with this name exists.", "name_taken", status.HTTP_409_CONFLICT, "name")
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_describe(role), status.HTTP_201_CREATED)


class CustomRolePreviewView(APIView):
    permission_classes = [rbac.HasAdminPermission("roles.view")]

    def get(self, request, role_id: int):
        role = CustomRole.objects.filter(pk=role_id).first()
        if role is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        key = f"{rbac.CUSTOM_PREFIX}{role.pk}"
        return _ok({
            **_describe(role),
            "can_do": [
                {"code": c, "label": rbac.PERMISSIONS.get(c, c), "label_ar": rbac.PERMISSION_LABELS_AR.get(c, "")}
                for c in role.permissions
            ],
            "holders": [
                {"user_id": a.user_id, "user_email": a.user.email,
                 "expires_at": a.expires_at.isoformat() if a.expires_at else None}
                for a in _holders(key)
            ],
        })


class PermissionHoldersView(APIView):
    permission_classes = [rbac.HasAdminPermission("roles.view")]

    def get(self, request, code: str):
        if code not in rbac.PERMISSIONS:
            return _fail("Unknown permission.", "unknown_permission", status.HTTP_404_NOT_FOUND)
        User = get_user_model()
        out: dict[int, dict] = {}

        def add(u, via):
            row = out.setdefault(u.pk, {"user_id": u.pk, "user_email": u.email, "via": []})
            if via not in row["via"]:
                row["via"].append(via)

        if code in rbac.ROLE_BUNDLES["super_admin"][2]:  # never edited
            for u in User.objects.filter(is_active=True, is_superuser=True):
                add(u, "super_admin")
        if code in rbac.ROLE_BUNDLES["admin"][2]:
            for u in User.objects.filter(is_active=True, role="admin"):
                add(u, "admin")
        now = timezone.now()
        live = AdminRoleAssignment.objects.filter(user__is_active=True).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).select_related("user")
        custom = {r.pk: r for r in CustomRole.objects.filter(active=True)}
        for a in live:
            cid = rbac._custom_role_id(a.role)
            if cid is None:
                bundle = rbac.ROLE_BUNDLES.get(a.role)
                if bundle and code in rbac.bundle_permissions(a.role):
                    add(a.user, a.role)
            else:
                role = custom.get(cid)
                if role and code in role.permissions:
                    add(a.user, a.role)
        from apps.core.permission_denies import active_denies

        for uid in active_denies().filter(permission=code, user_id__in=list(out)).values_list("user_id", flat=True):
            out.pop(uid, None)  # P01: an explicit deny removes the holder
        return _ok({"code": code, "label": rbac.PERMISSIONS[code], "holders": list(out.values())})
