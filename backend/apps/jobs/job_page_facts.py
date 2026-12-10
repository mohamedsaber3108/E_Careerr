"""Facts for the job page v2 (spec 06 R1.1, R1.3, R1.4). Read-only, additive, nothing is invented.

Every function returns None (or leaves a key out) when the data does not exist, so the page hides the field.
"""
from __future__ import annotations

from django.db.models import Q

MIN_ESTIMATE_SAMPLE = 3  # default; the live value is apps.salary.sampling.min_sample_size() [FT-14]
MIN_RESPONSES = 3  # fewer employer responses than this is not a hiring speed


def _min_estimate_sample() -> int:
    from apps.salary.sampling import min_sample_size

    return min_sample_size()


def salary_estimate(job) -> dict | None:
    """A labelled market estimate from apps/salary, only when the job publishes no salary and a matching row exists."""
    if job.salary_min or job.salary_max:
        return None
    from apps.salary.models import MarketRate

    if not (job.title and job.location):
        return None
    row = (
        MarketRate.objects.filter(
            role__iexact=job.title.strip(), location__iexact=job.location.strip(),
            experience_level=job.experience_level, sample_size__gte=_min_estimate_sample(),
        )
        .order_by("-sample_size")
        .first()
    )
    if row is None:
        return None
    return {
        "min": int(row.percentile_25), "max": int(row.percentile_75), "currency": row.currency,
        "sample_size": row.sample_size, "is_estimate": True,
    }


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def company_snapshot(company, open_roles: int | None) -> dict | None:
    """Size, open roles and median hours to a first employer response. Keys without data are omitted."""
    if company is None:
        return None
    from apps.employers.models import JobApplication

    out: dict = {}
    if company.size:
        out["size"] = company.size
    if open_roles:
        out["open_roles"] = open_roles
    pairs = JobApplication.objects.filter(
        job__company_id=company.pk, first_response_at__isnull=False,
    ).values_list("first_response_at", "applied_at")[:2000]
    hours = [(a - b).total_seconds() / 3600 for a, b in pairs]
    if len(hours) >= MIN_RESPONSES:
        median = _median(hours)
        out["median_response_hours"] = round(median, 1)
    return out or None


def near_skills(missing: list[str], have: list[str]) -> list[str]:
    """Missing skills that the Career Graph links to a skill the user has (one hop, any relationship type)."""
    if not missing or not have:
        return []
    from apps.skills.models import Skill, SkillRelationship

    def ids_for(names):
        q = Q()
        for n in names:
            q |= Q(name__iexact=n)
        return {s.pk: s.name.lower() for s in Skill.objects.filter(q)} if names else {}

    missing_ids = ids_for(missing)
    have_ids = ids_for(have)
    if not missing_ids or not have_ids:
        return []
    links = SkillRelationship.objects.filter(
        Q(from_skill_id__in=missing_ids, to_skill_id__in=have_ids)
        | Q(from_skill_id__in=have_ids, to_skill_id__in=missing_ids)
    ).values_list("from_skill_id", "to_skill_id")
    near_names = set()
    for a, b in links:
        near_names.add(missing_ids.get(a) or missing_ids.get(b))
    return [m for m in missing if m.lower() in near_names]


def fit_skills(user, job) -> dict | None:
    """matched / near / missing skill names for a signed-in user. None when there is no profile or the job lists no skills."""
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    from apps.career.models import CareerProfile
    from apps.matching.engine import unified_matching_engine

    profile = CareerProfile.objects.filter(user=user).first()
    if profile is None:
        return None
    try:
        result = unified_matching_engine.match(profile, job)
    except Exception:
        return None
    matched, missing = list(result.matched_requirements), list(result.missing_requirements)
    if not matched and not missing:
        return None
    have = [str(s) for s in (profile.skills or []) if s]
    near = near_skills(missing, have)
    near_set = {n.lower() for n in near}
    return {"matched": matched, "near": near, "missing": [m for m in missing if m.lower() not in near_set]}
