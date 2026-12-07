"""M20.3b: audited emergency access for a Super Admin who cannot pass the authenticator step.

Flow (runbook: docs/runbooks/admin-break-glass.md):
1. On the server, as the app user: python manage.py admin_break_glass --email <who> --minutes 30 --reason "..."
   The command prints a one-time code ("bg-" + 24 hex digits) once. Only its hash is stored.
2. The person signs in with their password, and on the two-step page types the code instead of an authenticator code.
   It works once, for that account only, until the window ends. The session then counts as two-step verified.
3. Issue, use, and a wrong try all leave AuditEvent rows. Issue and use raise a critical security notification
   and send an e-mail to the account owner. The Security centre lists every code with its state.

shortcut: the code skips the authenticator only on the Django admin sign-in page (the one admin), not on the
old API sign-in. Upgrade only if the API console comes back.
"""
from __future__ import annotations

import hmac
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts import mfa
from apps.accounts.models_mfa import BreakGlassCode

PREFIX = "bg-"
MAX_MINUTES = 120


class BreakGlassError(Exception):
    pass


def _hash(code: str) -> str:
    return mfa._hash_backup(code)


def looks_like_code(value: str) -> bool:
    return (value or "").strip().lower().startswith(PREFIX)


def _cli_audit(action: str, user, reason: str, after: dict, result: str = "allowed", request=None):
    from apps.core.audit import record

    record(request=request, actor=user if request is not None else None, action=action,
           target=f"user:{user.pk}", result=result, reason=reason, after=after)


def _alert(user, title: str, body: str, key: str):
    from apps.core.admin_notifications import raise_notification

    raise_notification(category="security", severity="critical", title=title, body=body, dedupe_key=key,
                       entity_ref=f"user:{user.pk}")


def issue(user, *, minutes: int, reason: str) -> tuple[str, BreakGlassCode]:
    """Make a code for one account. Earlier unused codes of that account are revoked. Returns (plain code, row)."""
    if not user.is_active or not (user.is_superuser or "super_admin" in _roles(user)):
        raise BreakGlassError("Break-glass is only for an active Super Admin account.")
    if not (1 <= minutes <= MAX_MINUTES):
        raise BreakGlassError(f"Minutes must be between 1 and {MAX_MINUTES}.")
    reason = (reason or "").strip()
    if not reason:
        raise BreakGlassError("A reason is required.")
    now = timezone.now()
    code = PREFIX + secrets.token_hex(12)
    with transaction.atomic():
        revoked = BreakGlassCode.objects.filter(user=user, used_at__isnull=True, revoked_at__isnull=True,
                                                expires_at__gt=now).update(revoked_at=now)
        row = BreakGlassCode.objects.create(user=user, code_hash=_hash(code), reason=reason[:300],
                                            expires_at=now + timedelta(minutes=minutes))
        from apps.core.models import AuditEvent

        AuditEvent.objects.create(
            actor=None, actor_email="cli", action="mfa.break_glass_issued", target=f"user:{user.pk}",
            result="allowed", reason=reason[:500],
            after={"code_id": row.pk, "expires_at": row.expires_at.isoformat(), "earlier_codes_revoked": revoked})
    _alert(user, f"Break-glass code issued for {user.email}",
           f"A one-time code that skips the authenticator was made on the server. It expires at "
           f"{row.expires_at:%Y-%m-%d %H:%M} UTC. Reason: {reason[:200]}", f"break-glass:issued:{row.pk}")
    mfa._notify_user(user, "A break-glass code was issued for your account",
                     "An administrator made a one-time emergency code for your account on the server. "
                     "If you did not ask for it, change your password and tell your administrator now.")
    return code, row


def _roles(user) -> set:
    from apps.core import rbac

    return rbac.user_roles(user)


def consume(user, code: str, request=None) -> bool:
    """True once when the code is right, unused, not revoked and inside its window. Every outcome is audited."""
    code = (code or "").strip()
    if not looks_like_code(code):
        return False
    now = timezone.now()
    h = _hash(code)
    with transaction.atomic():
        row = (BreakGlassCode.objects.select_for_update()
               .filter(user=user, used_at__isnull=True, revoked_at__isnull=True, expires_at__gt=now)
               .order_by("-created_at").first())
        ok = bool(row and hmac.compare_digest(row.code_hash, h))
        if ok:
            row.used_at = now
            row.used_ip = (getattr(request, "META", {}).get("REMOTE_ADDR") or "")[:45]
            row.save(update_fields=["used_at", "used_ip"])
    if not ok:
        _cli_audit("mfa.break_glass_failed", user, "wrong, used or expired break-glass code", {}, "denied", request)
        return False
    _cli_audit("mfa.break_glass_used", user, "break-glass code accepted; authenticator skipped once",
               {"code_id": row.pk}, "allowed", request)
    _alert(user, f"Break-glass code used by {user.email}",
           f"The one-time code was used to sign in without the authenticator (from {row.used_ip or 'unknown address'}).",
           f"break-glass:used:{row.pk}")
    mfa._notify_user(user, "A break-glass code was used on your account",
                     "Your account signed in to the admin with a one-time emergency code instead of the authenticator. "
                     "If this was not you, change your password and tell your administrator now.")
    return True


def state(row: BreakGlassCode, now=None) -> str:
    now = now or timezone.now()
    if row.used_at:
        return "used"
    if row.revoked_at:
        return "revoked"
    return "expired" if row.expires_at <= now else "active"
