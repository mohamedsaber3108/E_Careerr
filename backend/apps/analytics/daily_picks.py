"""Daily picks (spec 08 task 3): a few explained job recommendations per day for entitled users.

Behind the `daily_picks` switch (OFF by default; per-user and per-company overrides apply because every check
passes the user). Rules a pick must meet, at build time and again every time picks are read:
  * the job is publicly visible and `job.can_apply_direct` is true (verified employer URL, still open, not
    expired, not an aggregator host);
  * the user's skills match at least one requirement of the job (`matched_requirements` not empty), so a pick
    always has something to explain;
  * the job was not saved, applied to, or picked in the last 14 days.
Entitlement uses the same helper as other gated features (`entitlements.check_user`): with
`entitlements_enforced` OFF everyone is entitled; ON, a plan without `daily_picks` gets the upgrade options.
Builds are idempotent per user and day.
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


def enabled(user=None) -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, user=user, default=False)


def entitlement(user) -> tuple[bool, dict | None]:
    """(entitled, upgrade payload). The payload is the 402 body other gated features return, or None."""
    from apps.payments import entitlements

    try:
        entitlements.check_user(user, FEATURE)
        return True, None
    except entitlements.EntitlementDenied as denied:
        return False, denied.errors_payload
    except Exception:
        logger.exception("daily_picks entitlement lookup failed")
        return False, None


def entitled(user) -> bool:
    return entitlement(user)[0]


def _profile(user):
    return getattr(user, "career_profile", None)


def profile_ready(user) -> bool:
    """A career profile with skills exists. Without it nothing can be matched."""
    profile = _profile(user)
    return bool(profile is not None and getattr(profile, "skills", None))


def _evaluate(profile, job):
    """(match, matched_skills, missing_skills) when the job may be picked, else None."""
    from apps.matching.engine import unified_matching_engine

    if not job.can_apply_direct:
        return None
    m = unified_matching_engine.match(profile, job)
    if not m.eligible or not m.matched_requirements:
        return None
    return m, list(m.matched_requirements), list(m.missing_requirements)


def build_for_user(user, day=None) -> list:
    """Create (or return) today's picks. Empty list when not switched on, not entitled, or no profile."""
    day = day or timezone.localdate()
    existing = list(DailyPick.objects.filter(user=user, day=day).select_related("job", "job__company")
                    .order_by("-score", "job_id"))
    if existing:
        return existing
    if not enabled(user) or not profile_ready(user) or not entitled(user):
        return []
    skip = seen_job_ids(user)
    skip |= set(DailyPick.objects.filter(user=user, day__gte=day - timedelta(days=NO_REPEAT_DAYS))
                .values_list("job_id", flat=True))
    out = []
    for score, job, m in select_jobs(user, skip, PICKS):
        reasons = (list(m.strengths) or [m.recommendation])[:4]
        out.append(DailyPick.objects.get_or_create(
            user=user, day=day, job=job, defaults={"score": round(score, 1), "reasons": reasons})[0])
    return out


def seen_job_ids(user) -> set:
    """Jobs the user saved or applied to: never picked, never planned."""
    from apps.employers.models import JobApplication
    from apps.users.models import SavedJob

    ids = set(SavedJob.objects.filter(user=user).values_list("job_id", flat=True))
    ids |= set(JobApplication.objects.filter(user=user).values_list("job_id", flat=True))
    return ids


def select_jobs(user, skip_ids, limit) -> list:
    """The best matches among recent jobs the user can apply to directly: [(score, job, match)], best first.

    One selection for the daily picks and the daily plan (spec 14 E2): same rules, same engine, so the two never
    disagree about what a good job is. `skip_ids` are jobs to leave out."""
    from apps.jobs.visibility import public_visible_jobs

    profile = _profile(user)
    jobs = (public_visible_jobs().filter(apply_url_verified=True).exclude(direct_apply_url="")
            .exclude(pk__in=skip_ids).select_related("company").prefetch_related("tags", "skills__skill")
            .order_by("-posted_at", "-created_at")[:CANDIDATES])
    scored = []
    for job in jobs:
        found = _evaluate(profile, job)
        if found and found[0].overall_score >= MIN_SCORE:
            scored.append((found[0].overall_score, job, found[0]))
    scored.sort(key=lambda t: (-t[0], str(t[1].pk)))
    return scored[:limit]


def present(user, picks) -> list:
    """Picks as the API shows them. Each is checked again now, so a job that stopped being applyable since the
    morning (expired, link broken, host blocked) or no longer matches is left out."""
    from apps.jobs.visibility import visible_ids

    profile = _profile(user)
    shown = visible_ids(p.job_id for p in picks)
    out = []
    for p in picks:
        if str(p.job_id) not in shown:
            continue
        found = _evaluate(profile, p.job)
        if not found:
            continue
        _m, matched, missing = found
        out.append({
            "job_id": str(p.job_id), "slug": p.job.slug, "title": p.job.title,
            "company": p.job.company.name if p.job.company else "", "location": p.job.location or "",
            "score": p.score, "reasons": p.reasons, "matched_skills": matched, "missing_skills": missing,
            "can_apply_direct": True, "day": p.day.isoformat(),
        })
    return out


def run_daily(day=None) -> int:
    """Build picks for every active job seeker with a career profile (never employers or staff). Returns users who got picks."""
    if not enabled():
        return 0
    User = get_user_model()
    n = 0
    for user in User.objects.filter(is_active=True, is_deleted=False, role__in=("jobseeker", "user"),
                            career_profile__isnull=False).iterator():
        try:
            if enabled(user) and build_for_user(user, day):  # per-user and per-company overrides apply
                n += 1
        except Exception:
            logger.exception("daily picks failed for user %s", user.pk)
    return n
