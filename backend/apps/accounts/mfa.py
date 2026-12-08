"""
Spec 01 tasks 2.1 and 2.2: TOTP (RFC 6238, SHA-1, 6 digits, 30 s) without a new package,
the MFA gate for staff, and step-up.

Rules
- Staff means: the user holds at least one admin role (apps.core.rbac.user_roles).
- settings.ADMIN_MFA_REQUIRED turns the gate on. Production default is on.
- A staff user with a confirmed device must pass a code at sign-in (LoginView returns an
  mfa_token, then POST /auth/mfa/verify/ returns the tokens with claim mfa=true).
- A staff user without a device can sign in, but admin endpoints refuse with code
  mfa_enroll_required until they enrol (so nobody is locked out of enrolment itself).
- Step-up: POST /auth/mfa/step-up/ with a fresh code opens a window (ADMIN_STEPUP_MINUTES,
  default 10). RequiresStepUp checks that window on the server.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.core import signing
from django.utils import timezone
from rest_framework.permissions import BasePermission, IsAdminUser

STEP = 30
DIGITS = 6
WINDOW = 1  # accept one step before and after (clock drift)
LOGIN_SALT = "accounts.mfa.login"
LOGIN_MAX_AGE = 300
BACKUP_COUNT = 8


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    return base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)


def totp_at(secret: str, step: int) -> str:
    digest = hmac.new(_key(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    num = (struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(num).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP)


def match_step(secret: str, code: str, now: float | None = None) -> int | None:
    """The step the code belongs to (within the drift window), else None."""
    code = (code or "").strip().replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    cur = current_step(now)
    for step in range(cur - WINDOW, cur + WINDOW + 1):
        if hmac.compare_digest(totp_at(secret, step), code):
            return step
    return None


def provisioning_uri(secret: str, email: str) -> str:
    issuer = getattr(settings, "MFA_ISSUER", "E-Career")
    return (f"otpauth://totp/{quote(issuer)}:{quote(email)}?secret={secret}"
            f"&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}")


def _hash_backup(code: str) -> str:
    # MFA_PEPPER is a key of its own. Without it the SECRET_KEY is used (older installs). Do not change either
    # one after codes were issued: every recovery code would stop working.
    pepper = (getattr(settings, "MFA_PEPPER", "") or settings.SECRET_KEY).encode()
    return hmac.new(pepper, code.strip().lower().encode(), hashlib.sha256).hexdigest()


def make_backup_codes() -> tuple[list[str], list[str]]:
    codes = [secrets.token_hex(5) for _ in range(BACKUP_COUNT)]
    return codes, [_hash_backup(c) for c in codes]


def mfa_required_setting() -> bool:
    return bool(getattr(settings, "ADMIN_MFA_REQUIRED", False))


def is_staff_user(user) -> bool:
    from apps.core import rbac

    return bool(rbac.user_roles(user))


def get_device(user):
    from apps.accounts.models_mfa import StaffMFA

    return StaffMFA.objects.filter(user_id=user.pk).first()


def has_confirmed_device(user) -> bool:
    d = get_device(user)
    return bool(d and d.confirmed)


LOCK_THRESHOLD = 5
LOCK_WINDOW = timedelta(minutes=10)
LOCK_DURATION = timedelta(minutes=15)
LOW_RECOVERY = 2
LOGIN_TOKEN_ATTEMPTS = 3


@dataclass
class CodeResult:
    """status: ok | bad | reused | locked. A reused code (right code, same 30 s step) does not count as a failure."""

    status: str
    locked_until: object = None
    used_recovery: bool = False
    recovery_left: int | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def verify_code(device, code: str, *, request=None, context: str = "verify") -> CodeResult:
    """Check a TOTP or recovery code with a per-user lock (5 wrong in 10 minutes, then 15 minutes).

    Every failure, every lock and every recovery-code use leaves an audit row, written after the
    transaction so the row survives the answer.
    """
    from django.db import transaction

    from apps.accounts.models_mfa import StaffMFA
    from apps.core.audit import record

    now = timezone.now()
    audit: list[dict] = []
    with transaction.atomic():
        d = StaffMFA.objects.select_for_update().get(pk=device.pk)
        if d.locked_until and d.locked_until > now:
            result = CodeResult("locked", d.locked_until)
            audit.append(dict(action="mfa.locked_attempt", result="denied", reason=f"{context}: device is locked"))
        else:
            step = match_step(d.secret, code)
            if step is not None and step > d.last_step:
                d.last_step = step
                d.failed_count, d.window_started_at, d.locked_until = 0, None, None
                d.save(update_fields=["last_step", "failed_count", "window_started_at", "locked_until"])
                result = CodeResult("ok")
                audit.append(dict(action=f"mfa.{context}", result="allowed", reason="totp accepted"))
            elif step is not None:
                result = CodeResult("reused")  # the right code, already used in this 30 s step
                audit.append(dict(action=f"mfa.{context}", result="denied", reason="code_reused"))
            else:
                h = _hash_backup(code or "")
                hashes = list(d.backup_code_hashes or [])
                match = next((k for k in hashes if hmac.compare_digest(k, h)), None)
                if match is not None:
                    hashes.remove(match)
                    d.backup_code_hashes = hashes
                    d.failed_count, d.window_started_at, d.locked_until = 0, None, None
                    d.save(update_fields=["backup_code_hashes", "failed_count", "window_started_at", "locked_until"])
                    result = CodeResult("ok", used_recovery=True, recovery_left=len(hashes))
                    audit.append(dict(action="mfa.recovery_code_used", result="allowed",
                                      reason=f"{len(hashes)} recovery codes left"))
                else:
                    if not d.window_started_at or now - d.window_started_at > LOCK_WINDOW:
                        d.failed_count, d.window_started_at = 1, now
                    else:
                        d.failed_count += 1
                    audit.append(dict(action=f"mfa.{context}", result="denied", reason="wrong_code"))
                    if d.failed_count >= LOCK_THRESHOLD:
                        d.locked_until = now + LOCK_DURATION
                        d.failed_count, d.window_started_at = 0, None
                        result = CodeResult("locked", d.locked_until)
                        audit.append(dict(action="mfa.locked", result="denied",
                                          reason=f"{LOCK_THRESHOLD} wrong codes in {int(LOCK_WINDOW.total_seconds() // 60)} minutes: locked for {int(LOCK_DURATION.total_seconds() // 60)} minutes"))
                    else:
                        result = CodeResult("bad")
                    d.save(update_fields=["failed_count", "window_started_at", "locked_until"])
    for row in audit:
        record(request=request, actor=device.user, target=f"user:{device.user_id}", **row)
    if result.status == "locked" and any(a["action"] == "mfa.locked" for a in audit):
        _notify_user(device.user, "Your two-step sign-in was locked",
                     "Five wrong codes were entered. Sign-in with a code is locked for 15 minutes. "
                     "If this was not you, tell your administrator.")
    return result


def check_code(device, code: str) -> bool:
    """Old name, kept for callers that only need yes or no."""
    return verify_code(device, code).ok


def _notify_user(user, subject: str, body: str) -> None:
    """A short e-mail to the account owner about a change to their two-step sign-in. Never raises."""
    import logging

    try:
        from django.core.mail import send_mail

        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
    except Exception:
        logging.getLogger(__name__).exception("mfa_notice_mail_failed")


def make_login_token(user) -> str:
    return signing.dumps({"uid": user.pk, "jti": secrets.token_hex(8)}, salt=LOGIN_SALT)


def read_login_token(token: str):
    """(user id, token id) or (None, None). The token is a signed 5-minute ticket."""
    try:
        data = signing.loads(token, salt=LOGIN_SALT, max_age=LOGIN_MAX_AGE)
    except signing.BadSignature:
        return None, None
    return data.get("uid"), data.get("jti") or ""


def login_token_attempt(jti: str) -> bool:
    """Count one try with this ticket. False once it was used up (3 tries) or burned by a success."""
    from django.core.cache import cache

    key = f"mfa:login:{jti}"
    cache.add(key, 0, LOGIN_MAX_AGE + 60)
    try:
        n = cache.incr(key)
    except ValueError:
        return False
    return n <= LOGIN_TOKEN_ATTEMPTS


def burn_login_token(jti: str) -> None:
    from django.core.cache import cache

    cache.set(f"mfa:login:{jti}", 10_000, LOGIN_MAX_AGE + 60)


def request_has_mfa(request) -> bool:
    auth = getattr(request, "auth", None)
    try:
        return bool(auth is not None and auth.get("mfa") is True)
    except Exception:
        return False


def mfa_block_reason(request) -> str | None:
    """None when the request may use admin endpoints, else the machine code to return."""
    if not mfa_required_setting():
        return None
    user = request.user
    if not (user and user.is_authenticated) or not is_staff_user(user):
        return None
    if not has_confirmed_device(user):
        return "mfa_enroll_required"
    if not request_has_mfa(request):
        return "mfa_required"
    return None


class RequiresMFA(BasePermission):
    """Use with admin classes that do not already go through HasAdminPermission or IsAdminRole."""

    message = "Multi-factor sign-in is required for staff."

    def has_permission(self, request, view):
        reason = mfa_block_reason(request)
        if reason:
            self.message = {"code": reason, "detail": "Multi-factor sign-in is required for staff."}
            return False
        return True


class RequiresStepUp(BasePermission):
    """Sensitive actions: a code entered in the last ADMIN_STEPUP_MINUTES. Off when MFA is off."""

    message = {"code": "step_up_required", "detail": "Confirm with your authenticator code first."}

    def has_permission(self, request, view):
        if not mfa_required_setting():
            return True
        user = request.user
        if not (user and user.is_authenticated):
            return False
        d = get_device(user)
        return bool(d and d.confirmed and d.stepup_until and d.stepup_until > timezone.now())


def open_step_up(device) -> None:
    minutes = int(getattr(settings, "ADMIN_STEPUP_MINUTES", 10))
    device.stepup_until = timezone.now() + timedelta(minutes=minutes)
    device.save(update_fields=["stepup_until"])


class IsStaffMFA(IsAdminUser):
    """DRF IsAdminUser plus the MFA gate. Use this, never the bare IsAdminUser (tests_mfa_gate.py checks)."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        reason = mfa_block_reason(request)
        if reason:
            self.message = {"code": reason, "detail": "Multi-factor sign-in is required for staff."}
            return False
        return True


