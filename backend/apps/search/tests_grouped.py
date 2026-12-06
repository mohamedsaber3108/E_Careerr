"""Spec 06 task 3: grouped job listings."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.career.models import CareerProfile
from apps.core.models import FeatureFlag
from apps.jobs.models import Company, Job, Tag

pytestmark = pytest.mark.django_db


def _job(slug, title, skills, *, verified=True):
    company = Company.objects.create(name=f"Co {slug}", slug=f"co-{slug}")
    job = Job.objects.create(
        company=company, title=title, slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d",
        source_url="https://board.example/" + slug,
        direct_apply_url=("https://acme.example/careers/" + slug) if verified else "",
        apply_url_verified=verified, posted_at=datetime.date.today(),
        quality_state="direct_verified" if verified else "needs_verification",
    )
    for name in skills:
        tag, _ = Tag.objects.get_or_create(name=name, defaults={"slug": name})
        job.tags.add(tag)
    return job


@pytest.fixture
def user():
    u = get_user_model().objects.create_user(email="g@example.com", password="pw-12345-Ok")
    CareerProfile.objects.create(
        user=u, skills=["python", "django"], experience_years=4, open_to_remote=True,
        target_roles=[{"role": "data engineer"}],
    )
    return u


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _data(resp):
    body = resp.json()
    return body.get("data", body)


def test_off_by_default_and_needs_sign_in(user):
    assert APIClient().get("/api/v1/search/grouped/").status_code in (401, 403)
    data = _data(_client(user).get("/api/v1/search/grouped/"))
    assert data["enabled"] is False
    assert data["groups"]["ready"] == []


def test_jobs_land_in_the_right_group_once(user):
    FeatureFlag.objects.update_or_create(key="new_job_page", defaults={"label": "New job page", "is_enabled": True})
    _job("ready-1", "Backend Developer", ["python", "django"])
    _job("ready-unverified", "Backend Dev 2", ["python", "django"], verified=False)  # no Apply, not "ready"
    _job("near-1", "API Developer", ["python", "kafka"])
    _job("far-1", "Pilot", ["flying", "navigation"])
    _job("path-1", "Senior Data Engineer", ["spark", "airflow"])
    data = _data(_client(user).get("/api/v1/search/grouped/"))
    groups = data["groups"]
    slugs = {k: [j["slug"] for j in v] for k, v in groups.items()}
    assert slugs["ready"] == ["ready-1"]
    assert "near-1" in slugs["one_skill_away"] and "ready-unverified" not in slugs["ready"]
    assert slugs["next_step"] == ["path-1"]
    flat = [s for v in slugs.values() for s in v]
    assert len(flat) == len(set(flat)) and "far-1" not in flat
    near = next(j for j in groups["one_skill_away"] if j["slug"] == "near-1")
    assert near["missing_skills"] == ["kafka"]


def test_signed_in_user_without_profile_gets_empty_groups():
    u = get_user_model().objects.create_user(email="n@example.com", password="pw-12345-Ok")
    FeatureFlag.objects.update_or_create(key="new_job_page", defaults={"label": "New job page", "is_enabled": True})
    data = _data(_client(u).get("/api/v1/search/grouped/"))
    assert data["profile_ready"] is False
