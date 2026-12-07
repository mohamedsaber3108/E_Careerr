"""Spec 01 task 2.1: a Super Admin resets a staff member's lost authenticator.

POST /admin-api/users/<id>/mfa-reset/   roles.manage + step-up  {reason}
Removes the device and recovery codes, signs the target out everywhere (their refresh tokens are blacklisted)
and e-mails them. The user enrols again at next sign-in.

Rules: nobody resets their own device (use recovery codes). The target's permissions must be a subset of the
actor's, and a superuser can only be reset by a superuser, so a lower role cannot take over a higher account.
"""
import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp, _notify_user
from apps.accounts.models_mfa import StaffMFA
from apps.core import rbac
from apps.core.audit import record
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

logger = logging.getLogger(__name__)


def revoke_sessions(user) -> int:
    """Blacklist every refresh token of the user. Access tokens end within 15 minutes."""
    try:
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

        n = 0
        for t in OutstandingToken.objects.filter(user=user):
            _, created = BlacklistedToken.objects.get_or_create(token=t)
            n += int(created)
        return n
    except Exception:
        logger.exception("revoke_sessions_failed user=%s", user.pk)
        return 0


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
        target = get_user_model().objects.filter(pk=user_id).first()
        if target is not None:
            outranks = (target.is_superuser and not request.user.is_superuser) or bool(
                rbac.user_permissions(target) - rbac.user_permissions(request.user))
            if outranks:
                record(request=request, action="mfa.reset", target=f"user:{user_id}", result="denied",
                       status_code=403, reason="target_outranks_actor")
                return _fail("You cannot reset an account that holds more permissions than you.",
                             "target_outranks_actor", status.HTTP_403_FORBIDDEN)
        try:
            with transaction.atomic():
                device = StaffMFA.objects.select_for_update().filter(user_id=user_id).first()
                if device is None:
                    return _fail("This user has no authenticator.", "not_found", status.HTTP_404_NOT_FOUND)
                was_confirmed = device.confirmed
                device.delete()
                from apps.accounts.admin_session import revoke_user_sessions

                revoked = revoke_user_sessions(target)  # blacklists refresh tokens and refuses live access tokens
                _audited(request=request, action="mfa.reset", target=f"user:{user_id}", result="allowed",
                         status_code=200, reason=reason[:500],
                         before={"mfa_confirmed": was_confirmed}, after={"mfa_confirmed": False, "sessions_revoked": revoked})
        except _AuditWriteFailed:
            return _audit_down()
        _notify_user(target, "Your two-step sign-in was reset",
                     "A Super Admin removed the authenticator from your account and signed you out. "
                     "Sign in again and set up a new authenticator. If you did not ask for this, tell your administrator.")
        return _ok({"user_id": user_id, "reset": True, "sessions_revoked": revoked})