# ── Django sessions (Django admin, plain Django views) ───────────────────────
# They sign in with a session cookie, not a JWT, so the claim is replaced by a session flag that is set
# after a code was accepted on the admin sign-in page (wrap_admin_login below).
SESSION_KEY = "staff_mfa"
SESSION_MAX_AGE = 8 * 3600


def django_session_ok(request) -> bool:
    data = getattr(request, "session", {}).get(SESSION_KEY) if hasattr(request, "session") else None
    user = getattr(request, "user", None)
    return bool(data and user is not None and data.get("uid") == user.pk and time.time() - data.get("at", 0) < SESSION_MAX_AGE)


def django_block_reason(request) -> str | None:
    """None, or mfa_enroll_required / mfa_required, for a signed-in Django-session user."""
    if not mfa_required_setting():
        return None
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated) or not is_staff_user(user) and not user.is_staff:
        return None
    if not has_confirmed_device(user):
        return "mfa_enroll_required"
    return None if django_session_ok(request) else "mfa_required"


def mark_django_session(request, user) -> None:
    """Remember in the session that this user passed a code (Django admin and other Django views)."""
    request.session[SESSION_KEY] = {"uid": user.pk, "at": time.time()}


def start_enrolment(user, request=None) -> str | None:
    """Secret of the pending device for a staff user, created on first call. None when a device is confirmed.

    A page refresh keeps the same secret, so an app that was already scanned still matches.
    """
    from django.db import transaction

    from apps.accounts.models_mfa import StaffMFA
    from apps.core.audit import record

    created = False
    with transaction.atomic():
        d = StaffMFA.objects.select_for_update().filter(user=user).first()
        if d and d.confirmed:
            return None
        if d is None:
            d = StaffMFA.objects.create(user=user, secret=new_secret())
            created = True
        secret = d.secret
    if created:
        record(request=request, actor=user, action="mfa.enrol_started", target=f"user:{user.pk}",
               result="allowed", reason="first-time setup of two-step sign-in (admin sign-in page)")
        _notify_user(user, "Two-step sign-in setup was started on your account",
                     "Someone signed in with your password and started setting up two-step sign-in. "
                     "If this was not you, change your password and tell your administrator now.")
    return secret


