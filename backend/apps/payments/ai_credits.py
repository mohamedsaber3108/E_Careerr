"""
AI usage as `ai_credits` (spec 01b task 7, on the spec 07 entitlement engine).

The gateway calls `precheck()` before a provider call and `charge()` after a successful one, so a failed
call never costs credits. Nothing here keeps its own counter: the engine's `check` and `consume` do it.
With both `entitlements_enforced` and `entitlements_shadow` off every function returns at once and touches
nothing. In shadow mode credits are counted and would-be refusals recorded, but nothing is refused.
"""
from __future__ import annotations

import logging

from . import entitlements as ent

logger = logging.getLogger(__name__)

FEATURE_KEY = "ai_credits"


def _user(user_id):
    if not user_id:
        return None  # system call (no user): exempt
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.filter(pk=user_id).first()
    if user is None or user.is_staff or user.is_superuser:
        return None  # staff are exempt
    return user


def cost_of(action: str) -> int:
    """Credits one call of this action costs (admin-editable `ai_credit_weights`, default 1)."""
    return ent.ai_credit_cost(action or "unknown", 1)


def _active() -> bool:
    """On when enforcing, and in shadow mode (spec 14 T2) so the report sees AI use too."""
    if ent.mode() == "off":
        return False
    from .models import Feature

    return Feature.objects.filter(key=FEATURE_KEY).exists()


def precheck(user_id, action: str) -> None:
    """Raise EntitlementDenied (402 upgrade_required) when the caller cannot afford this call.

    In shadow mode it only counts a would-be refusal and never raises, so AI calls behave exactly as with the
    switches off.
    """
    if not _active():
        return
    user = _user(user_id)
    cost = cost_of(action)
    if user is None or cost <= 0:
        return
    if ent.mode() == "shadow":
        try:
            ent.check_user(user, FEATURE_KEY, cost)
        except ent.EntitlementDenied:
            pass  # shadow refuses nothing (a switched-off ai_credits row is handled by the gateway's own switch)
        except Exception:  # noqa: BLE001 - shadow must never break an AI call that off mode lets through
            logger.warning("ai_credits_shadow_precheck_failed", exc_info=True)
        return
    ent.check_user(user, FEATURE_KEY, cost)


def charge(user_id, action: str, units: int = 1) -> None:
    """Count the credits of one successful call (`units` x the action weight, for example voice minutes).
    Never raises: the answer was already produced."""
    try:
        if not _active():
            return
        user = _user(user_id)
        cost = cost_of(action) * max(int(units), 1)
        if user is None or cost <= 0:
            return
        with ent.shadow_muted():  # precheck already counted this call's would-be refusal
            ent.consume(ent.pick_subject(user, FEATURE_KEY), FEATURE_KEY, cost)
    except ent.EntitlementDenied:
        logger.info("ai_credits_overdrawn_by_race")
    except Exception:
        logger.exception("ai_credits_charge_failed")


def balance(user) -> dict:
    """Remaining credits for the usage panel: {limit, used, remaining, unlimited}."""
    subject = ent.pick_subject(user, FEATURE_KEY)
    r = ent.resolve(subject, FEATURE_KEY)
    used = ent.used(subject, FEATURE_KEY)
    unlimited = r.unlimited
    limit = None if unlimited else int(r.value or 0)
    return {"limit": limit, "used": used, "unlimited": unlimited,
            "remaining": None if unlimited else max(0, limit - used), "enforced": ent.enforced()}


def summary(limit: int = 10) -> dict:
    """Admin usage panel: credits counted this period, and the heaviest subjects. Read only."""
    from django.db.models import Sum

    from .models import Feature, UsageCounter

    feature = Feature.objects.filter(key=FEATURE_KEY).first()
    out = {"enforced": ent.enforced(), "configured": feature is not None, "total_used": 0, "top": []}
    if feature is None:
        return out
    rows = UsageCounter.objects.filter(feature=feature, period_start=ent.period_start(feature.period))
    out["total_used"] = rows.aggregate(t=Sum("used"))["t"] or 0
    out["top"] = [{"subject_type": r.subject_type, "subject_id": r.subject_id, "used": r.used}
                  for r in rows.order_by("-used")[:limit]]
    return out
