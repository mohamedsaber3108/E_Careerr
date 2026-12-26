"""
Spec 07 task 3: the entitlement engine.

    from apps.payments import entitlements as ent
    ent.check(user, "cv_tailor")                  # raises EntitlementDenied
    ent.consume(user, "cv_tailor", amount=1)      # race-safe, counts toward the period
    permission_classes = [IsAuthenticated, RequiresFeature("cv_tailor", cost=1)]

Resolution (spec 07 requirement 2.1): active plan -> add-ons -> grants -> feature switches.
- plan:    a live payments.Subscription, else a live Grant of kind plan, else the legacy
           core.SubscriptionPlan (mapped, see LEGACY_MAP), else the audience's free plan.
- add-ons: AddonPurchase.grants_json adds to a limit.
- grants:  extra_limit / ai_credits add to a limit; feature_override replaces the value.
- switches: core.flags (the kill switch and per scope off overrides from spec 01 task 4).

Enforcement is OFF until the `entitlements_enforced` switch is on (default off), so shipping this
changes nothing for customers until the owner decides. When off, check() and consume() still
compute, but never refuse and never count.

Spec 14 T2, three modes (see `mode()`): off, shadow, enforce. Shadow is the `entitlements_shadow` switch with
enforcement off: every check that WOULD refuse adds one to EntitlementShadowCount (day, feature, plan, reason),
and the request goes on. The owner reads the totals in the admin before approving prices.

Limits: -1 is unlimited, 0 is not included. Bool features are True or False. Enum features hold one of
Feature.enum_values (ordered low to high). Subjects: a User or a Company, or a Subject tuple.
"""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.conf import settings

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.permissions import BasePermission

from apps.core import flags

from .catalogue_suggested import SUGGESTED_SOURCE
from .models import AddonPurchase, Feature, Grant, Plan, PlanFeature, Subscription, UsageCounter

ENFORCE_FLAG = "entitlements_enforced"
LIVE_STATUSES = ("active", "trial", "past_due")

# core.SubscriptionPlan field -> (feature key, converter). 0 means unlimited in the legacy plan.
LEGACY_MAP = {
    "job_posting_limit": ("job_posts_active", lambda v: -1 if not v else int(v)),
    "candidate_search_limit": ("candidate_search", lambda v: -1 if not v else int(v)),
    "seat_limit": ("seats", lambda v: -1 if not v else int(v)),
    "ai_features_enabled": ("ai_ranking", lambda v: -1 if v else 0),
}


@dataclass(frozen=True)
class Subject:
    type: str  # "user" or "company"
    id: str


def subject_of(obj) -> Subject:
    if isinstance(obj, Subject):
        return obj
    from apps.jobs.models import Company

    if isinstance(obj, Company):
        return Subject("company", str(obj.pk))
    return Subject("user", str(obj.pk))


def subjects_for_user(user) -> list[Subject]:
    """A company owner or member is gated by the company first, then by their own user."""
    out = []
    cid = flags.company_of(user) if getattr(user, "is_authenticated", False) else None
    if cid:
        out.append(Subject("company", cid))
    out.append(Subject("user", str(user.pk)))
    return out


class EntitlementDenied(APIException):
    """402 when more spend could fix it, 403 when the feature is switched off. Body is machine readable."""

    status_code = status.HTTP_402_PAYMENT_REQUIRED
    default_code = "upgrade_required"

    def __init__(self, payload: dict, http_status: int = 402):
        self.status_code = http_status
        self.errors_payload = payload
        super().__init__(detail=payload["message"], code=payload["code"])


@dataclass
class Resolved:
    key: str
    type: str
    period: str
    value: object          # bool, int, str, or None
    source: str            # plan slug, "grant", "none"
    switched_off: bool = False

    @property
    def unlimited(self) -> bool:
        return self.type == "limit" and self.value == -1


def _now():
    return timezone.now()


def _segment_ids(subject: Subject, plan: Plan | None) -> list[str]:
    ids = ["audience:employer" if subject.type == "company" else "audience:candidate"]
    if plan is not None:
        ids.append(f"plan:{plan.slug}")
    return ids