def confirm_enrolment(user, code: str, request=None) -> tuple[CodeResult, list[str] | None]:
    """Check the first code against the pending secret. On success the device is confirmed and the
    8 recovery codes are returned (shown once; only their hashes are stored)."""
    from apps.core.audit import record

    d = get_device(user)
    if d is None or d.confirmed:
        return CodeResult("bad"), None
    result = verify_code(d, code, request=request, context="enrol_confirm")
    if not result.ok:
        return result, None
    codes, hashes = make_backup_codes()
    d.refresh_from_db()
    d.confirmed_at = timezone.now()
    d.backup_code_hashes = hashes
    d.save(update_fields=["confirmed_at", "backup_code_hashes"])
    record(request=request, actor=user, action="mfa.enrol_confirmed", target=f"user:{user.pk}",
           result="allowed", reason="two-step sign-in is on")
    _notify_user(user, "Two-step sign-in is now on for your account",
                 "An authenticator app was added to your account. If this was not you, ask a Super Admin "
                 "to reset it and change your password now.")
    return result, codes


def wrap_admin_login(original):
    """Django admin sign-in. After the password every staff user needs a code: a user with a device enters it,
    a user without one enrols first on an Unfold page (QR code, first code, recovery codes shown once)."""

    def login(request, extra_context=None):
        from django.urls import reverse

        from apps.accounts import mfa_admin_pages

        user = getattr(request, "user", None)
        reason = django_block_reason(request) if user is not None and user.is_authenticated else None
        if reason is None:
            if request.method == "POST" and not request.POST.get("next"):
                # The Unfold sign-in form has no hidden "next" field, so Django would send a fresh sign-in to
                # LOGIN_REDIRECT_URL (/accounts/profile/, a 404). Land on the admin index instead.
                post = request.POST.copy()
                post["next"] = request.GET.get("next") or reverse("admin:index")
                request.POST = post
            return original(request, extra_context)
        return mfa_admin_pages.render(request, user, reason)

    return login
