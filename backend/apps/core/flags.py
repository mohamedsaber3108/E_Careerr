"""
Spec 01 task 4: feature flags with kill switches, enforced on the server.

    from apps.core.flags import is_enabled, FeatureEnabled
    if is_enabled("rashid", user=request.user): ...
    permission_classes = [IsAuthenticated, FeatureEnabled("rashid")]

Rules
- FeatureFlag.is_enabled is the global switch and the kill switch. Off means off for everybody.
- An override (FeatureOverride) can turn the feature OFF for one scope at any time, or ON for
  one scope while the global switch is on. Precedence: user, company, plan, audience.
- A key with no row uses `default` (True for guards: the feature exists and is live).
- Reads are cached for CACHE_TTL seconds and the cache is cleared when a flag or override changes.
"""
from __future__ import annotations

import zlib

from django.core.cache import cache
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone
from rest_framework.permissions import BasePermission
import logging

logger = logging.getLogger(__name__)

CACHE_TTL = 30
PREFIX = "core:flag:v1:"


def _cache_key(key: str) -> str:
    return PREFIX + key


def _load(key: str) -> dict | None:
    from apps.core.models import FeatureFlag

    ck = _cache_key(key)
    hit = cache.get(ck)
    if hit is not None:
        return hit or None
    flag = FeatureFlag.objects.filter(key=key).first()
    if flag is None:
        cache.set(ck, {}, CACHE_TTL)
        return None
    data = {
        "enabled": flag.is_enabled,
        "expires_at": flag.expires_at,
        "employer_only": flag.employer_only,
        "users": [str(u) for u in (flag.enabled_for_users or [])],
        "percentage": flag.enabled_percentage or 0,
        "overrides": [
            (o.scope_type, o.scope_id, o.enabled, o.expires_at)
            for o in flag.overrides.all()
        ],
    }
    cache.set(ck, data, CACHE_TTL)
    return data


def audience_of(user) -> str:
    if user is None or not getattr(user, "is_authenticated", False):
        return "visitor"
    role = getattr(user, "role", "")
    if role == "admin":
        return "admin"
    if role == "employer":
        return "employer"
    return "candidate"


def company_of(user) -> str | None:
    """The user's company: their own employer profile, else an active accepted team membership."""
    try:
        profile = user.employer_profile
        if profile.company_id:
            return str(profile.company_id)
    except Exception:
        logger.warning("flags.company_of: suppressed error", exc_info=True)
    try:
        from apps.employers.models import EmployerTeamMember

        cid = (EmployerTeamMember.objects.filter(user_id=user.pk, is_active=True, accepted_at__isnull=False)
               .values_list("company_id", flat=True).first())
        return str(cid) if cid else None
    except Exception:
        return None


def is_enabled(key: str, *, user=None, company=None, plan=None, audience=None, default: bool = True) -> bool:
    data = _load(key)
    if data is None:
        return default
    now = timezone.now()
    if data["expires_at"] and now > data["expires_at"]:
        return False
    if not data["enabled"]:
        return False  # kill switch: nothing re-enables it
    uid = str(user.pk) if user is not None and getattr(user, "is_authenticated", False) else None
    scopes = [
        ("user", uid),
        ("company", str(company) if company else (company_of(user) if uid else None)),
        ("plan", str(plan) if plan else None),
        ("audience", audience or audience_of(user)),
    ]
    live = {(t, i): en for t, i, en, exp in data["overrides"] if not exp or exp > now}
    for scope_type, scope_id in scopes:
        if scope_id is not None and (scope_type, scope_id) in live:
            return live[(scope_type, scope_id)]
    if data["employer_only"] and audience_of(user) not in ("employer", "admin"):
        return False
    if uid and uid in data["users"]:
        return True
    pct = data["percentage"]
    if pct > 0:
        bucket = zlib.crc32(f"{uid or 'anon'}:{key}".encode()) % 100
        return bucket < pct
    return True


def FeatureEnabled(key: str, default: bool = True):
    """DRF permission class: refuse with code feature_disabled when the switch is off."""

    class _FeatureEnabled(BasePermission):
        message = {"code": "feature_disabled", "detail": "This feature is switched off right now."}

        def has_permission(self, request, view):
            return is_enabled(key, user=getattr(request, "user", None), default=default)

    _FeatureEnabled.__name__ = f"FeatureEnabled[{key}]"
    return _FeatureEnabled


def clear_cache(key: str) -> None:
    cache.delete(_cache_key(key))


@receiver([post_save, post_delete], sender="core.FeatureFlag")
def _flag_changed(sender, instance, **kwargs):
    clear_cache(instance.key)


@receiver([post_save, post_delete], sender="core.FeatureOverride")
def _override_changed(sender, instance, **kwargs):
    try:
        clear_cache(instance.flag.key)
    except Exception:  # the flag row is already gone (cascade); its own signal cleared the cache
        logger.debug("flags._override_changed: flag already gone", exc_info=True)


def refusal(key: str, request, default: bool = True):
    """In-body check for code that cannot use a permission class. None when allowed, else a 403 Response."""
    if is_enabled(key, user=getattr(request, "user", None), default=default):
        return None
    from rest_framework.response import Response

    return Response(
        {"success": False, "data": None, "message": "This feature is switched off right now.",
         "errors": {"code": "feature_disabled"}},
        status=403,
    )