def _live_grants(subject: Subject, plan: Plan | None):
    now = _now()
    q = Q(target_type="all")
    q |= Q(target_type=subject.type, target_id=subject.id)
    q |= Q(target_type="segment", target_id__in=_segment_ids(subject, plan))
    return (Grant.objects.filter(q, revoked_at__isnull=True)
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .select_related("feature", "plan").order_by("created_at"))


def _free_plan(subject: Subject) -> Plan | None:
    slug = "employer-free" if subject.type == "company" else "individual-free"
    return Plan.objects.filter(slug=slug, is_active=True).first()


def plan_for(subject: Subject) -> Plan | None:
    sub = (Subscription.objects.filter(subject_type=subject.type, subject_id=subject.id, status__in=LIVE_STATUSES)
           .filter(Q(current_period_end__isnull=True) | Q(current_period_end__gt=_now()))
           .select_related("plan").order_by("-current_period_start").first())
    passed = _plan_from_pass(subject)
    if sub:
        # A pass lifts a lower plan for its days; it never lowers a higher one.
        return passed if passed is not None and passed.sort > sub.plan.sort else sub.plan
    if passed is not None:
        return passed
    granted = _live_grants(subject, None).filter(kind=Grant.Kind.PLAN, plan__isnull=False).last()
    if granted:
        return granted.plan
    legacy = _legacy_plan(subject)
    if legacy is not None:
        return legacy
    return _free_plan(subject)


def _plan_from_pass(subject: Subject) -> Plan | None:
    """The plan a live add-on gives for a few days (`grants_json` {"plan": slug}), for example the search pass."""
    row = (AddonPurchase.objects.filter(subject_type=subject.type, subject_id=subject.id, revoked_at__isnull=True,
                                        starts_at__lte=_now(), expires_at__gt=_now(), grants_json__has_key="plan")
           .order_by("-expires_at").first())
    return Plan.objects.filter(slug=row.grants_json["plan"], is_active=True).first() if row else None


def _legacy_plan(subject: Subject):
    """core.SubscriptionPlan for the subject, as the catalogue Plan when linked, else None."""
    from apps.core.permissions import resolve_active_plan

    obj = _object_for(subject)
    legacy = resolve_active_plan(obj) if obj is not None else None
    if legacy is None:
        return None
    return getattr(legacy, "catalogue_plan", None) or _LegacyOnly(legacy)


def _object_for(subject: Subject):
    if subject.type == "company":
        from apps.jobs.models import Company
        return Company.objects.filter(pk=subject.id).first()
    from django.contrib.auth import get_user_model
    return get_user_model().objects.filter(pk=subject.id).first()


class _LegacyOnly:
    """A core.SubscriptionPlan with no catalogue Plan yet: read through LEGACY_MAP."""

    def __init__(self, legacy):
        self.legacy = legacy
        self.slug = f"legacy:{legacy.name}"
        self.audience = ""
        self.pk = None


def _plan_value(plan, feature: Feature):
    if isinstance(plan, _LegacyOnly):
        for field, (key, conv) in LEGACY_MAP.items():
            if key == feature.key:
                return conv(getattr(plan.legacy, field))
        flags_map = getattr(plan.legacy, "feature_flags", None) or {}
        if isinstance(flags_map, dict) and flags_map.get(feature.key) is False:
            return False if feature.type == "bool" else 0
        return None  # legacy rule: unset keys stay enabled
    row = PlanFeature.objects.filter(plan=plan, feature=feature).first()
    if row is not None and row.source == SUGGESTED_SOURCE:
        return _not_limited(feature)  # second guard: a value nobody approved never limits anyone
    return row.value_json if row else None


def _not_limited(feature: Feature):
    """What "no limit" means for each feature type."""
    if feature.type == "limit" or feature.type == "number":
        return -1
    if feature.type == "enum":
        return (feature.enum_values or [True])[-1]
    return True


def _default_for(feature: Feature):
    return {"bool": False, "limit": 0, "enum": None, "number": 0}[feature.type]


