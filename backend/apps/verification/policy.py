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
    data = {"unverified_policy": DEFAULT_POLICY, "resolver_threshold": DEFAULT_THRESHOLD}
    try:
        from apps.verification.models import ApplyLinkSetting

        row = ApplyLinkSetting.objects.filter(pk=1).first()
        if row is not None and row.unverified_policy in POLICIES and 0 < row.resolver_threshold <= 1:
            data = {"unverified_policy": row.unverified_policy, "resolver_threshold": float(row.resolver_threshold)}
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
