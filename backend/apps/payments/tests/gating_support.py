"""Shared helpers for the per-area gating tests (spec 07 task 3).

Each area test proves two things on the real route:
  1. switch OFF (the default): a user who is out of allowance is NOT refused and nothing is counted;
  2. switch ON: the same user gets a structured 402 and, inside the allowance, the use is counted.
"""
from django.core.cache import cache
from django.core.management import call_command

from apps.core.models import FeatureFlag
from apps.payments import entitlements as ent
from apps.payments.models import Feature, UsageCounter


def seed_catalogue():
    call_command("seed_pricing_catalog", verbosity=0)
    cache.clear()


def switch(on: bool):
    FeatureFlag.objects.update_or_create(key=ent.ENFORCE_FLAG, defaults={"label": "x", "is_enabled": on})
    cache.clear()


def exhaust(subject, key: str):
    """Use up the whole current allowance of a periodic limit feature."""
    subject = ent.subject_of(subject)
    limit = ent.resolve(subject, key).value
    feature = Feature.objects.get(key=key)
    UsageCounter.objects.update_or_create(
        subject_type=subject.type, subject_id=subject.id, feature=feature,
        period_start=ent.period_start(feature.period), defaults={"used": int(limit)})
    return int(limit)


def refused(response) -> bool:
    """True when the response is an entitlement refusal (402 upgrade_required or 403 feature_disabled)."""
    if response.status_code not in (402, 403):
        return False
    body = response.json() if hasattr(response, "json") else {}
    errors = body.get("errors") or {}
    return isinstance(errors, dict) and errors.get("code") in ("upgrade_required", "feature_disabled")


def used(subject, key: str) -> int:
    return ent.used(subject, key)