def resolve(subject, key: str) -> Resolved:
    subject = subject_of(subject)
    feature = Feature.objects.filter(key=key, is_active=True).first()
    if feature is None:
        return Resolved(key, "bool", "none", True, "none")  # not in the catalogue: not gated
    plan = plan_for(subject)
    value = _plan_value(plan, feature) if plan is not None else None
    source = plan.slug if plan is not None else "none"
    if value is None and plan is not None and isinstance(plan, _LegacyOnly):
        value = True if feature.type == "bool" else -1
    if value is None:
        value = _default_for(feature)

    if feature.type == "limit" and value != -1:
        extra = 0
        for add in (AddonPurchase.objects.filter(subject_type=subject.type, subject_id=subject.id,
                                                 revoked_at__isnull=True, starts_at__lte=_now())
                    .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=_now()))):
            extra += int((add.grants_json or {}).get(key, 0) or 0)
        value = int(value) + extra

    real_plan = plan if isinstance(plan, Plan) else None
    live = list(_live_grants(subject, real_plan))
    for g in live:
        if g.kind != Grant.Kind.ADDON:
            continue
        # An admin-granted add-on counts exactly like a purchased one (add-on stage, before other grants), no order.
        given = (g.payload_json or {}).get("grants") or {}
        if feature.type == "limit" and value != -1:
            value = int(value) + int(given.get(key, 0) or 0)
        if key in given:
            source = "grant"
    for g in live:
        if g.kind == Grant.Kind.ADDON:
            continue
        gkey = "ai_credits" if g.kind == Grant.Kind.AI_CREDITS else (g.feature.key if g.feature_id else None)
        if gkey != key:
            continue
        if g.kind in (Grant.Kind.EXTRA_LIMIT, Grant.Kind.AI_CREDITS) and feature.type == "limit" and value != -1:
            value = int(value) + int((g.payload_json or {}).get("amount", 0))
        elif g.kind == Grant.Kind.FEATURE_OVERRIDE and "value" in (g.payload_json or {}):
            value = g.payload_json["value"]
        source = "grant"

    user_obj = _object_for(subject) if subject.type == "user" else None
    company = subject.id if subject.type == "company" else None
    on = flags.is_enabled(key, user=user_obj, company=company,
                          plan=plan.slug if plan is not None else None, default=True)
    return Resolved(key, feature.type, feature.period, value, source, switched_off=not on)


def billing_tz() -> ZoneInfo:
    """Monthly and yearly allowances reset at midnight in this zone (settings.BILLING_TIME_ZONE, default Cairo)."""
    return ZoneInfo(getattr(settings, "BILLING_TIME_ZONE", "Africa/Cairo"))


def billing_today() -> date:
    return timezone.now().astimezone(billing_tz()).date()


def billing_month_start() -> datetime:
    """Start of the current billing month as an aware datetime, for queries on created_at."""
    d = billing_today().replace(day=1)
    return datetime(d.year, d.month, 1, tzinfo=billing_tz())


def period_start(feature_period: str, today: date | None = None) -> date:
    today = today or billing_today()
    if feature_period == "month":
        return today.replace(day=1)
    if feature_period == "year":
        return today.replace(month=1, day=1)
    return date(1970, 1, 1)


def used(subject, key: str) -> int:
    subject = subject_of(subject)
    feature = Feature.objects.filter(key=key).first()
    if feature is None:
        return 0
    row = UsageCounter.objects.filter(subject_type=subject.type, subject_id=subject.id, feature=feature,
                                      period_start=period_start(feature.period)).first()
    return row.used if row else 0


def enforced() -> bool:
    return flags.is_enabled(ENFORCE_FLAG, default=False)


SHADOW_FLAG = "entitlements_shadow"
# Set while a request that already checked (and so already counted a would-be refusal) consumes, so one
# request is counted once.
_shadow_muted: contextvars.ContextVar[bool] = contextvars.ContextVar("entitlement_shadow_muted", default=False)


def mode() -> str:
    """Spec 14 T2: "enforce" (refuse), "shadow" (count would-be refusals, refuse nothing) or "off".

    `entitlements_enforced` wins over the shadow switch, so turning shadow on can never weaken enforcement.
    """
    if enforced():
        return "enforce"
    return "shadow" if flags.is_enabled(SHADOW_FLAG, default=False) else "off"


