"""Daily picks (spec 08 task 3): a few explained job recommendations per day for entitled users.

Behind the `daily_picks` switch (OFF by default). A user is entitled when the plan feature `daily_picks`
resolves true and is not switched off for them. Scores come from the one matching engine; each pick
carries its reasons (matched skills, strengths). Jobs the user already saved, applied to, or was
shown in the last 14 days are left out. Builds are idempotent per user and day.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.analytics.models import DailyPick

logger = logging.getLogger(__name__)
FLAG = "daily_picks"
FEATURE = "daily_picks"
PICKS = 5
CANDIDATES = 150
MIN_SCORE = 40.0
NO_REPEAT_DAYS = 14


def enabled() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, default=False)


def entitled(user) -> bool:
    from apps.payments import entitlements

    try:
        r = entitlements.resolve(user, FEATURE)
    except Exception:
        logger.exception("daily_picks entitlement lookup failed")
        return False
    return bool(r.value) and not r.switched_off


def _profile(user):
    return getattr(user, "career_profile", None)


def build_for_user(user, day=None) -> list:
    """Create (or return) today's picks. Empty list when not entitled or no profile."""
    from apps.employers.models import JobApplication
    from apps.jobs.models import Job
    from apps.matching.engine import unified_matching_engine
    from apps.users.models import SavedJob

    day = day or timezone.localdate()
    existing = list(DailyPick.objects.filter(user=user, day=day).select_related("job", "job__company")
                    .order_by("-score", "job_id"))
    if existing:
        return existing
    profile = _profile(user)
    if profile is None or not entitled(user):
        return []
    skip = set(SavedJob.objects.filter(user=user).values_list("job_id", flat=True))
    skip |= set(JobApplication.objects.filter(user=user).values_list("job_id", flat=True))
    skip |= set(DailyPick.objects.filter(user=user, day__gte=day - timedelta(days=NO_REPEAT_DAYS))
                .values_list("job_id", flat=True))
    jobs = (Job.objects.visible().exclude(pk__in=skip).select_related("company").prefetch_related("tags")
            .order_by("-posted_at", "-created_at")[:CANDIDATES])
    scored = []
    for job in jobs:
        m = unified_matching_engine.match(profile, job)
        if m.eligible and m.overall_score >= MIN_SCORE:
            scored.append((m.overall_score, job, m))
    scored.sort(key=lambda t: (-t[0], str(t[1].pk)))
    out = []
    for score, job, m in scored[:PICKS]:
        reasons = (list(m.strengths) or [m.recommendation])[:4]
        out.append(DailyPick.objects.get_or_create(
            user=user, day=day, job=job, defaults={"score": round(score, 1), "reasons": reasons})[0])
    return out


def run_daily(day=None) -> int:
    """Build picks for every active user with a career profile. Returns users who got picks."""
    if not enabled():
        return 0
    User = get_user_model()
    n = 0
    for user in User.objects.filter(is_active=True, is_deleted=False, career_profile__isnull=False).iterator():
        try:
            if build_for_user(user, day):
                n += 1
        except Exception:
            logger.exception("daily picks failed for user %s", user.pk)
    return n
