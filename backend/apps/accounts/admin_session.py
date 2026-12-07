"""P01 (AUDIT 12.1 for staff): idle and absolute time limits for staff on the admin API, enforced on the server.

- A sign-in is stamped with `sess_start` (seconds since the epoch). Token refresh keeps the claim, so the stamp
  follows the sign-in, not the token.
- Absolute limit: ADMIN_ABSOLUTE_TIMEOUT_HOURS after `sess_start` (default 12). Idle limit: ADMIN_IDLE_TIMEOUT_MINUTES
  without an admin call (default 30). Both answer 401 with errors.code `admin_session_expired` and a reason
  (`idle` or `absolute`), which the console shows as "signed out for safety". Refreshing the token cannot undo it.
- Only staff (a holder of an admin role) on /api/v1/admin-api/ and /api/v1/payments/admin/ are limited. Candidates
  and employers keep their normal sessions. A token made before this rule has no stamp: its `iat` is used.
- A limit of 0 turns that limit off (break-glass, set in the environment).
- The last-activity time lives in the cache. If the cache loses it, the next call counts as fresh (never the other
  way round), so a cache restart signs nobody out and lets nobody stay in past the absolute limit.
"""
from __future__ import annotations

import time

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import AuthenticationFailed

ADMIN_PREFIXES = ("/api/v1/admin-api/", "/api/v1/payments/admin/")
CODE = "admin_session_expired"


def idle_seconds() -> int:
    return int(getattr(settings, "ADMIN_IDLE_TIMEOUT_MINUTES", 30)) * 60


def absolute_seconds() -> int:
    return int(float(getattr(settings, "ADMIN_ABSOLUTE_TIMEOUT_HOURS", 12)) * 3600)


def stamp(refresh, sess_start=None) -> None:
    """Mark the sign-in on its refresh token (the access token copies it). A continuing session passes its old stamp."""
    refresh["sess_start"] = int(sess_start) if isinstance(sess_start, (int, float)) else int(time.time())


class AdminSessionExpired(AuthenticationFailed):
    def __init__(self, reason: str):
        super().__init__(detail={"code": CODE, "reason": reason})


def _who(user) -> str:
    """User id plus the account's creation time, so a reused id (a deleted account) never inherits another's state."""
    joined = getattr(user, "date_joined", None)
    return f"{user.pk}:{int(joined.timestamp() * 1000) if joined else 0}"


REVOKED_KEY = "sessions_revoked_after:{}"
REVOKE_WINDOW = 3600  # access tokens live 15 minutes; refresh tokens are blacklisted, so an hour covers the gap


def revoke_user_sessions(user) -> int:
    """Sign a user out everywhere, now: refresh tokens are blacklisted and every token issued before this moment is
    refused on its next call (not only after its 15 minutes). Used on role change, MFA reset and suspension."""
    import math

    from apps.core.mfa_admin_views import revoke_sessions

    cache.set(REVOKED_KEY.format(_who(user)), math.ceil(time.time()), timeout=REVOKE_WINDOW)
    return revoke_sessions(user)


def enforce(request, user, token) -> None:
    """Raise AdminSessionExpired when this staff sign-in is past a limit. Otherwise record the activity."""
    revoked_after = cache.get(REVOKED_KEY.format(_who(user)))
    if revoked_after is not None:
        try:
            issued = int(token.get("iat") or 0)
        except (TypeError, ValueError):
            issued = 0
        if issued < int(revoked_after):
            raise AuthenticationFailed(detail={"code": "session_revoked", "reason": "revoked"})
    path = getattr(request, "path", "") or ""
    if not path.startswith(ADMIN_PREFIXES):
        return
    from apps.core import rbac

    if not rbac.user_roles(user):
        return
    now = int(time.time())
    try:
        start = int(token.get("sess_start") or token.get("iat") or now)
    except (TypeError, ValueError):
        start = now
    absolute, idle = absolute_seconds(), idle_seconds()
    if absolute and now - start > absolute:
        raise AdminSessionExpired("absolute")
    key = f"adminsess:{_who(user)}:{start}"
    if idle:
        last = cache.get(key)
        if last is not None and now - int(last) > idle:
            raise AdminSessionExpired("idle")
    left = (absolute - (now - start)) if absolute else 24 * 3600
    cache.set(key, now, timeout=max(left, 60) + 60)