def _shadow(subject: Subject, r: "Resolved", reason) -> None:
    """Record one would-be refusal in shadow mode. Never raises and never refuses anything.

    `reason` may be a callable, so the reason itself (which reads counters and plan values) is computed inside the
    guard too: bad plan data can never turn shadow mode into an error for a request that off mode lets through.
    """
    try:
        if _shadow_muted.get() or mode() != "shadow":
            return
        if callable(reason):
            reason = reason()
        if not reason or reason == "switched_off":
            return
        from .models import EntitlementShadowCount

        plan = plan_for(subject)
        slug = (plan.slug if plan is not None else "")[:120]
        day = billing_today()
        key = dict(day=day, feature_key=r.key[:80], plan_slug=slug, reason=reason[:32], subject_type=subject.type)
        with transaction.atomic():
            try:
                with transaction.atomic():
                    EntitlementShadowCount.objects.get_or_create(**key)
            except IntegrityError:
                pass
            EntitlementShadowCount.objects.filter(**key).update(count=F("count") + 1)
    except Exception:  # noqa: BLE001 - shadow counting must never break the request it watches
        import logging

        logging.getLogger(__name__).warning("entitlement shadow count failed for %s", r.key, exc_info=True)


def upgrade_options(subject: Subject, key: str, current) -> list[dict]:
    """Public plans of the same audience that give more of this feature. No prices are invented."""
    feature = Feature.objects.filter(key=key).first()
    if feature is None:
        return []
    audience = "employer" if subject.type == "company" else "individual"
    out = []
    from .catalogue_suggested import SUGGESTED_SOURCE
    from .price_schedule import live_prices

    for pf in (PlanFeature.objects.filter(plan__audience=audience, plan__is_public=True, plan__is_active=True,
                                          feature=feature).exclude(source=SUGGESTED_SOURCE)
               .select_related("plan").order_by("plan__sort")):
        better = _is_better(feature, pf.value_json, current)
        if better:
            prices = [{"interval": p.interval, "amount": p.amount, "currency": p.currency}
                      for p in live_prices(pf.plan.prices.all())]
            out.append({"plan": pf.plan.slug, "audience": audience, "name_en": pf.plan.name_en, "name_ar": pf.plan.name_ar,
                        "value": pf.value_json, "prices": prices})
    return out


def _is_better(feature: Feature, candidate, current) -> bool:
    if feature.type == "bool":
        return bool(candidate) and not bool(current)
    if feature.type in ("limit", "number"):
        if candidate == -1:
            return current != -1
        return current != -1 and (candidate or 0) > (current or 0)
    if feature.type == "enum":
        vals = list(feature.enum_values or [])
        ci = vals.index(candidate) if candidate in vals else -1
        ui = vals.index(current) if current in vals else -1
        return ci > ui
    return False


def _deny(subject: Subject, r: Resolved, amount: int, used_now: int, reason: str):
    if r.switched_off:
        payload = {"code": "feature_disabled", "feature": r.key, "message": "This feature is switched off right now.",
                   "upgrade_options": []}
        raise EntitlementDenied(payload, 403)
    feat = Feature.objects.filter(key=r.key).first()
    payload = {
        "code": "upgrade_required", "reason": reason, "feature": r.key, "limit": r.value, "used": used_now,
        "feature_label_en": feat.label_en if feat else r.key, "feature_label_ar": feat.label_ar if feat else "",
        "period": r.period, "requested": amount,
        "message": {"not_included": "Your plan does not include this.",
                    "level_too_low": "Your plan does not include this level."}.get(
                        reason, "You have reached your plan limit."),
        "upgrade_options": upgrade_options(subject, r.key, r.value),
    }
    raise EntitlementDenied(payload, 402)


def _allowed(r: Resolved, amount: int, used_now: int):
    """None when allowed, else the reason string."""
    if r.switched_off:
        return "switched_off"
    if r.type == "bool":
        return None if r.value else "not_included"
    if r.type == "enum":
        return None if r.value not in (None, "", False) else "not_included"
    if r.value == -1:
        return None
    if not r.value:
        return "not_included"
    return None if used_now + amount <= int(r.value) else "limit_reached"


def check(subject, key: str, amount: int = 1, current: int | None = None) -> Resolved:
    """Raise EntitlementDenied unless the subject may use `amount` more of `key`.

    `current` is the live count for standing caps (job posts, seats); periodic features read the counter.
    """
    subject = subject_of(subject)
    r = resolve(subject, key)
    if r.switched_off:
        _deny(subject, r, amount, 0, "switched_off")  # an explicit OFF row blocks whatever enforcement says
    m = mode()
    if m == "off":
        return r
    if m == "shadow":
        _shadow(subject, r, lambda: _allowed(
            r, amount, current if current is not None else (used(subject, key) if r.period != "none" else 0)))
        return r
    used_now = current if current is not None else (used(subject, key) if r.period != "none" else 0)
    reason = _allowed(r, amount, used_now)
    if reason:
        _deny(subject, r, amount, used_now, reason)
    return r


