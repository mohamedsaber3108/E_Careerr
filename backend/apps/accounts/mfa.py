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
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.core import signing
from django.utils import timezone
from rest_framework.permissions import BasePermission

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
    pepper = settings.SECRET_KEY.encode()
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


def check_code(device, code: str) -> bool:
    """Verify a TOTP or a recovery code. A used TOTP step or recovery code never works again."""
    from django.db import transaction

    from apps.accounts.models_mfa import StaffMFA

    with transaction.atomic():
        locked = StaffMFA.objects.select_for_update().get(pk=device.pk)
        step = match_step(locked.secret, code)
        if step is not None:
            if step <= locked.last_step:
                return False
            locked.last_step = step
            locked.save(update_fields=["last_step"])
            return True
        h = _hash_backup(code or "")
        hashes = list(locked.backup_code_hashes or [])
        for known in hashes:
            if hmac.compare_digest(known, h):
                hashes.remove(known)
                locked.backup_code_hashes = hashes
                locked.save(update_fields=["backup_code_hashes"])
                return True
    return False


def make_login_token(user) -> str:
    return signing.dumps({"uid": user.pk}, salt=LOGIN_SALT)


def read_login_token(token: str):
    try:
        data = signing.loads(token, salt=LOGIN_SALT, max_age=LOGIN_MAX_AGE)
    except signing.BadSignature:
        return None
    return data.get("uid")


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
