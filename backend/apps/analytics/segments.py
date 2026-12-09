"""
Segment builder (spec 08 task 4). A segment definition is JSON:

    {"match": "all" | "any",
     "rules":   [{"field": "...", "op": "...", "value": ...}, ...],
     "exclude": [{"field": "...", "op": "...", "value": ...}, ...]}

`rules` are joined with AND (match=all) or OR (match=any). Every `exclude`
rule is then removed from the result. Fields come from a fixed whitelist, so
a definition can never reach arbitrary columns. Compiles to one Django Q over
the User table; counts are cached and carry a freshness time.
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone

MAX_RULES = 20
COUNT_TTL = 300
ROLES = {"jobseeker", "user", "employer", "admin"}
STATUSES = {"active", "inactive", "banned"}
SUB_STATUSES = {"trial", "active", "suspended", "cancelled"}


class SegmentError(ValueError):
    def __init__(self, code: str, field: str = ""):
        super().__init__(code)
        self.code = code
        self.field = field


def _days(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 3650:
        raise SegmentError("bad_value", "value")
    return value


def _in(allowed):
    def check(value):
        if not isinstance(value, str) or value not in allowed:
            raise SegmentError("bad_value", "value")
        return value
    return check


def _bool(value):
    if not isinstance(value, bool):
        raise SegmentError("bad_value", "value")
    return value


def _event(value):
    from apps.analytics.taxonomy import EVENTS

    if not isinstance(value, dict) or value.get("name") not in EVENTS:
        raise SegmentError("bad_value", "value")
    days, minimum = value.get("days", 30), value.get("min", 1)
    _days(days)
    if isinstance(minimum, bool) or not isinstance(minimum, int) or not 1 <= minimum <= 10000:
        raise SegmentError("bad_value", "value")
    return {"name": value["name"], "days": days, "min": minimum}


def _within(field):
    """op `within` = in the last N days; `older` = more than N days ago."""
    def build(op, value, now):
        cutoff = now - timedelta(days=value)
        return Q(**{f"{field}__gte": cutoff}) if op == "within" else Q(**{f"{field}__lt": cutoff})
    return build


def _never_login(op, value, now):
    return Q(last_login__isnull=True)


def _has_plan(op, value, now):
    q = Q(pk__in=_sub_users({"active", "trial"}))
    return q if value else ~q


def _sub_users(statuses):
    from apps.core.models import UserSubscription

    return UserSubscription.objects.filter(status__in=statuses).values("user_id")


def _plan_name(op, value, now):
    from apps.core.models import UserSubscription

    return Q(pk__in=UserSubscription.objects.filter(
        status__in={"active", "trial"}, plan__name=value).values("user_id"))


def _lapsed(op, value, now):
    """Had a subscription that is now cancelled/suspended and holds no active or trial one."""
    q = Q(pk__in=_sub_users({"cancelled", "suspended"})) & ~Q(pk__in=_sub_users({"active", "trial"}))
    return q if value else ~q


def _abandoned_cv(op, value, now):
    """Has a CV that was last touched more than N days ago, never exported, and no CV touched since."""
    from apps.resume.models import Resume

    cutoff = now - timedelta(days=value)
    stale = Resume.objects.filter(updated_at__lt=cutoff, exports__isnull=True).values("user_id")
    exported = Resume.objects.filter(exports__isnull=False).values("user_id")
    recent = Resume.objects.filter(updated_at__gte=cutoff).values("user_id")
    return Q(pk__in=stale) & ~Q(pk__in=exported) & ~Q(pk__in=recent)


def _failed_renewal(op, value, now):
    """Held a plan, had a payment fail in the last N days, and has no successful payment since then."""
    from apps.core.models import UserSubscription
    from apps.payments.models import Payment

    since = now - timedelta(days=value)
    failed = Payment.objects.filter(status="failed", created_at__gte=since).values("order__user_id")
    paid = Payment.objects.filter(status="succeeded", created_at__gte=since).values("order__user_id")
    ever_subscribed = UserSubscription.objects.values("user_id")
    return Q(pk__in=failed) & Q(pk__in=ever_subscribed) & ~Q(pk__in=paid)


def _event_count(op, value, now):
    from apps.events.models import EventLog

    since = now - timedelta(days=value["days"])
    ids = (EventLog.objects.filter(event_type=value["name"], created_at__gte=since, user__isnull=False)
           .values("user_id").annotate(n=Count("id")).filter(n__gte=value["min"]).values("user_id"))
    return Q(pk__in=ids)


def _email_verified(op, value, now):
    from allauth.account.models import EmailAddress

    q = Q(pk__in=EmailAddress.objects.filter(verified=True).values("user_id"))
    return q if value else ~q


def _has_cv(op, value, now):
    from apps.resume.models import Resume

    q = Q(pk__in=Resume.objects.values("user_id"))
    return q if value else ~q


def _eq(field):
    return lambda op, value, now: Q(**{field: value})


def _plan_name_check(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 100:
        raise SegmentError("bad_value", "value")
    return value


# field -> (allowed ops, value validator, builder, label)
FIELDS = {
    "role": ({"is"}, _in(ROLES), _eq("role"), "Role"),
    "status": ({"is"}, _in(STATUSES), _eq("status"), "Account status"),
    "signed_up": ({"within", "older"}, _days, _within("created_at"), "Signed up"),
    "last_login": ({"within", "older"}, _days, _within("last_login"), "Last sign-in"),
    "never_signed_in": ({"is"}, _bool, lambda op, v, n: Q(last_login__isnull=v), "Never signed in"),
    "has_plan": ({"is"}, _bool, _has_plan, "Holds an active or trial plan"),
    "plan": ({"is"}, _plan_name_check, _plan_name, "On plan"),
    "lapsed_payer": ({"is"}, _bool, _lapsed, "Lapsed payer"),
    "abandoned_cv": ({"older"}, _days, _abandoned_cv, "Abandoned CV (days since last edit)"),
    "failed_renewal": ({"within"}, _days, _failed_renewal, "Failed payment (days)"),
    "event": ({"at_least"}, _event, _event_count, "Did event"),
    "email_verified": ({"is"}, _bool, _email_verified, "Email address verified"),
    "has_cv": ({"is"}, _bool, _has_cv, "Has a CV"),
}


def _compile_rule(rule, now):
    if not isinstance(rule, dict):
        raise SegmentError("bad_rule")
    field = rule.get("field")
    if field not in FIELDS:
        raise SegmentError("bad_field", "field")
    ops, check, builder, _label = FIELDS[field]
    op = rule.get("op")
    if op not in ops:
        raise SegmentError("bad_op", "op")
    value = check(rule.get("value"))
    return builder(op, value, now)


def compile_definition(definition, now=None) -> Q:
    now = now or timezone.now()
    if not isinstance(definition, dict):
        raise SegmentError("bad_definition")
    rules, exclude = definition.get("rules") or [], definition.get("exclude") or []
    match = definition.get("match", "all")
    if match not in ("all", "any") or not isinstance(rules, list) or not isinstance(exclude, list):
        raise SegmentError("bad_definition")
    if not rules or len(rules) + len(exclude) > MAX_RULES:
        raise SegmentError("bad_rule_count")
    q = None
    for rule in rules:
        part = _compile_rule(rule, now)
        q = part if q is None else (q & part if match == "all" else q | part)
    for rule in exclude:
        q = q & ~_compile_rule(rule, now)
    return q


def queryset(definition, now=None):
    User = get_user_model()
    return User.objects.filter(is_deleted=False).filter(compile_definition(definition, now))


def preview(definition, *, cache_key: str = "") -> dict:
    """Count and freshness. `cache_key` (e.g. the segment id) lets saved segments reuse a recent count."""
    key = f"analytics:segcount:v1:{cache_key}" if cache_key else ""
    if key:
        hit = cache.get(key)
        if hit:
            return {**hit, "mode": "cached"}
    count = queryset(definition).distinct().count()
    out = {"count": count, "counted_at": timezone.now().isoformat(), "mode": "exact"}
    if key:
        cache.set(key, out, COUNT_TTL)
    return out


SAMPLE_SIZE = 10
REFRESH_GAP = {"daily": timedelta(hours=23), "weekly": timedelta(days=7) - timedelta(hours=1)}


def sample(definition, n: int = SAMPLE_SIZE) -> list[dict]:
    """Up to `n` members, newest first. Contact data is masked (spec 10.4: samples subject to permissions)."""
    from apps.core.exports import mask_email

    rows = queryset(definition).distinct().order_by("-pk")[:max(1, min(n, SAMPLE_SIZE))]
    return [{"id": u.pk, "email": mask_email(u.email) or "***", "role": u.role, "status": u.status,
             "signed_up": u.created_at.date().isoformat() if getattr(u, "created_at", None) else ""} for u in rows]


def refresh(segment, *, trigger: str = "manual", user=None):
    """Count the segment exactly now and record it in the membership history. Returns the snapshot."""
    from apps.analytics.models import SegmentSnapshot

    count = queryset(segment.definition).distinct().count()
    snap = SegmentSnapshot.objects.create(segment=segment, count=count, trigger=trigger,
                                          taken_by=user if getattr(user, "pk", None) else None)
    segment.last_refreshed_at = snap.taken_at
    segment.save(update_fields=["last_refreshed_at"])
    cache.delete_many([k for k in (f"analytics:segcount:v1:{segment.pk}",)])
    return snap


def is_refresh_due(segment, now=None) -> bool:
    gap = REFRESH_GAP.get(segment.refresh_schedule)
    now = now or timezone.now()
    return gap is not None and (segment.last_refreshed_at is None or now - segment.last_refreshed_at >= gap)


def refresh_due() -> int:
    """Refresh every scheduled segment that is due. A bad definition is skipped, not fatal."""
    from apps.analytics.models import Segment

    n = 0
    for seg in Segment.objects.exclude(refresh_schedule="none"):
        if not is_refresh_due(seg):
            continue
        try:
            refresh(seg, trigger="scheduled")
            n += 1
        except SegmentError:
            continue
    return n


def catalogue() -> list[dict]:
    return [{"field": f, "ops": sorted(ops), "label": label} for f, (ops, _c, _b, label) in FIELDS.items()]
