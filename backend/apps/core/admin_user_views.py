"""
Spec 01 task 7: user detail and the actions an admin may take. Real data only.

GET  /admin-api/users/<id>/                users.view
POST /admin-api/users/<id>/suspend/        users.manage {reason}
POST /admin-api/users/<id>/reactivate/     users.manage {reason}
POST /admin-api/users/<id>/password-reset/ users.manage {reason}   (sends the normal reset e-mail; no password is shown)
POST /admin-api/users/<id>/notes/          users.manage {text}
POST /admin-api/users/<id>/plan/           users.manage {plan_uuid, reason}      grant a plan (UserSubscription)
DELETE /admin-api/users/<id>/plan/<uuid>/  users.manage {reason}                  end it
POST /admin-api/users/<id>/feature-grants/ users.manage + system.flags {feature_key, enabled, reason, expires_at?}
DELETE /admin-api/users/<id>/feature-grants/<override_id>/  same {reason}

Nobody suspends themselves or another staff member they outrank-check: a user who holds any admin role
can only be suspended by a Super Admin. Every write is audited in the same transaction.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.audit import record
from apps.core.models import (
    FeatureFlag, FeatureOverride, SubscriptionPlan, UserSubscription,
)
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

logger = logging.getLogger(__name__)
User = get_user_model()


def _get(user_id):
    return User.objects.filter(pk=user_id).first()


def _reason(request):
    return str(_body(request).get("reason") or "").strip()


class AdminUserDetailView(APIView):
    permission_classes = [rbac.HasAdminPermission("users.view")]

    def get(self, request, user_id: int):
        u = _get(user_id)
        if u is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        from apps.core.models import AuditEvent

        from apps.employers.models import JobApplication
        from apps.legal.models import ConsentRecord
        from apps.payments.models import Order
        from apps.rashid.models import RashidUsage
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

        apps_qs = JobApplication.objects.filter(user=u)
        orders = Order.objects.filter(user=u)
        consents = ConsentRecord.objects.filter(user=u).select_related("purpose")
        usage = RashidUsage.objects.filter(user=u)
        sessions = OutstandingToken.objects.filter(user=u, expires_at__gt=timezone.now()).exclude(
            blacklistedtoken__isnull=False)
        from apps.accounts import mfa

        device = mfa.get_device(u)
        data = {
            "overview": {
                "id": u.pk, "email": u.email, "first_name": u.first_name, "last_name": u.last_name, "role": u.role,
                "is_active": u.is_active, "date_joined": u.date_joined.isoformat(),
                "last_login": u.last_login.isoformat() if u.last_login else None,
                "admin_roles": sorted(rbac.user_roles(u)),
                "mfa": {"enrolled": bool(device), "confirmed": bool(device and device.confirmed)},
            },
            "applications": {
                "total": apps_qs.count() if apps_qs is not None else None,
                "recent": [
                    {"id": a.pk, "job_id": a.job_id, "status": a.status, "applied_at": a.applied_at.isoformat()}
                    for a in (apps_qs.order_by("-applied_at")[:10] if apps_qs is not None else [])
                ],
            },
            "payments": {
                "orders": [
                    {"reference": o.reference, "total": o.total, "currency": o.currency, "status": o.status,
                     "created_at": o.created_at.isoformat()}
                    for o in (orders.order_by("-created_at")[:10] if orders is not None else [])
                ],
            },
            "plans": [
                {"uuid": str(s.uuid), "plan": s.plan.name, "status": s.status, "started_at": s.started_at.isoformat(),
                 "notes": s.notes}
                for s in UserSubscription.objects.filter(user=u).select_related("plan")[:10]
            ],
            "feature_grants": [
                {"id": o.pk, "feature": o.flag.key, "enabled": o.enabled, "reason": o.reason,
                 "expires_at": o.expires_at.isoformat() if o.expires_at else None}
                for o in FeatureOverride.objects.filter(scope_type="user", scope_id=str(u.pk)).select_related("flag")
            ],
            # metadata only: no message text
            "rashid_usage": [
                {"date": r.date.isoformat(), "tokens_used": r.tokens_used}
                for r in (usage.order_by("-date")[:14] if usage is not None else [])
            ],
            "consents": [
                {"purpose": c.purpose.code if hasattr(c.purpose, "code") else str(c.purpose), "status": c.status,
                 "method": c.method, "at": c.created_at.isoformat()}
                for c in (consents.order_by("-created_at")[:20] if consents is not None else [])
            ],
            "sessions": {"active_refresh_tokens": sessions.count() if sessions is not None else None},
            "notes": [
                {"by": n["by"], "at": n["at"], "text": n["text"]} for n in _notes(u)
            ],
            "audit": [
                {"at": e.created_at.isoformat(), "actor": e.actor_email, "action": e.action, "result": e.result,
                 "reason": e.reason}
                for e in AuditEvent.objects.filter(Q(target=f"user:{u.pk}") | Q(target__startswith=f"user:{u.pk} "))[:30]
            ],
        }
        return _ok(data)


def _safe(fn):
    try:
        return fn()
    except Exception:
        logger.exception("admin_user_detail_section_failed")
        return None


def _notes(u):
    from apps.core.models import AdminUserNote

    return [{"by": n.author.email if n.author_id else "", "at": n.created_at.isoformat(), "text": n.text}
            for n in AdminUserNote.objects.filter(user=u).select_related("author")[:50]]


def _protected(request, target) -> bool:
    """A user who holds a staff role can only be changed by a Super Admin."""
    return bool(rbac.user_roles(target)) and "super_admin" not in rbac.user_roles(request.user)


def _staff_refusal(request, target):
    if target is not None and _protected(request, target):
        return _fail("Only a Super Admin can change a staff account.", "staff_protected", status.HTTP_403_FORBIDDEN)
    return None


class _StateChange(APIView):
    permission_classes = [rbac.HasAdminPermission("users.manage"), RequiresStepUp]
    target_active = False
    action = ""

    def post(self, request, user_id: int):
        reason = _reason(request)
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                u = User.objects.select_for_update().filter(pk=user_id).first()
                if u is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if u.pk == request.user.pk:
                    record(request=request, action=self.action, target=f"user:{u.pk}", result="denied",
                           status_code=403, reason="self_change_blocked")
                    return _fail("You cannot change your own account state.", "self_change_blocked",
                                 status.HTTP_403_FORBIDDEN)
                if (refusal := _staff_refusal(request, u)) is not None:
                    return refusal
                before = {"is_active": u.is_active}
                u.is_active = self.target_active
                u.save(update_fields=["is_active"])
                if not self.target_active:
                    _revoke_sessions(u)
                _audited(request=request, action=self.action, target=f"user:{u.pk}", result="allowed",
                         status_code=200, reason=reason[:500], before=before, after={"is_active": u.is_active})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": user_id, "is_active": self.target_active})


def _revoke_sessions(u):
    from apps.accounts.admin_session import revoke_user_sessions

    revoke_user_sessions(u)  # P01: live access tokens stop at once too
    try:
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

        for t in OutstandingToken.objects.filter(user=u):
            BlacklistedToken.objects.get_or_create(token=t)
    except Exception:
        logger.exception("revoke_sessions_failed user=%s", u.pk)


class AdminUserSuspendView(_StateChange):
    target_active = False
    action = "users.suspend"


class AdminUserReactivateView(_StateChange):
    target_active = True
    action = "users.reactivate"


class AdminUserPasswordResetView(APIView):
    permission_classes = [rbac.HasAdminPermission("users.manage"), RequiresStepUp]

    def post(self, request, user_id: int):
        reason = _reason(request)
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        u = _get(user_id)
        if u is None or not u.is_active:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if (refusal := _staff_refusal(request, u)) is not None:
            return refusal
        try:
            # The audit row comes first: no row, no e-mail. (An e-mail cannot be taken back.)
            with transaction.atomic():
                _audited(request=request, action="users.password_reset_sent", target=f"user:{u.pk}",
                         result="allowed", status_code=200, reason=reason[:500])
        except _AuditWriteFailed:
            return _audit_down()
        uid = urlsafe_base64_encode(force_bytes(u.pk))
        token = default_token_generator.make_token(u)
        link = f"{getattr(settings, 'FRONTEND_URL', 'http://localhost:5173')}/reset-password?uid={uid}&token={token}"
        try:
            send_mail(
                subject="Reset your USAM password", message=f"Click to reset your password: {link}",
                from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=[u.email],
                html_message=render_to_string("emails/password_reset.html", {"user": u, "reset_link": link}),
                fail_silently=False,
            )
        except Exception:
            logger.exception("admin_password_reset_mail_failed")
            record(request=request, action="users.password_reset_failed", target=f"user:{u.pk}", result="error",
                   status_code=502, reason="mail_not_sent")
            return _fail("The e-mail could not be sent.", "mail_failed", status.HTTP_502_BAD_GATEWAY)
        return _ok({"id": u.pk, "sent": True})


class AdminUserNoteView(APIView):
    permission_classes = [rbac.HasAdminPermission("users.manage")]

    def post(self, request, user_id: int):
        from apps.core.models import AdminUserNote

        text = str(_body(request).get("text") or "").strip()
        if not text or len(text) > 2000:
            return _fail("A note of 1 to 2000 characters is required.", "bad_text", status.HTTP_400_BAD_REQUEST, "text")
        u = _get(user_id)
        if u is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        try:
            with transaction.atomic():
                AdminUserNote.objects.create(user=u, author=request.user, text=text)
                _audited(request=request, action="users.note", target=f"user:{u.pk}", result="allowed",
                         status_code=201, reason="note added", after={"length": len(text)})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"notes": _notes(u)}, status.HTTP_201_CREATED)


class AdminUserPlanView(APIView):
    permission_classes = [rbac.HasAdminPermission("users.manage"), RequiresStepUp]

    def post(self, request, user_id: int):
        reason = _reason(request)
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        u = _get(user_id)
        plan = SubscriptionPlan.objects.filter(uuid=_body(request).get("plan_uuid")).first() \
            if _valid_uuid(_body(request).get("plan_uuid")) else None
        if u is None or plan is None:
            return _fail("User or plan not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if (refusal := _staff_refusal(request, u)) is not None:
            return refusal
        try:
            with transaction.atomic():
                sub = UserSubscription.objects.create(user=u, plan=plan, status="active",
                                                      notes=f"Granted by {request.user.email}: {reason[:200]}")
                _audited(request=request, action="users.plan.grant", target=f"user:{u.pk} plan:{plan.name}",
                         result="allowed", status_code=201, reason=reason[:500], after={"subscription": str(sub.uuid)})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"uuid": str(sub.uuid), "plan": plan.name, "status": sub.status}, status.HTTP_201_CREATED)


class AdminUserPlanEndView(APIView):
    permission_classes = [rbac.HasAdminPermission("users.manage"), RequiresStepUp]

    def delete(self, request, user_id: int, sub_uuid):
        reason = _reason(request)
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        if (refusal := _staff_refusal(request, _get(user_id))) is not None:
            return refusal
        sub = UserSubscription.objects.filter(uuid=sub_uuid, user_id=user_id).first()
        if sub is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        try:
            with transaction.atomic():
                before = {"status": sub.status}
                sub.status = "cancelled"
                sub.save(update_fields=["status"])
                _audited(request=request, action="users.plan.revoke", target=f"user:{user_id} plan:{sub.plan.name}",
                         result="allowed", status_code=200, reason=reason[:500], before=before,
                         after={"status": "cancelled"})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"uuid": str(sub.uuid), "status": "cancelled"})


def _valid_uuid(v) -> bool:
    import uuid as _u

    try:
        _u.UUID(str(v))
        return True
    except (ValueError, TypeError):
        return False


class AdminUserFeatureGrantView(APIView):
    permission_classes = [rbac.HasAdminPermission("users.manage"), rbac.HasAdminPermission("system.flags"), RequiresStepUp]

    def post(self, request, user_id: int):
        body = _body(request)
        reason = _reason(request)
        flag = FeatureFlag.objects.filter(key=str(body.get("feature_key") or "")).first()
        u = _get(user_id)
        if u is None or flag is None:
            return _fail("User or feature not found.", "not_found", status.HTTP_404_NOT_FOUND)
        if (refusal := _staff_refusal(request, u)) is not None:
            return refusal
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        if not isinstance(body.get("enabled"), bool):
            return _fail("enabled must be true or false.", "bad_enabled", status.HTTP_400_BAD_REQUEST, "enabled")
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
                o, _ = FeatureOverride.objects.update_or_create(
                    flag=flag, scope_type="user", scope_id=str(u.pk),
                    defaults={"enabled": body["enabled"], "reason": reason[:300], "expires_at": expires_at,
                              "updated_by": request.user})
                _audited(request=request, action="users.feature_grant", target=f"user:{u.pk} flag:{flag.key}",
                         result="allowed", status_code=201, reason=reason[:500], after={"enabled": o.enabled})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": o.pk, "feature": flag.key, "enabled": o.enabled}, status.HTTP_201_CREATED)


class AdminUserFeatureGrantEndView(APIView):
    permission_classes = [rbac.HasAdminPermission("users.manage"), rbac.HasAdminPermission("system.flags"), RequiresStepUp]

    def delete(self, request, user_id: int, override_id: int):
        reason = _reason(request)
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        if (refusal := _staff_refusal(request, _get(user_id))) is not None:
            return refusal
        try:
            with transaction.atomic():
                o = FeatureOverride.objects.select_related("flag").filter(
                    pk=override_id, scope_type="user", scope_id=str(user_id)).first()
                if o is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                key, was = o.flag.key, o.enabled
                o.delete()
                _audited(request=request, action="users.feature_grant_remove", target=f"user:{user_id} flag:{key}",
                         result="allowed", status_code=200, reason=reason[:500], before={"enabled": was})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": override_id})
