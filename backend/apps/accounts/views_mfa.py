"""Spec 01 tasks 2.1 and 2.2: staff TOTP endpoints (see apps/accounts/mfa.py)."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.views import AuthRateThrottle, get_tokens_for_user
from apps.accounts.serializers import UserMeSerializer


def _ok(data, code=status.HTTP_200_OK):
    return Response({"success": True, "data": data, "message": "", "errors": None}, status=code)


def _fail(message, code, http_status=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "data": None, "message": message, "errors": {"code": code}}, status=http_status)


class MFAStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        d = mfa.get_device(request.user)
        return _ok({
            "required": mfa.mfa_required_setting(),
            "is_staff": mfa.is_staff_user(request.user),
            "enrolled": bool(d),
            "confirmed": bool(d and d.confirmed),
            "session_verified": mfa.request_has_mfa(request),
            "step_up_until": d.stepup_until.isoformat() if d and d.stepup_until else None,
            "recovery_codes_left": len(d.backup_code_hashes or []) if d else 0,
        })


class MFAEnrollView(APIView):
    """Start enrolment. The secret is shown once, here, so the user can scan it."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        if not mfa.is_staff_user(request.user):
            return _fail("Only staff accounts use this.", "not_staff", status.HTTP_403_FORBIDDEN)
        with transaction.atomic():
            d = StaffMFA.objects.select_for_update().filter(user=request.user).first()
            if d and d.confirmed:
                return _fail("A device is already confirmed. Ask a Super Admin to reset it.", "already_enrolled",
                             status.HTTP_409_CONFLICT)
            secret = mfa.new_secret()
            if d:
                d.secret = secret
                d.save(update_fields=["secret"])
            else:
                StaffMFA.objects.create(user=request.user, secret=secret)
        return _ok({"secret": secret, "otpauth_uri": mfa.provisioning_uri(secret, request.user.email)},
                   status.HTTP_201_CREATED)


class MFAConfirmView(APIView):
    """Finish enrolment with the first code. Returns recovery codes once, and new tokens."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        d = mfa.get_device(request.user)
        if d is None or d.confirmed:
            return _fail("Start enrolment first.", "not_pending", status.HTTP_409_CONFLICT)
        step = mfa.match_step(d.secret, str(request.data.get("code") or ""))
        if step is None:
            return _fail("That code is not right.", "bad_code")
        codes, hashes = mfa.make_backup_codes()
        d.confirmed_at = timezone.now()
        d.last_step = step
        d.backup_code_hashes = hashes
        d.save(update_fields=["confirmed_at", "last_step", "backup_code_hashes"])
        return _ok({"recovery_codes": codes, **get_tokens_for_user(request.user, mfa=True)})


class MFAVerifyView(APIView):
    """Second step of sign-in: mfa_token from the login answer plus a code."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        uid = mfa.read_login_token(str(request.data.get("mfa_token") or ""))
        user = get_user_model().objects.filter(pk=uid, is_active=True).first() if uid else None
        d = mfa.get_device(user) if user else None
        if user is None or d is None or not d.confirmed:
            return _fail("Sign in again.", "mfa_token_invalid", status.HTTP_401_UNAUTHORIZED)
        if not mfa.check_code(d, str(request.data.get("code") or "")):
            return _fail("That code is not right.", "bad_code", status.HTTP_401_UNAUTHORIZED)
        return _ok({
            "user": UserMeSerializer(user, context={"request": request}).data,
            **get_tokens_for_user(user, mfa=True),
        })


class MFAStepUpView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        d = mfa.get_device(request.user)
        if d is None or not d.confirmed:
            return _fail("Enrol an authenticator first.", "mfa_enroll_required", status.HTTP_403_FORBIDDEN)
        if not mfa.check_code(d, str(request.data.get("code") or "")):
            return _fail("That code is not right.", "bad_code", status.HTTP_401_UNAUTHORIZED)
        d.refresh_from_db()
        mfa.open_step_up(d)
        return _ok({"step_up_until": d.stepup_until.isoformat()})
