"""Spec 01 task 2.1: a Super Admin resets a staff member's lost authenticator.

POST /admin-api/users/<id>/mfa-reset/   roles.manage + step-up  {reason}
Removes the device and recovery codes. The user enrols again at next sign-in.
Nobody resets their own device (use recovery codes instead).
"""
from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.accounts.models_mfa import StaffMFA
from apps.core import rbac
from apps.core.audit import record
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok


class StaffMFAResetView(APIView):
    permission_classes = [rbac.HasAdminPermission("roles.manage"), RequiresStepUp]

    def post(self, request, user_id: int):
        reason = str(_body(request).get("reason") or "").strip()
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        if user_id == request.user.pk:
            record(request=request, action="mfa.reset", target=f"user:{user_id}", result="denied",
                   status_code=403, reason="self_reset_blocked")
            return _fail("You cannot reset your own authenticator.", "self_reset_blocked", status.HTTP_403_FORBIDDEN)
        try:
            with transaction.atomic():
                device = StaffMFA.objects.select_for_update().filter(user_id=user_id).first()
                if device is None:
                    return _fail("This user has no authenticator.", "not_found", status.HTTP_404_NOT_FOUND)
                was_confirmed = device.confirmed
                device.delete()
                _audited(request=request, action="mfa.reset", target=f"user:{user_id}", result="allowed",
                         status_code=200, reason=reason[:500],
                         before={"mfa_confirmed": was_confirmed}, after={"mfa_confirmed": False})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"user_id": user_id, "reset": True})
