"""Master spec 8.2: for one user or company, which source gave each feature its effective value.

The effective value always comes from `entitlements.resolve`, the same call the gates use, so this page can never
disagree with what the customer gets. This module only adds the explanation: where the plan came from, what an
add-on added, which grants touched the feature, and whether a feature switch or override turned it off.
"""
from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from . import entitlements as ent
from .models import AddonPurchase, Feature, Subscription

SOURCE_LABELS = {
    "override": "Switched off by a feature switch or override",
    "grant": "Admin grant",
    "addon": "Plan plus add-on",
    "plan": "Plan",
    "default": "Default (no plan value)",
}


def plan_origin(subject: ent.Subject) -> dict:
    """Where the subject's plan comes from: a subscription (with its order), a plan grant, the old plan, or free."""
    now = timezone.now()
    sub = (Subscription.objects.filter(subject_type=subject.type, subject_id=subject.id,
                                       status__in=ent.LIVE_STATUSES)
           .filter(Q(current_period_end__isnull=True) | Q(current_period_end__gt=now))
           .select_related("plan", "order").order_by("-current_period_start").first())
    if sub:
        ref = sub.order.reference if sub.order_id else ""
        return {"kind": "subscription" if ref else "subscription_no_order", "plan": sub.plan.slug, "order": ref,
                "until": sub.current_period_end}
    plan = ent.plan_for(subject)
    slug = getattr(plan, "slug", "") if plan is not None else ""
    granted = ent._live_grants(subject, None).filter(kind="plan", plan__isnull=False).last()
    if granted and plan is not None and granted.plan.slug == slug:
        return {"kind": "grant", "plan": slug, "order": "", "until": granted.expires_at}
    if not slug:
        return {"kind": "none", "plan": "", "order": "", "until": None}
    # No subscription and no plan grant: the old core plan, else the audience's free plan (engine order).
    return {"kind": "free" if slug.endswith("-free") else "legacy", "plan": slug, "order": "", "until": None}


def sources_for(subject) -> dict:
    subject = ent.subject_of(subject)
    plan = ent.plan_for(subject)
    now = timezone.now()
    addons = list(AddonPurchase.objects.filter(subject_type=subject.type, subject_id=subject.id,
                                               revoked_at__isnull=True, starts_at__lte=now)
                  .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).select_related("order"))
    real_plan = plan if getattr(plan, "pk", None) else None
    grants = list(ent._live_grants(subject, real_plan))
    rows = []
    for feature in Feature.objects.filter(is_active=True).order_by("key"):
        r = ent.resolve(subject, feature.key)
        plan_value = ent._plan_value(plan, feature) if plan is not None else None
        addon_extra = sum(int((a.grants_json or {}).get(feature.key, 0) or 0) for a in addons)
        touching = []
        for g in grants:
            key = ("ai_credits" if g.kind == "ai_credits" else (g.feature.key if g.feature_id else None))
            if g.kind == "addon":
                if feature.key in ((g.payload_json or {}).get("grants") or {}):
                    touching.append(g)
            elif key == feature.key:
                touching.append(g)
        if r.switched_off:
            kind = "override"
        elif r.source == "grant":
            kind = "grant"
        elif addon_extra and feature.type == "limit":
            kind = "addon"
        elif r.source != "none" and plan_value is not None:
            kind = "plan"
        else:
            kind = "default"
        rows.append({
            "feature": feature, "key": feature.key, "label": feature.label_en, "type": feature.type,
            "value": r.value, "unlimited": r.unlimited, "source_kind": kind, "source_label": SOURCE_LABELS[kind],
            "plan_value": plan_value, "addon_extra": addon_extra,
            "grants": [{"kind": g.kind, "reason": g.reason, "expires_at": g.expires_at} for g in touching],
            "switched_off": r.switched_off,
        })
    return {"subject": subject, "plan": getattr(plan, "slug", ""), "origin": plan_origin(subject),
            "addons": [{"package": a.package.name if a.package_id else "", "order":
                        a.order.reference if a.order_id else "", "expires_at": a.expires_at} for a in addons],
            "rows": rows}
