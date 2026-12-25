"""Change plans, limits, prices and wording as one draft: check it, see who it touches, publish it, undo it.

Payload (only what changes):
    {"plans": {slug: {name_en, name_ar, tagline_en, tagline_ar, benefits, highlight, is_public,
                      "values": {feature key: value or None}, "prices": [{interval, currency, amount}]}},
     "features": {key: {label_en, label_ar, group, sort}}}

Publishing goes through `core.approvals` (`pricing.plans_publish`). The snapshot taken at that moment is what undo
restores. Undo leaves alone anything a person changed after the publish, and says so.
"""
from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Max, Sum
from django.utils import timezone

from apps.core import approvals
from apps.core.audit import record_strict
from apps.core.models import ApprovalRequest

from . import catalogue_cache, price_schedule
from .admin_pricing import PERM, _Bad, clean_value
from .catalogue_suggested import ADMIN_SOURCE, VAT_DEFAULT
from .models import Feature, Plan, PlanChange, PlanFeature, PlanPrice, PricingSetting, Subscription, UsageCounter

ACTION = "pricing.plans_publish"
PLAN_TEXT = {"name_en": 120, "name_ar": 120, "tagline_en": 200, "tagline_ar": 200}
FEATURE_TEXT = {"label_en": 120, "label_ar": 120, "group": 20}
INTERVALS = ("month", "quarter", "year")
CURRENCIES = ("EGP", "USD")
LIVE_SUBSCRIPTION = ("active", "trial", "past_due")

WARN_SHARE, CONFIRM_SHARE = 50, 80        # percent of what is left of the price
ASSUMED_USD_PER_CREDIT = Decimal("0.0006")  # used until there are enough real calls
MIN_REAL_CALLS = 200
PAYMENT_FEE = Decimal("0.03")
FALLBACK_EGP_PER_USD = Decimal("53.85")


# ── Check ─────────────────────────────────────────────────────────────────────
def _text(raw, limit: int, field: str) -> str:
    if not isinstance(raw, str) or len(raw) > limit:
        raise _Bad(f"{field}: text of {limit} characters or fewer.", "bad_value", field)
    return raw.strip()


def clean(payload: dict) -> dict:
    """A checked copy of the payload. Raises _Bad on anything unknown."""
    plans_in, features_in = payload.get("plans") or {}, payload.get("features") or {}
    feats = {f.key: f for f in Feature.objects.all()}
    known = set(Plan.objects.filter(slug__in=list(plans_in)).values_list("slug", flat=True))
    plans: dict[str, dict] = {}
    for slug, spec in plans_in.items():
        if slug not in known:
            raise _Bad(f"Unknown plan: {slug}.", "unknown_plan", slug)
        out: dict = {k: _text(spec[k], n, k) for k, n in PLAN_TEXT.items() if k in spec}
        if out.get("name_en") == "":
            raise _Bad("name_en: a plan needs a name.", "bad_value", "name_en")
        for k in ("highlight", "is_public"):
            if k in spec:
                out[k] = bool(spec[k])
        if "benefits" in spec:
            unknown = [k for k in spec["benefits"] if k not in feats]
            if unknown:
                raise _Bad(f"Unknown feature: {', '.join(unknown)}.", "unknown_feature", "benefits")
            out["benefits"] = list(spec["benefits"])
        values = {}
        for key, raw in (spec.get("values") or {}).items():
            if key not in feats:
                raise _Bad(f"Unknown feature: {key}.", "unknown_feature", key)
            values[key] = None if raw is None else clean_value(feats[key], raw)
        prices = []
        for p in spec.get("prices") or []:
            amount = p.get("amount")
            if p.get("interval") not in INTERVALS or p.get("currency") not in CURRENCIES \
                    or isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                raise _Bad("A price needs an interval, EGP or USD, and an amount above zero.", "bad_price", "prices")
            prices.append({"interval": p["interval"], "currency": p["currency"], "amount": amount})
        out.update({k: v for k, v in (("values", values), ("prices", prices)) if v})
        plans[slug] = out
    features = {}
    for key, spec in features_in.items():
        if key not in feats:
            continue  # wording for a feature this database does not have yet: nothing to change
        out = {k: _text(spec[k], n, k) for k, n in FEATURE_TEXT.items() if k in spec}
        if "sort" in spec:
            out["sort"] = max(0, int(spec["sort"]))
        features[key] = out
    return {"plans": plans, "features": features}


def _live_price(plan: Plan, interval: str, currency: str) -> PlanPrice | None:
    return price_schedule.live_prices(plan.prices.filter(interval=interval, currency=currency)) \
        .order_by("-version").first()


