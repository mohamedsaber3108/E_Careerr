"""Daily plan (spec 14 E2): up to 3 jobs for today, why each fits, and which of the user's CVs to send.

Behind the `daily_plan` switch (OFF by default; per-user and per-company overrides apply because every check passes
the user). It reuses the daily picks selection (`daily_picks.select_jobs`), so a planned job always:
  * is publicly visible and `job.can_apply_direct` is true (verified employer URL, still open, not an aggregator);
  * matches at least one skill of the user, so it has something to explain;
  * was not saved, applied to, or planned in the last 14 days.
The plan never applies for the user. It only names the job, the reasons and the CV; the user opens the employer's
page and applies by hand.

The CV suggestion is the user's active resume that lists the most skills the job asks for (ties go to the most
recently edited one). If no resume lists any of them, the most recently edited resume is suggested and the basis says
so ("latest"). A user with no resume gets no CV line. Nothing is invented: skills shown are the ones both the CV and
the job state.

Entitlement uses the same helper as other gated features (`entitlements.check_user`): with `entitlements_enforced`
OFF everyone is entitled; ON, a plan without `daily_plan` gets the upgrade options. Builds are idempotent per user
and day (a repeat call returns the same rows).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from apps.analytics import daily_picks
from apps.analytics.models import DailyPlanItem

logger = logging.getLogger(__name__)
FLAG = "daily_plan"
FEATURE = "daily_plan"
PLAN_SIZE = 3
NO_REPEAT_DAYS = 14
CV_SKILLS_SHOWN = 6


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
        logger.exception("daily_plan entitlement lookup failed")
        return False, None


def _skill_names(items) -> list[str]:
    """Skill names of a resume. The list holds strings or {"name": ...} objects."""
    out = []
    for item in items or []:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
    return out


def choose_resume(user, wanted_skills):
    """(resume, basis, shared skills). The resume to send for a job that asks for `wanted_skills`."""
    from apps.resume.models import Resume

    resumes = list(Resume.objects.filter(user=user, is_active=True).order_by("-updated_at", "-created_at"))
    if not resumes:
        return None, DailyPlanItem.CV_BASIS_NONE, []
    wanted = {w.strip().lower(): w.strip() for w in wanted_skills if isinstance(w, str) and w.strip()}
    best, best_have = None, []
    for resume in resumes:  # newest first, and only a strictly better overlap replaces: ties keep the newest
        have = sorted({wanted[s.lower()] for s in _skill_names(resume.skills) if s.lower() in wanted})
        if best is None or len(have) > len(best_have):
            best, best_have = resume, have
    if best_have:
        return best, DailyPlanItem.CV_BASIS_SKILLS, best_have[:CV_SKILLS_SHOWN]
    return resumes[0], DailyPlanItem.CV_BASIS_LATEST, []


def build_for_user(user, day=None) -> list:
    """Create (or return) today's plan. Empty list when not switched on, not entitled, or no profile with skills."""
    day = day or timezone.localdate()
    existing = list(DailyPlanItem.objects.filter(user=user, day=day).select_related("job", "job__company", "resume")
                    .order_by("position"))
    if existing:
        return existing
    if not enabled(user) or not daily_picks.profile_ready(user) or not entitlement(user)[0]:
        return []
    skip = daily_picks.seen_job_ids(user)
    skip |= set(DailyPlanItem.objects.filter(user=user, day__gte=day - timedelta(days=NO_REPEAT_DAYS))
                .values_list("job_id", flat=True))
    out = []
    for position, (score, job, m) in enumerate(daily_picks.select_jobs(user, skip, PLAN_SIZE), start=1):
        reasons = (list(m.strengths) or [m.recommendation])[:4]
        resume, basis, shared = choose_resume(user, list(m.matched_requirements) + list(m.missing_requirements))
        out.append(DailyPlanItem.objects.get_or_create(
            user=user, day=day, job=job,
            defaults={"position": position, "score": round(score, 1), "reasons": reasons,
                      "resume": resume, "cv_basis": basis, "cv_skills": shared})[0])
    return out


def present(user, items) -> list:
    """The plan as the API shows it. Each line is checked again now: a job that stopped being applyable since the
    morning (expired, link broken, host blocked) or no longer matches is left out."""
    from apps.jobs.visibility import visible_ids

    profile = daily_picks._profile(user)
    shown = visible_ids(i.job_id for i in items)
    out = []
    for item in items:
        if str(item.job_id) not in shown:
            continue
        found = daily_picks._evaluate(profile, item.job)
        if not found:
            continue
        _m, matched, missing = found
        cv = None
        if item.resume_id and item.resume is not None:
            cv = {"id": str(item.resume.uuid), "title": item.resume.title, "basis": item.cv_basis,
                  "skills": item.cv_skills}
        out.append({
            "position": item.position, "job_id": str(item.job_id), "slug": item.job.slug, "title": item.job.title,
            "company": item.job.company.name if item.job.company else "", "location": item.job.location or "",
            "day": item.day.isoformat(), "score": item.score, "reasons": item.reasons,
            "matched_skills": matched, "missing_skills": missing, "can_apply_direct": True, "cv": cv,
        })
    return out
