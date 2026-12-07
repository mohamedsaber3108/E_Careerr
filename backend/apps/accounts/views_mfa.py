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
from apps.accounts.serializers import UserMeSerializer
from apps.accounts.cookie_auth import attach_cookies, token_payload
from apps.accounts.views import AuthRateThrottle, get_tokens_for_user
from apps.core.audit import record


def _ok(data, code=status.HTTP_200_OK):
    return Response({"success": True, "data": data, "message": "", "errors": None}, status=code)


def _fail(message, code, http_status=status.HTTP_400_BAD_REQUEST, **extra):
    return Response({"success": False, "data": None, "message": message, "errors": {"code": code, **extra}},
                    status=http_status)


def _code_failure(result: mfa.CodeResult, bad_status=status.HTTP_400_BAD_REQUEST):
    """The answer for a code that was not accepted: locked, already used, or wrong."""
    if result.status == "locked":
        wait = max(1, int((result.locked_until - timezone.now()).total_seconds()))
        return _fail(f"Too many wrong codes. Try again in {max(1, wait // 60)} minutes.", "mfa_locked",
                     status.HTTP_429_TOO_MANY_REQUESTS, retry_after=wait)
    if result.status == "reused":
        return _fail("That code was already used. Wait for the next code (up to 30 seconds).", "code_reused", bad_status)
    return _fail("That code is not right.", "bad_code", bad_status)


class MFAStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        d = mfa.get_device(request.user)
        left = len(d.backup_code_hashes or []) if d else 0
        return _ok({
            "required": mfa.mfa_required_setting(),
            "is_staff": mfa.is_staff_user(request.user),
            "enrolled": bool(d),
            "confirmed": bool(d and d.confirmed),
            "session_verified": mfa.request_has_mfa(request),
            "step_up_until": d.stepup_until.isoformat() if d and d.stepup_until else None,
            "recovery_codes_left": left,
            "recovery_low": bool(d and d.confirmed and left <= mfa.LOW_RECOVERY),
            "locked_until": d.locked_until.isoformat() if d and d.locked_until and d.locked_until > timezone.now() else None,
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
        record(request=request, actor=request.user, action="mfa.enrol_started", target=f"user:{request.user.pk}",
               result="allowed", reason="first-time setup of two-step sign-in")
        mfa._notify_user(request.user, "Two-step sign-in setup was started on your account",
                         "Someone signed in with your password and started setting up two-step sign-in. "
                         "If this was not you, change your password and tell your administrator now.")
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
        # Codes are checked against the pending secret with the same per-user lock as sign-in.
        result = mfa.verify_code(d, str(request.data.get("code") or ""), request=request, context="enrol_confirm")
        if not result.ok:
            return _code_failure(result)
        codes, hashes = mfa.make_backup_codes()
        d.refresh_from_db()
        d.confirmed_at = timezone.now()
        d.backup_code_hashes = hashes
        d.save(update_fields=["confirmed_at", "backup_code_hashes"])
        record(request=request, actor=request.user, action="mfa.enrol_confirmed", target=f"user:{request.user.pk}",
               result="allowed", reason="two-step sign-in is on")
        mfa._notify_user(request.user, "Two-step sign-in is now on for your account",
                         "An authenticator app was added to your account. If this was not you, ask a Super Admin "
                         "to reset it and change your password now.")
        # Same session, so the absolute limit keeps counting from the original sign-in.
        started = getattr(request.auth, "get", lambda *_: None)("sess_start")
        tokens = get_tokens_for_user(request.user, mfa=True, sess_start=started)
        return attach_cookies(_ok({"recovery_codes": codes, **token_payload(request, tokens)}), tokens)


class MFAVerifyView(APIView):
    """Second step of sign-in: mfa_token from the login answer plus a code."""

    permission_classes = [AllowAny]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        uid, jti = mfa.read_login_token(str(request.data.get("mfa_token") or ""))
        user = get_user_model().objects.filter(pk=uid, is_active=True).first() if uid else None
        d = mfa.get_device(user) if user else None
        if user is None or d is None or not d.confirmed or not mfa.login_token_attempt(jti):
            return _fail("Sign in again.", "mfa_token_invalid", status.HTTP_401_UNAUTHORIZED)
        result = mfa.verify_code(d, str(request.data.get("code") or ""), request=request, context="login")
        if not result.ok:
            return _code_failure(result, status.HTTP_401_UNAUTHORIZED)
        mfa.burn_login_token(jti)  # one ticket, one sign-in
        tokens = get_tokens_for_user(user, mfa=True)
        data = {
            "user": UserMeSerializer(user, context={"request": request}).data,
            **token_payload(request, tokens),
        }
        if result.used_recovery:
            data["recovery_codes_left"] = result.recovery_left
            data["recovery_low"] = result.recovery_left <= mfa.LOW_RECOVERY
        return attach_cookies(_ok(data), tokens)


class MFAStepUpView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthRateThrottle]

    def post(self, request):
        d = mfa.get_device(request.user)
        if d is None or not d.confirmed:
            return _fail("Enrol an authenticator first.", "mfa_enroll_required", status.HTTP_403_FORBIDDEN)
        result = mfa.verify_code(d, str(request.data.get("code") or ""), request=request, context="step_up")
        if not result.ok:
            return _code_failure(result, status.HTTP_401_UNAUTHORIZED)
        d.refresh_from_db()
        mfa.open_step_up(d)
        out = {"step_up_until": d.stepup_until.isoformat()}
        if result.used_recovery:
            out["recovery_codes_left"] = result.recovery_left
            out["recovery_low"] = result.recovery_left <= mfa.LOW_RECOVERY
        return _ok(out)


class MFARecoveryCodesView(APIView):
    """New set of 8 recovery codes (the old ones stop working). Needs a fresh code (step-up)."""

    permission_classes = [IsAuthenticated, mfa.RequiresStepUp]

    def post(self, request):
        d = mfa.get_device(request.user)
        if d is None or not d.confirmed:
            return _fail("Enrol an authenticator first.", "mfa_enroll_required", status.HTTP_403_FORBIDDEN)
        codes, hashes = mfa.make_backup_codes()
        with transaction.atomic():
            d = StaffMFA.objects.select_for_update().get(pk=d.pk)
            before = len(d.backup_code_hashes or [])
            d.backup_code_hashes = hashes
            d.save(update_fields=["backup_code_hashes"])
        record(request=request, actor=request.user, action="mfa.recovery_codes_regenerated",
               target=f"user:{request.user.pk}", result="allowed", reason=f"{before} old codes replaced by {len(hashes)}")
        mfa._notify_user(request.user, "New recovery codes were made for your account",
                         "Your old recovery codes no longer work. If this was not you, tell your administrator now.")
        return _ok({"recovery_codes": codes})