def check_level(subject, key: str, wanted: str) -> Resolved:
    """For enum features: refuse unless the plan's level is at least `wanted` (order = Feature.enum_values)."""
    subject = subject_of(subject)
    r = resolve(subject, key)
    if r.switched_off:
        _deny(subject, r, 1, 0, "switched_off")  # whatever enforcement says
    m = mode()
    if m == "off":
        return r

    def _reason():
        values = list(Feature.objects.filter(key=key).values_list("enum_values", flat=True).first() or [])
        have = values.index(r.value) if r.value in values else -1
        need = values.index(wanted) if wanted in values else -1
        return ("not_included" if have < 0 else "level_too_low") if have < need else None

    if m == "shadow":
        _shadow(subject, r, _reason)
        return r
    reason = _reason()
    if reason:
        _deny(subject, r, 1, 0, reason)
    return r


def pick_subject(user, key: str) -> Subject:
    """A company user is gated by the company when the company's plan says anything about the key, else by the user."""
    subjects = subjects_for_user(user)
    audience = Feature.objects.filter(key=key).values_list("audience", flat=True).first()
    if audience == "employer":
        return subjects[0]  # company when the user has one, else the user (who then has no employer plan)
    if audience == "individual":
        return subjects[-1]
    for s in subjects[:-1]:
        if resolve(s, key).value not in (None, False, 0):
            return s
    return subjects[-1]


def check_user(user, key: str, amount: int = 1, current: int | None = None) -> Resolved:
    return check(pick_subject(user, key), key, amount, current)


# Units taken during the current web request, so a request that fails can give them back (see
# apps.payments.entitlement_refund). None outside a request (websocket, task, shell): nothing is tracked there.
_taken: contextvars.ContextVar[list | None] = contextvars.ContextVar("entitlement_units_taken", default=None)


def refund(subject, key: str, amount: int, period: date) -> None:
    """Give back units taken by `consume`. Never goes below zero."""
    subject = subject_of(subject)
    UsageCounter.objects.filter(subject_type=subject.type, subject_id=subject.id, feature__key=key,
                                period_start=period, used__gte=amount).update(used=F("used") - amount)


def consume(subject, key: str, amount: int = 1) -> Resolved:
    """Check and count in one atomic step. Two requests at the limit cannot both pass.

    Enforcement ON: a single conditional UPDATE (`used <= limit - amount`) takes the unit, so the check holds on any
    database, with or without row locks; whoever loses the race updates zero rows and is refused.
    Enforcement OFF: nothing is refused, but a metered limit feature is still counted, so the admin can see usage
    before the switch is turned on. (`ai_credits` is counted by the AI gateway only, which skips it while OFF.)
    A request that later fails gives its units back (middleware), so a failed operation does not use up the allowance.
    """
    subject = subject_of(subject)
    r = resolve(subject, key)
    if r.switched_off:
        _deny(subject, r, amount, 0, "switched_off")  # refused before anything is counted
    m = mode()
    on = m == "enforce"
    if not on and (r.type != "limit" or r.period == "none"):
        if m == "shadow" and r.type != "limit":
            _shadow(subject, r, lambda: _allowed(r, amount, 0))
        return r  # a standing cap is counted from live rows (check with current=), not from a counter
    feature = Feature.objects.filter(key=key).first()
    if feature is None:
        return r
    start = period_start(feature.period)
    with transaction.atomic():
        try:
            with transaction.atomic():
                UsageCounter.objects.get_or_create(subject_type=subject.type, subject_id=subject.id,
                                                   feature=feature, period_start=start)
        except IntegrityError:
            pass
        rows = UsageCounter.objects.filter(subject_type=subject.type, subject_id=subject.id, feature=feature,
                                           period_start=start)
        row = rows.get()
        if on:
            reason = _allowed(r, amount, row.used)  # the readable refusals: switched off, not included, level
            if reason:
                _deny(subject, r, amount, row.used, reason)
        if r.type == "limit":
            if m == "shadow":
                before = row.used
                _shadow(subject, r, lambda: _allowed(r, amount, before))  # would this unit have been refused?
            if not on or r.value == -1:
                rows.update(used=F("used") + amount)  # counting only: nothing is refused
            elif not rows.filter(used__lte=int(r.value) - amount).update(used=F("used") + amount):
                _deny(subject, r, amount, rows.get().used, "limit_reached")  # lost the race for the last unit
            taken = _taken.get()
            if taken is not None and key not in GATEWAY_CHARGED:  # charged after the provider call: never refunded
                taken.append((subject, key, amount, start))
    return r


