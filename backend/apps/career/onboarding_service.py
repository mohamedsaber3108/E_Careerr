"""
Onboarding wizard services (spec 08 task 1).

Reuses existing data only: CareerProfile (CV parse, goals), CareerUserSkill,
the profile completeness calculator, the skill gap analyser and the existing
recommendation engine. Nothing here invents a number: when a source has no
data the matching list is empty and the report says so.
"""
from __future__ import annotations

import logging
from typing import Any

from .models import CareerGoal, CareerProfile, CareerUserSkill

logger = logging.getLogger(__name__)

WIZARD_FLAG = "onboarding_wizard"
REPORT_JOB_LIMIT = 10
# Ask the engine for more than we show: jobs without a verified direct link are dropped.
REPORT_CANDIDATE_POOL = 50
MAX_ITEMS = 12


def get_profile(user) -> CareerProfile:
    profile, _ = CareerProfile.objects.get_or_create(user=user)
    return profile


def collect_skills(user, profile: CareerProfile) -> list[str]:
    """Skill names from the skills table and the CV parse, de-duplicated, order kept."""
    names: list[str] = []
    seen: set[str] = set()
    rows = CareerUserSkill.objects.filter(user=user).select_related('skill').order_by('-verified', 'skill__name')
    candidates = [r.skill.name for r in rows] + [str(s) for s in (profile.skills or []) if s]
    for name in candidates:
        key = name.strip().lower()
        if key and key not in seen:
            seen.add(key)
            names.append(name.strip())
    return names


def goals_snapshot(profile: CareerProfile) -> dict[str, Any]:
    roles = profile.target_roles or []
    locations = profile.target_locations or []
    first_role = roles[0] if roles else {}
    first_loc = locations[0] if locations else {}
    return {
        'role': first_role.get('role', '') if isinstance(first_role, dict) else str(first_role),
        'country': first_loc.get('country', '') if isinstance(first_loc, dict) else str(first_loc),
        'salary_min': float(profile.target_salary_min) if profile.target_salary_min is not None else None,
        'salary_currency': profile.target_salary_currency,
        'open_to_remote': profile.open_to_remote,
        'portfolio_url': profile.portfolio_url or '',
    }


def save_goals(user, data: dict[str, Any]) -> CareerProfile:
    """Write the wizard goals to CareerProfile and keep one role CareerGoal in step."""
    profile = get_profile(user)
    role = data['role']
    profile.target_roles = [{'role': role, 'priority': 1}]
    country = data.get('country') or ''
    profile.target_locations = [{'country': country, 'priority': 1}] if country else []
    profile.target_salary_min = data.get('salary_min')
    profile.open_to_remote = data.get('open_to_remote', True)
    profile.portfolio_url = data.get('portfolio_url', '') or ''
    profile.save(update_fields=[
        'target_roles', 'target_locations', 'target_salary_min',
        'open_to_remote', 'portfolio_url',
    ])
    goal = CareerGoal.objects.filter(user=user, goal_type='role', status='active').order_by('created_at').first()
    if goal is None:
        CareerGoal.objects.create(
            user=user, goal_type='role', title=role[:200], target_role=role,
            target_salary_min=data.get('salary_min'),
        )
    else:
        goal.title = role[:200]
        goal.target_role = role
        goal.target_salary_min = data.get('salary_min')
        goal.save(update_fields=['title', 'target_role', 'target_salary_min'])
    return profile


def wizard_state(user, progress) -> dict[str, Any]:
    profile = get_profile(user)
    return {
        'steps_completed': list(progress.steps_completed or []),
        'cv': {
            'parse_status': profile.cv_parse_status,
            'has_cv': bool(profile.cv_file),
            'parsed_at': profile.cv_parsed_at,
        },
        'skills': collect_skills(user, profile)[:50],
        'goals': goals_snapshot(profile),
    }


def _strengths(skills: list[str], profile: CareerProfile, completeness: dict) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if skills:
        out.append({'kind': 'skills', 'label': ', '.join(skills[:MAX_ITEMS])})
    if profile.experience_years:
        out.append({'kind': 'experience', 'label': str(profile.experience_years)})
    breakdown = completeness.get('breakdown') or {}
    for dim, score in sorted(breakdown.items(), key=lambda kv: -kv[1]):
        if score >= 80 and len(out) < MAX_ITEMS:
            out.append({'kind': 'section', 'label': dim})
    return out


def _gaps(user, completeness: dict) -> dict[str, list[Any]]:
    missing_fields = [
        f.get('label') or f.get('field') or str(f) if isinstance(f, dict) else str(f)
        for f in (completeness.get('missing_fields') or [])
    ][:MAX_ITEMS]
    missing_skills: list[str] = []
    try:
        from .skill_gap_analysis import analyze_skill_gaps
        analysis = analyze_skill_gaps(user)
        for s in analysis.get('missing_skills') or []:
            missing_skills.append(s.get('skill') or s.get('name') or '' if isinstance(s, dict) else str(s))
        missing_skills = [s for s in missing_skills if s][:MAX_ITEMS]
    except Exception:
        logger.warning('onboarding_report_skill_gap_unavailable', exc_info=True)
    return {'profile_fields': missing_fields, 'skills': missing_skills}


def _direct_apply_jobs(user) -> list[dict[str, Any]]:
    """First jobs from the existing recommendation engine that have a verified direct apply link."""
    from apps.jobs.models import Job
    from apps.search.recommendation_engine import get_recommendation_engine

    try:
        recs = get_recommendation_engine(user).get_recommendations(n_recommendations=REPORT_CANDIDATE_POOL)
    except Exception:
        logger.warning('onboarding_report_recommendations_unavailable', exc_info=True)
        return []
    by_uuid = {
        str(j.uuid): j
        for j in Job.objects.filter(uuid__in=[r['job_id'] for r in recs]).select_related('company')
    }
    out: list[dict[str, Any]] = []
    for rec in recs:
        job = by_uuid.get(rec['job_id'])
        if job is None or not job.can_apply_direct:
            continue
        out.append({
            'job_id': rec['job_id'],
            'job_title': rec.get('job_title', job.title),
            'company_name': rec.get('company_name', ''),
            'location': rec.get('location', ''),
            'score': rec.get('score'),
            'match_reasons': rec.get('match_reasons', []),
            'apply_url': job.direct_apply_url,
        })
        if len(out) >= REPORT_JOB_LIMIT:
            break
    return out


def build_report(user) -> dict[str, Any]:
    from .completeness_calculator import calculate_profile_completeness

    profile = get_profile(user)
    skills = collect_skills(user, profile)
    completeness = calculate_profile_completeness(profile)
    return {
        'completeness': {
            'score': completeness.get('score'),
            'breakdown': completeness.get('breakdown', {}),
        },
        'strengths': _strengths(skills, profile, completeness),
        'gaps': _gaps(user, completeness),
        'jobs': _direct_apply_jobs(user),
        'goals': goals_snapshot(profile),
    }
