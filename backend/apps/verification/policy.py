"""Spec 02: read the admin policy for jobs without a verified link and the resolver threshold.

Reads never raise: a missing row or table gives the defaults (label, 0.85).
"""
from __future__ import annotations

import logging

from django.core.cache import cache

logger = logging.getLogger(__name__)

CACHE_KEY = "verification:apply_link_setting:v1"
CACHE_SECONDS = 30
POLICIES = ("label", "hide")
DEFAULT_POLICY = "label"
DEFAULT_THRESHOLD = 0.85


def _load() -> dict:
    data = cache.get(CACHE_KEY)
    if data is not None:
        return data
    data = {"unverified_policy": DEFAULT_POLICY, "resolver_threshold": DEFAULT_THRESHOLD,
            "require_fresh_check_hours": 0}
    try:
        from apps.verification.models import ApplyLinkSetting

        row = ApplyLinkSetting.objects.filter(pk=1).first()
        if row is not None and row.unverified_policy in POLICIES and 0 < row.resolver_threshold <= 1:
            data = {"unverified_policy": row.unverified_policy, "resolver_threshold": float(row.resolver_threshold),
                    "require_fresh_check_hours": int(row.require_fresh_check_hours or 0)}
    except Exception:
        logger.warning("apply_link_setting_unreadable", exc_info=True)
        return data  # not cached: try again next time
    cache.set(CACHE_KEY, data, CACHE_SECONDS)
    return data


def clear_cache() -> None:
    cache.delete(CACHE_KEY)


def unverified_policy() -> str:
    return _load()["unverified_policy"]


def resolver_threshold() -> float:
    return _load()["resolver_threshold"]


def require_fresh_check_hours() -> int:
    """0 (default) means the freshness rule is off."""
    return _load()["require_fresh_check_hours"]


def save_reverify_summary(summary: dict, history_limit: int = 30) -> None:
    """Remember the last re-verification run for the admin screen, and keep a short history of run rows. Never raises."""
    try:
        from django.utils import timezone

        from apps.verification.models import ApplyLinkSetting

        row, _ = ApplyLinkSetting.objects.get_or_create(pk=1)
        old = row.last_reverify_summary if isinstance(row.last_reverify_summary, dict) else {}
        history = list(old.get("history") or [])
        run = {k: v for k, v in summary.items() if k != "history"}
        history = ([run] + history)[:history_limit]
        row.last_reverify_summary = {**run, "history": history}
        row.last_reverify_at = timezone.now()
        row.save(update_fields=["last_reverify_summary", "last_reverify_at"])
        clear_cache()
    except Exception:
        logger.warning("reverify_summary_not_saved", exc_info=True)