@contextmanager
def shadow_muted():
    """Inside this block shadow mode counts nothing: for the count step of a request that already checked."""
    token = _shadow_muted.set(True)
    try:
        yield
    finally:
        _shadow_muted.reset(token)


@contextmanager
def hold(subject):
    """Serialise create-and-count for a standing cap (job posts, seats, talent pools).

    Use around "count live rows, check(current=count), create the row": two requests at the last unit cannot both
    pass. On PostgreSQL it locks the company or user row until the transaction ends. On SQLite writers are already
    serialised by the database, so a second writer waits or fails instead of overshooting.
    """
    subject = subject_of(subject)
    with transaction.atomic():
        if subject.type == "company":
            from apps.jobs.models import Company
            Company.objects.select_for_update().filter(pk=subject.id).first()
        else:
            from django.contrib.auth import get_user_model
            get_user_model().objects.select_for_update().filter(pk=subject.id).first()
        yield


def snapshot(subject, hide_unapproved: bool = False) -> dict:
    """Every active feature as the subject sees it: value, usage, and where the value came from.

    `hide_unapproved` (for a customer's own view) leaves out features whose plan value is still a suggestion
    nobody has approved. Staff see everything.
    """
    subject = subject_of(subject)
    plan = plan_for(subject)
    rows = []
    unapproved = set()
    if isinstance(plan, Plan):
        unapproved = set(PlanFeature.objects.filter(plan=plan, source=SUGGESTED_SOURCE).values_list("feature__key", flat=True))
    for f in Feature.objects.filter(is_active=True).order_by("key"):
        r = resolve(subject, f.key)
        waiting = f.key in unapproved and r.source == plan.slug
        if waiting and hide_unapproved:
            continue
        row = {"key": f.key, "type": f.type, "period": f.period, "label_en": f.label_en,
               "label_ar": f.label_ar, "value": r.value, "source": r.source,
               "used": used(subject, f.key) if f.period != "none" else None,
               "switched_off": r.switched_off}
        if waiting:
            row["unapproved"] = True  # staff only: customers never get this row
        rows.append(row)
    return {"subject": {"type": subject.type, "id": subject.id},
            "plan": plan.slug if plan is not None else None, "enforced": enforced(), "mode": mode(),
            "features": rows}


def ai_credit_cost(action: str, default: int = 1) -> int:
    """Admin-editable weight (PricingSetting `ai_credit_weights`) for one AI action."""
    from .models import PricingSetting

    row = PricingSetting.objects.filter(key="ai_credit_weights").first()
    weights = row.value_json if row else {}
    try:
        return max(0, int(weights.get(action, default)))
    except (TypeError, ValueError):
        return default


# Features charged in exactly one place elsewhere. `ai_credits` is charged by the AI gateway
# after a successful provider call (apps/payments/ai_credits.py, spec 01b task 7), so request-level
# gates only check that the balance covers the weight. Counting here as well would charge twice.
GATEWAY_CHARGED = frozenset({"ai_credits"})


def consume_user(user, key: str, cost: int = 1, action: str | None = None) -> Resolved:
    """Check and count for a signed-in user outside DRF (for example a websocket consumer).

    `action` names an AI weight (PricingSetting `ai_credit_weights`); it replaces `cost`.
    Features in GATEWAY_CHARGED are only checked here, never counted.
    """
    amount = ai_credit_cost(action, cost) if action else cost
    target = pick_subject(user, key)
    if key in GATEWAY_CHARGED:
        return check(target, key, max(amount, 1))
    return consume(target, key, amount) if amount > 0 else check(target, key, 1)


