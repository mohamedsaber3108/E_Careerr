"""The one matching interface (decision 0011, spec 14 T10).

Every caller that needs "how well does this job fit this person" goes through here. Scores come from the
deterministic UnifiedMatchingEngine, so an email, the job page and Rashid show the same number.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Iterable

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
    from apps.users.models import UserProfile

    if user is None or not getattr(user, "pk", None):
        return None
    return UserProfile.objects.filter(user=user).first()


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

    Returns [] when the person has no profile. Only jobs with a score of at least `min_score` are kept, so a
    job with nothing in common is never mailed.
    """
    from apps.jobs.visibility import public_visible_jobs

    profile = profile_for(user)
    if profile is None:
        return []
    jobs = public_visible_jobs().select_related("company").prefetch_related("tags")
    if since_hours:
        # posted_at is a date, so the window is counted in whole days (at least today).
        jobs = jobs.filter(posted_at__gte=(timezone.now() - timedelta(hours=since_hours)).date())
    jobs = jobs.order_by("-posted_at", "-id")[:CANDIDATE_CAP]
    return [_email_row(job, result) for job, result in rank(profile, jobs, limit=limit, min_score=min_score)]
