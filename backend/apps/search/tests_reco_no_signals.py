"""
C-14: a seeker with no profile signal gets no recommendation list, so the
page never shows an invented "% Match" (found by the e2e CI job, PR #27).
Review r1: skills count even without a CareerProfile row; only positive
behaviour counts; the empty list comes from the gate, not an empty table.
"""
import datetime

import pytest
from django.contrib.auth import get_user_model

from apps.career.models import CareerUserSkill
from apps.jobs.models import Company, Job, Source
from apps.search.recommendation_engine import RecommendationEngine
from apps.skills.models import Skill

EMPTY = {
    "target_roles": [], "skills": {}, "experience_years": 0, "target_locations": [],
    "open_to_remote": True, "target_salary_min": None, "target_salary_currency": "USD",
}


def _engine():
    return RecommendationEngine.__new__(RecommendationEngine)


def _user(email):
    return get_user_model().objects.create_user(email=email, password=None, role="jobseeker")


def _visible_job():
    company = Company.objects.create(name="Acme", slug="acme-c14", industry="technology", is_active=True)
    source = Source.objects.create(name="S c14", slug="s-c14", url="https://s.example.com")
    return Job.objects.create(
        title="Python developer", slug="python-dev-c14", company=company, source=source,
        location="Cairo", location_type="onsite", industry="technology", experience_level="mid",
        description="Python and Django", source_url="https://acme.example.com/jobs/1",
        posted_at=datetime.date.today(), status="active", quality_state="active",
    )


def test_no_signal_is_false_for_empty_defaults():
    assert _engine()._has_personal_signals(dict(EMPTY), {}, {}) is False


@pytest.mark.parametrize("key,value", [
    ("target_roles", ["dev"]), ("skills", {"python": {}}), ("target_locations", ["cairo"]),
    ("target_salary_min", 1000), ("experience_years", 2),
])
def test_any_profile_signal_is_enough(key, value):
    data = dict(EMPTY)
    data[key] = value
    assert _engine()._has_personal_signals(data, {}, {}) is True


def test_positive_saved_or_feedback_signal_is_enough():
    assert _engine()._has_personal_signals(dict(EMPTY), {"job-uuid": 1.0}, {}) is True
    assert _engine()._has_personal_signals(dict(EMPTY), {}, {1: 0.5}) is True


def test_only_negative_behaviour_is_not_a_signal():
    assert _engine()._has_personal_signals(dict(EMPTY), {"job-uuid": -1.0}, {}) is False
    assert _engine()._has_personal_signals(dict(EMPTY), {}, {1: -0.5}) is False


@pytest.mark.django_db
def test_new_seeker_without_profile_gets_no_list_even_with_visible_jobs():
    _visible_job()
    assert Job.objects.visible().count() == 1
    user = _user("c14-new@example.test")
    assert RecommendationEngine(user)._get_fallback_recommendations(20) == []


@pytest.mark.django_db
def test_skills_count_without_a_career_profile_row():
    user = _user("c14-skills@example.test")
    CareerUserSkill.objects.create(user=user, skill=Skill.objects.create(name="Python"), proficiency="advanced")
    engine = RecommendationEngine(user)
    data = engine._build_user_preference_data(None)
    assert "python" in data["skills"]
    assert engine._has_personal_signals(data, {}, {}) is True