def _spec(spec):
    """(key, cost, action) from "key", ("key", cost) or ("key", cost, "action")."""
    if isinstance(spec, str):
        return spec, 1, None
    key, cost, *rest = spec
    return key, cost, (rest[0] if rest else None)


def RequiresFeatures(*specs):
    """Several features for one request, all checked before any is counted, so a refusal never costs usage.

    Example: RequiresFeatures(("cv_tailor", 1), ("ai_credits", 0, "cv_tailor")).
    """
    parsed = [_spec(s) for s in specs]

    class _RequiresFeatures(BasePermission):
        def has_permission(self, request, view):
            user = getattr(request, "user", None)
            if user is None or not getattr(user, "is_authenticated", False):
                return True
            plan = []
            for key, cost, action in parsed:
                amount = ai_credit_cost(action, cost) if action else cost
                target = pick_subject(user, key)
                check(target, key, max(amount, 1))
                plan.append((target, key, amount))
            token = _shadow_muted.set(True)  # the check above already counted any would-be refusal
            try:
                for target, key, amount in plan:
                    if amount > 0 and key not in GATEWAY_CHARGED:
                        consume(target, key, amount)
            finally:
                _shadow_muted.reset(token)
            return True

    _RequiresFeatures.__name__ = "RequiresFeatures[" + ",".join(k for k, _, _ in parsed) + "]"
    return _RequiresFeatures


def RequiresFeatureFor(chooser):
    """Like RequiresFeatures, but the specs depend on the request (for example text or voice mode).

    `chooser(request)` returns a list of specs (see RequiresFeatures) or an empty list to gate nothing.
    """

    class _RequiresFeatureFor(BasePermission):
        def has_permission(self, request, view):
            specs = chooser(request) or []
            if not specs:
                return True
            return RequiresFeatures(*specs)().has_permission(request, view)

    return _RequiresFeatureFor


def RequiresFeature(key: str, cost: int = 1, action: str | None = None):
    """DRF permission class. cost=0 only checks; cost>0 checks and counts. Refuses with 402 or 403 and a body.

    `action` takes the cost from the admin-editable AI credit weights instead of `cost`.
    Permissions run before validation, so a request that later fails validation has still counted.
    """

    class _RequiresFeature(BasePermission):
        def has_permission(self, request, view):
            user = getattr(request, "user", None)
            if user is None or not getattr(user, "is_authenticated", False):
                return True  # authentication is another permission class's job
            consume_user(user, key, cost, action)
            return True

    _RequiresFeature.__name__ = f"RequiresFeature[{key}]"
    return _RequiresFeature


def RequiresLevel(key: str, field: str, default_on_create: str | None = None):
    """DRF permission class for enum features. Reads the wanted level from request.data[field] on writes.

    On POST with no value, `default_on_create` is the level the new row would get. Reads are never gated.
    """

    class _RequiresLevel(BasePermission):
        def has_permission(self, request, view):
            user = getattr(request, "user", None)
            if user is None or not getattr(user, "is_authenticated", False):
                return True
            if request.method in ("GET", "HEAD", "OPTIONS", "DELETE"):
                return True
            data = request.data if hasattr(request.data, "get") else {}
            wanted = data.get(field) or (default_on_create if request.method == "POST" else None)
            if wanted:
                check_level(pick_subject(user, key), key, str(wanted))
            return True

    _RequiresLevel.__name__ = f"RequiresLevel[{key}]"
    return _RequiresLevel


def RequiresMinLevel(key: str, level: str):
    """DRF permission class: the whole route needs at least `level` of an enum feature."""

    class _RequiresMinLevel(BasePermission):
        def has_permission(self, request, view):
            user = getattr(request, "user", None)
            if user is None or not getattr(user, "is_authenticated", False):
                return True
            check_level(pick_subject(user, key), key, level)
            return True

    _RequiresMinLevel.__name__ = f"RequiresMinLevel[{key}>={level}]"
    return _RequiresMinLevel


@contextmanager
def standing_cap(user, key: str, count):
    """Hold the subject, check a standing cap against `count()` (live rows) and let the caller create the row.

    For caps that are counted from what exists (stored CVs, career goals): the check and the create share one
    lock, so two parallel requests cannot both take the last slot. Refuses with 402 only when enforcement is ON.
    """
    subject = pick_subject(user, key)
    with hold(subject):
        check(subject, key, current=count())
        yield
