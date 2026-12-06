"""Spec 10 task 4: kill switches for features that had none. Live behaviour is unchanged while no flag row exists."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag

User = get_user_model()

# (flag, method, url)
CASES = [
    ("companies_directory", "get", "/api/v1/jobs/companies/"),
    ("cover_letters", "get", "/api/v1/career/cover-letters/"),
    ("resume_builder", "get", "/api/v1/resume/resumes/"),
    ("resume_builder", "get", "/api/v1/resume/templates/"),
    ("ats_score", "post", "/api/v1/career/ats-score/"),
    ("career_goals", "get", "/api/v1/career/goals/"),
    ("career_goals", "get", "/api/v1/career/goals-list/"),
    ("career_goals", "get", "/api/v1/career/learning/"),
    ("rashid", "get", "/api/v1/jobs/some-job/ask-rashid/"),
]


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client():
    u = User.objects.create_user(email="ks@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(u)
    return c


def _call(c, method, url):
    return c.post(url, {}, format="json") if method == "post" else c.get(url)


def _refused(r):
    return r.status_code == 403 and r.json().get("errors", {}).get("code") == "feature_disabled"


@pytest.mark.django_db
@pytest.mark.parametrize("flag,method,url", CASES)
def test_switched_off_feature_is_refused(flag, method, url):
    FeatureFlag.objects.update_or_create(key=flag, defaults={"label": flag, "is_enabled": False})
    assert _refused(_call(_client(), method, url))


@pytest.mark.django_db
@pytest.mark.parametrize("flag,method,url", CASES)
def test_no_flag_row_keeps_the_feature_live(flag, method, url):
    FeatureFlag.objects.filter(key=flag).delete()  # rashid is seeded by core 0012; a missing row must also stay live
    assert not _refused(_call(_client(), method, url))


@pytest.mark.django_db
@pytest.mark.parametrize("flag,method,url", CASES)
def test_row_switched_on_keeps_the_feature_live(flag, method, url):
    FeatureFlag.objects.update_or_create(key=flag, defaults={"label": flag, "is_enabled": True})
    assert not _refused(_call(_client(), method, url))
