"""
One kill switch per catalogue feature (go-live rule 1).

`core.FeatureFlag` row with the feature key. A missing row already means "on" (`flags.is_enabled(..., default=True)`),
so creating the row ON changes nothing for customers; it gives the admin a switch to flip. Existing rows are never touched.
"""
from __future__ import annotations

from apps.core.models import FeatureFlag

CATEGORY = "catalogue"


def ensure_switch(feature) -> FeatureFlag:
    flag, _ = FeatureFlag.objects.get_or_create(
        key=feature.key,
        defaults={"label": feature.label_en or feature.key, "category": CATEGORY, "is_enabled": True,
                  "description": "Kill switch for this catalogue feature. Off blocks it for everyone."})
    return flag


def ensure_all(feature_model) -> int:
    before = FeatureFlag.objects.count()
    for f in feature_model.objects.all():
        ensure_switch(f)
    return FeatureFlag.objects.count() - before
