"""The one matching interface (decision 0011, spec 14 T10).

Every caller that needs "how well does this job fit this person" goes through here. Scores come from the
deterministic UnifiedMatchingEngine, so an email, the job page and Rashid show the same number.
"""
from __future__ import annotations

import math
from datetime import timedelta
from typing import Iterable

from django.db.models import F
from django.utils import timezone

from .engine import MatchResult, unified_matching_engine

CANDIDATE_CAP = 500  # newest visible jobs looked at per call, so a wide window stays bounded


def score(profile, job) -> MatchResult:
    return unified_matching_engine.match(profile, job)


def rank(profile, jobs: Iterable, limit: int | None = None, min_score: float = 0) -> list[tuple[object, MatchResult]]:
    """Jobs with their result, eligible first, then by score (high to low). Ties keep the input order."""
    scored = []
    for job in jobs:
        result = score(profile, job)
        if result.overall_score >= min_score:
            scored.append((job, result))
    scored.sort(key=lambda jr: (not jr[1].eligible, -jr[1].overall_score))
    return scored[:limit] if limit else scored


def profile_for(user):
    """The canonical career profile (apps.career.CareerProfile), the same one the job page and daily picks read.

    apps.users.UserProfile is deprecated and most real users have no row there.
    """
    from apps.career.models import CareerProfile

    if user is None or not getattr(user, "pk", None):
        return None
    return CareerProfile.objects.filter(user=user).first()


def window_start(since_hours: int):
    """First posted_at date inside a window of `since_hours`.

    posted_at is a date (no time), stored in the project timezone. So the window is counted in whole local days
    and includes the day the window starts on: 24 hours means yesterday and today, 168 hours means the last
    eight calendar days. A job is never missed between two daily runs; it can show in two runs in a row.
    """
    days = max(1, math.ceil(since_hours / 24))
    return timezone.localdate() - timedelta(days=days)


def _email_row(job, result: MatchResult) -> dict:
    company = job.company
    logo = getattr(company, "logo", None) if company else None
    return {
        "id": job.id,
        "uuid": str(job.uuid),
        "slug": job.slug,
        "title": job.title,
        "company": company.name if company else "Unknown",
        "company_logo": logo.url if logo else None,
        "location": job.location,
        # Job has no country column; the old alert code read job.country and crashed on every match.
        "country": getattr(job, "country", "") or "",
        "employment_type": job.employment_type,
        "work_arrangement": job.work_arrangement,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
        "posted_at": job.posted_at,
        "match_score": round(result.overall_score),
        "url": f"/jobs/{job.id}/",
    }


def jobs_for_user(user, since_hours: int | None = None, limit: int = 5, min_score: float = 1) -> list[dict]:
    """Recent visible jobs ranked for one person, in the dict shape the alert and digest emails use.

    Returns [] when the person has no career profile. Kept: jobs the person is eligible for (the engine's hard
    gates, such as their salary floor) with a score of at least `min_score`. The window is described in
    `window_start`.
    """
    from apps.jobs.visibility import public_visible_jobs

    profile = profile_for(user)
    if profile is None:
        return []
    jobs = public_visible_jobs().select_related("company").prefetch_related("tags", "skills__skill")
    if since_hours:
        jobs = jobs.filter(posted_at__gte=window_start(since_hours))
    jobs = jobs.order_by(F("posted_at").desc(nulls_last=True), "-id")[:CANDIDATE_CAP]
    kept = [(job, result) for job, result in rank(profile, jobs, min_score=min_score) if result.eligible]
    return [_email_row(job, result) for job, result in kept[:limit]]
