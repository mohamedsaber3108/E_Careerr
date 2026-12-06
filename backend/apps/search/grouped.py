"""Spec 06 task 3: grouped job listings ("Ready to apply now", "One skill away", "Next step in your path").

Additive. Scores come from the one matching engine (apps.matching.engine). A job is placed in the first group
it qualifies for, so no job appears twice. Every job in "ready" can be applied to directly (can_apply_direct).
"""
from __future__ import annotations

from apps.jobs.models import Job
from apps.matching.engine import unified_matching_engine

READY_MIN_SCORE = 60.0
CANDIDATE_CAP = 80
PER_GROUP = 8
GROUP_ORDER = ("ready", "one_skill_away", "next_step")


def _target_roles(profile) -> list[str]:
    roles = getattr(profile, "desired_roles", None) or []
    return [str(r).lower().strip() for r in roles if r]


def _title_fits_path(title: str, roles: list[str]) -> bool:
    low = (title or "").lower()
    return any(r and (r in low or low in r) for r in roles)


def classify(match, job, roles: list[str]) -> str | None:
    """The group key for one scored job, or None when it belongs in the classic list only."""
    if not match.eligible:
        return None
    missing = len(match.missing_requirements)
    matched = len(match.matched_requirements)
    if matched >= 1 and missing == 0 and match.overall_score >= READY_MIN_SCORE and job.can_apply_direct:
        return "ready"
    if missing == 1 and matched >= 1:
        return "one_skill_away"
    if roles and _title_fits_path(job.title, roles):
        return "next_step"
    return None


def build_groups(profile, *, per_group: int = PER_GROUP) -> dict[str, list[dict]]:
    """Score the newest visible jobs for `profile` and return {group: [{job, score, missing}]}."""
    roles = _target_roles(profile)
    groups: dict[str, list[dict]] = {key: [] for key in GROUP_ORDER}
    jobs = (
        Job.objects.visible().select_related("company", "source").prefetch_related("tags")
        .order_by("-posted_at", "-created_at")[:CANDIDATE_CAP]
    )
    for job in jobs:
        match = unified_matching_engine.match(profile, job)
        key = classify(match, job, roles)
        if key is None or len(groups[key]) >= per_group:
            continue
        groups[key].append({
            "job": job,
            "score": round(match.overall_score, 1),
            "missing": list(match.missing_requirements),
        })
    for key in groups:
        groups[key].sort(key=lambda row: row["score"], reverse=True)
    return groups
