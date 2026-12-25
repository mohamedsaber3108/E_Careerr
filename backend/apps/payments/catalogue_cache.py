"""
Cache for the public catalogue: 60 seconds, one entry per audience filter, no user data in the key or the body.

The key carries a version number. Anything that can change the public page bumps it (`invalidate`), so the next
request rebuilds: a saved or deleted switch, plan, matrix cell, price, package, add-on, bundle, feature or pricing setting,
and the explicit calls when a price is approved or switched on (those use queryset updates, which send no signal).
"""
from __future__ import annotations

import time

from django.core.cache import cache
from django.db.models.signals import post_delete, post_save

TTL = 60
VERSION_KEY = "payments:catalogue:version"


def _version() -> int:
    v = cache.get(VERSION_KEY)
    if v is None:
        v = time.time_ns()
        cache.add(VERSION_KEY, v, None)
        v = cache.get(VERSION_KEY) or v
    return v


def key_for(audience: str | None) -> str:
    return f"payments:catalogue:{_version()}:{audience or 'all'}"


def get(audience):
    return cache.get(key_for(audience))


def put(audience, data) -> None:
    cache.set(key_for(audience), data, TTL)


def invalidate(*_args, **_kwargs) -> None:
    cache.set(VERSION_KEY, time.time_ns(), None)


def connect() -> None:
    from .models import (AddonSpec, Bundle, BundleItem, Feature, Package, Plan, PlanFeature, PlanPrice,
                         PricingSetting)

    from apps.core.models import FeatureFlag

    for model in (FeatureFlag, Plan, PlanFeature, PlanPrice, Package, AddonSpec, Bundle, BundleItem, Feature, PricingSetting):
        post_save.connect(invalidate, sender=model, dispatch_uid=f"catalogue-cache-save-{model.__name__}")
        post_delete.connect(invalidate, sender=model, dispatch_uid=f"catalogue-cache-delete-{model.__name__}")