def diff(payload: dict) -> list[dict]:
    """What would change against the database now: [{plan, kind, key, before, after}]. Equal values are left out."""
    rows = []
    plans = {p.slug: p for p in Plan.objects.filter(slug__in=list(payload.get("plans") or {}))}
    for slug, spec in (payload.get("plans") or {}).items():
        plan = plans.get(slug)
        if plan is None:
            continue
        cells = {pf.feature.key: pf.value_json for pf in plan.plan_features.select_related("feature")}
        for key in (*PLAN_TEXT, "benefits", "highlight", "is_public"):
            if key in spec and spec[key] != getattr(plan, key):
                rows.append({"plan": slug, "kind": "text", "key": key, "before": getattr(plan, key), "after": spec[key]})
        for key, value in (spec.get("values") or {}).items():
            before = cells.get(key)
            if value != before or type(value) is not type(before):
                rows.append({"plan": slug, "kind": "value", "key": key, "before": before, "after": value})
        for p in spec.get("prices") or []:
            now = _live_price(plan, p["interval"], p["currency"])
            if now is None or now.amount != p["amount"]:
                rows.append({"plan": slug, "kind": "price", "key": f"{p['interval']} {p['currency']}",
                             "before": now.amount if now else None, "after": p["amount"]})
    feats = {f.key: f for f in Feature.objects.filter(key__in=list(payload.get("features") or {}))}
    for key, spec in (payload.get("features") or {}).items():
        for field, value in spec.items():
            if key in feats and getattr(feats[key], field) != value:
                rows.append({"plan": "", "kind": "feature", "key": f"{key}.{field}",
                             "before": getattr(feats[key], field), "after": value})
    return rows


# ── Who it touches, and what it can cost ──────────────────────────────────────
def _rank(feature: Feature, value):
    """A number that grows with how much the plan gives."""
    if value is None:
        return 0
    if feature.type == "enum":
        order = feature.enum_values or []
        return order.index(value) + 1 if value in order else 0
    if feature.type == "bool":
        return int(bool(value))
    return float("inf") if value == -1 else value


def impact(payload: dict) -> list[dict]:
    """Per plan: subscribers, keys that go up and down, and people already above a new limit this month."""
    from .entitlements import period_start

    rows = [r for r in diff(payload) if r["kind"] == "value"]
    feats = {f.key: f for f in Feature.objects.filter(key__in={r["key"] for r in rows})}
    subscribers = dict(Subscription.objects.filter(status__in=LIVE_SUBSCRIPTION, plan__slug__in={r["plan"] for r in rows})
                       .order_by().values_list("plan__slug").annotate(n=Count("subject_id", distinct=True)))
    out = []
    for slug in dict.fromkeys(r["plan"] for r in rows):
        up, down, above = [], [], 0
        for r in (x for x in rows if x["plan"] == slug):
            f = feats[r["key"]]
            before, after = _rank(f, r["before"]), _rank(f, r["after"])
            if after > before:
                up.append(r["key"])
            elif after < before:
                down.append(r["key"])
                if f.type == "limit" and f.period != "none":
                    on_plan = Subscription.objects.filter(plan__slug=slug, status__in=LIVE_SUBSCRIPTION)
                    above += UsageCounter.objects.filter(feature=f, period_start=period_start(f.period),
                                                         used__gt=max(0, int(r["after"] or 0)),
                                                         subject_id__in=on_plan.values("subject_id")).count()
        out.append({"plan": slug, "subscribers": subscribers.get(slug, 0), "up": up, "down": down,
                    "above_new_limit": above})
    return out


def usd_per_credit() -> tuple[Decimal, bool]:
    """(cost of one AI credit in dollars, True when it comes from real calls of the last 30 days)."""
    from datetime import timedelta

    from apps.intelligence.models import AIUsage

    from .entitlements import ai_credit_cost

    rows = (AIUsage.objects.filter(ok=True, user__isnull=False, created_at__gte=timezone.now() - timedelta(days=30))
            .order_by().values("feature").annotate(n=Count("id"), cost=Sum("cost_usd")))
    calls = credits = 0
    cost = Decimal(0)
    for r in rows:
        weight = ai_credit_cost(r["feature"], 1)
        calls += r["n"]
        credits += r["n"] * weight
        cost += r["cost"] or Decimal(0)
    if calls < MIN_REAL_CALLS or not credits or not cost:
        return ASSUMED_USD_PER_CREDIT, False
    return cost / credits, True


def _egp_per_usd() -> Decimal:
    rate = Decimal(str(getattr(settings, "AI_COST_EGP_PER_USD", 0) or 0))
    return rate if rate > 0 else FALLBACK_EGP_PER_USD


