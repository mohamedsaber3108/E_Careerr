"""Spec 08 task 1: onboarding wizard state, goals and instant report."""
import datetime

import pytest
from django.urls import reverse

from apps.career.models import CareerGoal, CareerProfile, OnboardingProgress
from apps.core.models import FeatureFlag


def _flag(on=True):
    FeatureFlag.objects.update_or_create(
        key="onboarding_wizard", defaults={"label": "Onboarding wizard", "is_enabled": on}
    )


URLS = ["career:onboarding-wizard", "career:onboarding-report"]


@pytest.mark.django_db
@pytest.mark.parametrize("name", URLS)
def test_off_by_default(auth_client, name):
    resp = auth_client.get(reverse(name))
    assert resp.status_code == 403


@pytest.mark.django_db
def test_goals_off_by_default(auth_client):
    assert auth_client.put(reverse("career:onboarding-goals"), {"role": "QA"}, format="json").status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("name", URLS)
def test_requires_login(api_client, name):
    _flag()
    assert api_client.get(reverse(name)).status_code == 401


@pytest.mark.django_db
def test_state_for_new_user(auth_client):
    _flag()
    data = auth_client.get(reverse("career:onboarding-wizard")).json()["data"]
    assert data["steps_completed"] == []
    assert data["skills"] == []
    assert data["goals"]["role"] == ""


@pytest.mark.django_db
def test_goals_saved_and_steps_marked(auth_client, user):
    _flag()
    resp = auth_client.put(
        reverse("career:onboarding-goals"),
        {"role": "Data Analyst", "country": "Egypt", "salary_min": "1500", "open_to_remote": False,
         "portfolio_url": "https://example.com/me"},
        format="json",
    )
    assert resp.status_code == 200
    profile = CareerProfile.objects.get(user=user)
    assert profile.target_roles[0]["role"] == "Data Analyst"
    assert profile.target_locations[0]["country"] == "Egypt"
    assert float(profile.target_salary_min) == 1500
    assert profile.open_to_remote is False
    steps = OnboardingProgress.objects.get(user=user).steps_completed
    assert "goals" in steps and "portfolio" in steps
    assert CareerGoal.objects.filter(user=user, target_role="Data Analyst").count() == 1
    # saving again updates the same goal instead of piling up new ones
    auth_client.put(reverse("career:onboarding-goals"), {"role": "Data Engineer"}, format="json")
    assert CareerGoal.objects.filter(user=user).count() == 1
    assert CareerGoal.objects.get(user=user).target_role == "Data Engineer"


@pytest.mark.django_db
@pytest.mark.parametrize("body", [
    {},
    {"role": "   "},
    {"role": "QA", "salary_min": "-5"},
    {"role": "QA", "portfolio_url": "javascript:alert(1)"},
    {"role": "QA", "portfolio_url": "ftp://example.com/x"},
])
def test_goals_validation(auth_client, body):
    _flag()
    assert auth_client.put(reverse("career:onboarding-goals"), body, format="json").status_code == 400


@pytest.mark.django_db
def test_old_step_endpoint_still_works_and_accepts_new_steps(auth_client):
    resp = auth_client.patch(reverse("career:onboarding-progress"), {"step_id": "skills"}, format="json")
    assert resp.status_code == 200
    body = resp.json()
    steps = (body.get("data") or body)["steps_completed"]
    assert "skills" in steps


@pytest.mark.django_db
def test_report_for_empty_profile_has_no_invented_data(auth_client):
    _flag()
    data = auth_client.get(reverse("career:onboarding-report")).json()["data"]
    assert data["jobs"] == []
    assert data["strengths"] == [] or all(s["kind"] != "skills" for s in data["strengths"])


@pytest.mark.django_db
def test_report_keeps_only_verified_direct_apply_jobs(auth_client, user, monkeypatch):
    _flag()
    from apps.career import onboarding_service
    from apps.jobs.models import Job

    good, bad = _job("good", direct=True), _job("bad", direct=False)
    recs = [
        {"job_id": str(bad.uuid), "job_title": "bad", "company_name": "C", "location": "Cairo", "score": 0.9},
        {"job_id": str(good.uuid), "job_title": "good", "company_name": "C", "location": "Cairo", "score": 0.8,
         "match_reasons": ["skills"]},
    ]

    class Engine:
        def get_recommendations(self, n_recommendations):
            return recs

    monkeypatch.setattr(
        "apps.search.recommendation_engine.get_recommendation_engine", lambda u: Engine()
    )
    jobs = onboarding_service.build_report(user)["jobs"]
    assert [j["job_id"] for j in jobs] == [str(good.uuid)]
    assert jobs[0]["apply_url"] == good.direct_apply_url
    assert Job.objects.count() == 2


def _job(slug, direct):
    from apps.jobs.models import Company, Job

    company, _ = Company.objects.get_or_create(name="Acme", defaults={"slug": "acme"})
    return Job.objects.create(
        company=company, title=slug, slug=slug, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d",
        direct_apply_url=f"https://acme.example/jobs/{slug}" if direct else "",
        apply_url_verified=direct, posted_at=datetime.date.today(),
        quality_state="direct_verified" if direct else "active",
    )
