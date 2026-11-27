"""
C-14: a seeker with no profile signal gets no recommendation list, so the
page never shows an invented "% Match" (found by the e2e CI job, PR #27).
"""
import pytest
from django.contrib.auth import get_user_model

from apps.search.recommendation_engine import RecommendationEngine

EMPTY = {
    "target_roles": [], "skills": {}, "experience_years": 0, "target_locations": [],
    "open_to_remote": True, "target_salary_min": None, "target_salary_currency": "USD",
}


def _engine():
    return RecommendationEngine.__new__(RecommendationEngine)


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


def test_saved_or_feedback_signal_is_enough():
    assert _engine()._has_personal_signals(dict(EMPTY), {"job-uuid": 1.0}, {}) is True
    assert _engine()._has_personal_signals(dict(EMPTY), {}, {1: 0.5}) is True


@pytest.mark.django_db
def test_new_seeker_without_profile_gets_no_scored_list():
    user = get_user_model().objects.create_user(
        email="c14-new@example.test", password=None, role="jobseeker"
    )
    assert RecommendationEngine(user)._get_fallback_recommendations(20) == []