def cost_check(payload: dict) -> list[dict]:
    """Worst case per paid plan: every credit used, against what is left of one month's price after VAT and fees."""
    unit, real = usd_per_credit()
    vat_rate = (PricingSetting.objects.filter(key="vat").values_list("value_json", flat=True).first()
                or VAT_DEFAULT).get("rate_percent", 14)
    out = []
    for plan in Plan.objects.filter(slug__in=list(payload.get("plans") or {})).prefetch_related("plan_features__feature"):
        spec = payload["plans"][plan.slug]
        cells = {pf.feature.key: pf.value_json for pf in plan.plan_features.all()} | (spec.get("values") or {})
        amounts = {p.currency: p.amount for p in price_schedule.live_prices(plan.prices.filter(interval="month"))}
        amounts |= {p["currency"]: p["amount"] for p in spec.get("prices") or [] if p["interval"] == "month"}
        left = []
        if amounts.get("EGP"):
            left.append(Decimal(amounts["EGP"]) / 100 / (1 + Decimal(str(vat_rate)) / 100) / _egp_per_usd())
        if amounts.get("USD"):
            left.append(Decimal(amounts["USD"]) / 100)
        credits = cells.get("ai_credits") or 0
        if not left or not credits:
            continue
        keep = min(left) * (1 - PAYMENT_FEE)
        if credits == -1:
            out.append({"plan": plan.slug, "unlimited": True, "percent": None, "level": "confirm", "real": real})
            continue
        spend = unit * (int(credits) + max(0, int(cells.get("credits_rollover") or 0)))
        percent = int((spend / keep * 100).to_integral_value())
        level = "confirm" if percent > CONFIRM_SHARE else "warn" if percent > WARN_SHARE else "ok"
        out.append({"plan": plan.slug, "unlimited": False, "percent": percent, "level": level, "real": real,
                    "cost_usd": round(spend, 2), "left_usd": round(keep, 2)})
    return out


# ── Publish and undo ──────────────────────────────────────────────────────────
def request_publish(change: PlanChange, *, user, reason: str, confirm: str = "", request=None):
    if change.status != PlanChange.Status.DRAFT:
        raise _Bad("Only a draft can be published.", "not_draft")
    change.payload = clean(change.payload)
    if not diff(change.payload):
        raise _Bad("This draft changes nothing.", "no_change")
    risky = [c["plan"] for c in cost_check(change.payload) if c["level"] == "confirm"]
    if risky and confirm.strip() != "publish":
        raise _Bad(f"AI use alone could take most of the price of {', '.join(risky)}. Type publish to confirm.",
                   "confirm_cost", "confirm")
    with transaction.atomic():
        req = approvals.create_request(user=user, action=ACTION, payload={"change_id": change.pk},
                                       summary=f"Publish plan changes: {change.title}", request=request)
        change.status, change.reason, change.approval_id = PlanChange.Status.WAITING, reason[:300], req.pk
        change.save()
    return req


def _snapshot(payload: dict) -> dict:
    plans = {}
    for plan in Plan.objects.filter(slug__in=list(payload["plans"])):
        spec = payload["plans"][plan.slug]
        cells = {pf.feature.key: {"value": pf.value_json, "source": pf.source}
                 for pf in plan.plan_features.filter(feature__key__in=list(spec.get("values") or {}))
                 .select_related("feature")}
        prices = []
        for p in spec.get("prices") or []:
            now = _live_price(plan, p["interval"], p["currency"])
            prices.append({**p, "previous_id": now.pk if now else None})
        plans[plan.slug] = {"text": {k: getattr(plan, k) for k in spec if k not in ("values", "prices")},
                            "cells": cells, "prices": prices, "admin_edited": plan.admin_edited}
    features = {f.key: {k: getattr(f, k) for k in payload["features"][f.key]}
                for f in Feature.objects.filter(key__in=list(payload["features"]))}
    return {"plans": plans, "features": features}


def _new_price(plan: Plan, spec: dict, user) -> PlanPrice:
    same = PlanPrice.objects.filter(plan=plan, interval=spec["interval"], currency=spec["currency"])
    last = same.order_by("-version").first()
    package = last.package if last else None  # a dollar price has no SKU: checkout sells pounds only
    price = PlanPrice.objects.create(plan=plan, interval=spec["interval"], currency=spec["currency"],
                                     amount=spec["amount"], version=(same.aggregate(m=Max("version"))["m"] or 0) + 1,
                                     package=package, approved_at=timezone.now(), created_by=user)
    price_schedule.activate_price(price.pk)
    return price


