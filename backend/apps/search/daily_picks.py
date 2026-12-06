"""Daily picks (product rule 4): a short curated list of jobs the user can apply to directly.

Paid feature: the `daily_picks` switch (default OFF when no row exists) hides it, and the `daily_picks`
entitlement (apps.payments.entitlements) gates it. Scores come from the one matching engine. Only visible jobs
with a verified employer apply link (Job.can_apply_direct) can be picked, and every pick says which skills matched.
"""
from __future__ import annotations

from django.utils import timezone

from apps.jobs.models import Job
from apps.matching.engine import unified_matching_engine

PICK_COUNT = 5
CANDIDATE_CAP = 150
MIN_SCORE = 40.0


def build_picks(profile, user, *, count: int = PICK_COUNT) -> list[dict]:
    """Best `count` direct-apply jobs for `profile`, newest first on equal scores. Jobs already applied to are skipped."""
    from apps.employers.models import JobApplication

    applied = set(JobApplication.objects.filter(user=user).values_list("job_id", flat=True))
    jobs = (
        Job.objects.visible().filter(is_expired=False, apply_url_verified=True)
        .exclude(direct_apply_url__isnull=True).exclude(direct_apply_url="")
        .exclude(pk__in=applied)
        .select_related("company", "source").prefetch_related("tags")
        .order_by("-posted_at", "-created_at")[:CANDIDATE_CAP]
    )
    rows = []
    for job in jobs:
        if not job.can_apply_direct:  # expiry, deadline and blocked-host checks live in one place
            continue
        match = unified_matching_engine.match(profile, job)
        if not match.eligible or not match.matched_requirements or match.overall_score < MIN_SCORE:
            continue
        rows.append({
            "job": job,
            "score": round(match.overall_score, 1),
            "matched": list(match.matched_requirements),
            "missing": list(match.missing_requirements),
            "reason": match.strengths[0] if match.strengths else match.recommendation,
        })
    rows.sort(key=lambda r: (r["score"], r["job"].posted_at), reverse=True)
    return rows[:count]


def today():
    return timezone.localdate()