def _set_cell(plan: Plan, feature: Feature, value, source: str) -> None:
    if value is None:
        PlanFeature.objects.filter(plan=plan, feature=feature).delete()
    else:
        PlanFeature.objects.update_or_create(plan=plan, feature=feature,
                                             defaults={"value_json": value, "source": source})


def publish(change: PlanChange) -> dict:
    """Apply the draft. The caller holds a transaction (approvals.decide does)."""
    payload = clean(change.payload)
    snapshot = _snapshot(payload)
    feats = {f.key: f for f in Feature.objects.all()}
    done = len(diff(payload))
    for plan in Plan.objects.select_for_update().filter(slug__in=list(payload["plans"])):
        spec = payload["plans"][plan.slug]
        for field in (k for k in spec if k not in ("values", "prices")):
            setattr(plan, field, spec[field])
        plan.admin_edited = True
        plan.save()
        for key, value in (spec.get("values") or {}).items():
            _set_cell(plan, feats[key], value, ADMIN_SOURCE)
        for row in snapshot["plans"][plan.slug]["prices"]:
            now = _live_price(plan, row["interval"], row["currency"])
            if now is None or now.amount != row["amount"]:
                row["new_id"] = _new_price(plan, row, change.created_by).pk
    for key, spec in payload["features"].items():
        Feature.objects.filter(key=key).update(**spec)
    change.payload, change.snapshot = payload, snapshot
    change.status, change.published_at = PlanChange.Status.PUBLISHED, timezone.now()
    change.save()
    catalogue_cache.invalidate()
    return {"change": change.pk, "rows": done}


def undo(change: PlanChange, *, user, reason: str, request=None) -> dict:
    """Put back what stood before. A value someone changed since the publish is left as it is."""
    kept = []
    with transaction.atomic():
        change = PlanChange.objects.select_for_update().get(pk=change.pk)
        if change.status != PlanChange.Status.PUBLISHED:
            raise _Bad("Only published changes can be undone.", "not_published")
        feats = {f.key: f for f in Feature.objects.all()}
        for plan in Plan.objects.select_for_update().filter(slug__in=list(change.snapshot["plans"])):
            old, new = change.snapshot["plans"][plan.slug], change.payload["plans"][plan.slug]
            for field, value in old["text"].items():
                if getattr(plan, field) == new[field]:
                    setattr(plan, field, value)
                else:
                    kept.append(f"{plan.slug}.{field}")
            plan.save()
            cells = {pf.feature.key: pf.value_json for pf in plan.plan_features.select_related("feature")}
            for key, value in (new.get("values") or {}).items():
                if cells.get(key) != value:
                    kept.append(f"{plan.slug}.{key}")
                    continue
                before = old["cells"].get(key) or {"value": None, "source": ""}
                _set_cell(plan, feats[key], before["value"], before["source"])
            for row in old["prices"]:
                if not row.get("new_id"):
                    continue
                now = _live_price(plan, row["interval"], row["currency"])
                if now is None or now.pk != row["new_id"]:
                    kept.append(f"{plan.slug}.{row['interval']} {row['currency']}")
                elif row["previous_id"]:
                    price_schedule.activate_price(row["previous_id"])
                else:
                    PlanPrice.objects.filter(pk=now.pk).update(is_active=False, valid_to=timezone.now())
        for key, spec in change.snapshot["features"].items():
            Feature.objects.filter(key=key).update(**spec)
        change.status, change.undone_at = PlanChange.Status.UNDONE, timezone.now()
        change.save()
        record_strict(request=request, actor=user, action="pricing.plans_undo", target=f"plan_change:{change.pk}",
                      result="allowed", status_code=200, reason=reason[:500], after={"kept": kept})
    catalogue_cache.invalidate()
    return {"kept": kept}


def _execute(req) -> dict:
    change = PlanChange.objects.select_for_update().get(pk=req.payload["change_id"])
    if change.status != PlanChange.Status.WAITING or change.approval_id != req.pk:
        raise ValueError("change is no longer waiting")
    return publish(change)


def refresh_status(change: PlanChange) -> PlanChange:
    """A refused, expired or failed approval gives the draft back to its author."""
    if change.status == PlanChange.Status.WAITING:
        state = ApprovalRequest.objects.filter(pk=change.approval_id).values_list("status", flat=True).first()
        if state in (None, "rejected", "expired", "failed"):
            change.status, change.approval_id = PlanChange.Status.DRAFT, None
            change.save(update_fields=["status", "approval_id", "updated_at"])
    return change


approvals.register(approvals.ApprovalAction(
    key=ACTION, request_permission=PERM, approve_permission=PERM, execute=_execute, risk="high",
    solo_after_minutes=approvals.SOLO_DELAY_MINUTES))
