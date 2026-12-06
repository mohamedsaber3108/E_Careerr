"""P05: additive job page v2 facts (salary estimate, company snapshot, fit skills). Hidden when the data is absent."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.career.models import CareerProfile
from apps.core.flags import clear_cache
from apps.core.models import FeatureFlag
from apps.employers.models import JobApplication
from apps.jobs.models import Company, Job, JobTag, Tag
from apps.salary.models import MarketRate
from apps.skills.models import Skill, SkillRelationship

pytestmark = pytest.mark.django_db


def _flag(on):
    FeatureFlag.objects.update_or_create(key="new_job_page", defaults={"label": "New job page", "is_enabled": on})
    clear_cache("new_job_page")


def _job(slug, company, **kw):
    data = dict(
        company=company, title="Backend Engineer", slug=slug, location="Cairo",
        location_type="onsite", industry="technology", experience_level="senior",
        description="Test", source_url="https://board.example/l/1",
        direct_apply_url="https://acme.example/careers/" + slug, apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    data.update(kw)
    return Job.objects.create(**data)


def _get(slug, client=None):
    body = (client or APIClient()).get(f"/api/v1/jobs/{slug}/").json()
    return body.get("data", body)


def _rate(**kw):
    data = dict(
        role="Backend Engineer", location="Cairo", experience_level="senior", currency="EGP",
        percentile_25=40000, percentile_50=50000, percentile_75=60000, percentile_90=70000, sample_size=12,
    )
    data.update(kw)
    return MarketRate.objects.create(**data)


def test_facts_are_null_while_the_flag_is_off():
    _flag(False)
    _rate()
    body = _get(_job("f-off", Company.objects.create(name="Acme", slug="acme-f0")).slug)
    assert body["salary_estimate"] is None and body["company_snapshot"] is None and body["fit_skills"] is None


def test_salary_estimate_is_labelled_and_needs_a_real_sample():
    _flag(True)
    _rate()
    body = _get(_job("f-est", Company.objects.create(name="Acme", slug="acme-f1")).slug)
    assert body["salary_estimate"] == {
        "min": 40000, "max": 60000, "currency": "EGP", "sample_size": 12, "is_estimate": True,
    }
    MarketRate.objects.update(sample_size=2)
    assert _get("f-est")["salary_estimate"] is None


def test_no_estimate_when_the_job_publishes_a_salary():
    _flag(True)
    _rate()
    _job("f-pub", Company.objects.create(name="Acme", slug="acme-f2"), salary_min=1, salary_max=2)
    assert _get("f-pub")["salary_estimate"] is None


def test_company_snapshot_hides_fields_without_data():
    _flag(True)
    company = Company.objects.create(name="Acme", slug="acme-f3")
    _job("f-co", company)
    assert _get("f-co")["company_snapshot"] == {"open_roles": 1}
    company.size = "51-200"
    company.save()
    assert _get("f-co")["company_snapshot"] == {"size": "51-200", "open_roles": 1}


def test_company_hiring_speed_needs_three_responses():
    _flag(True)
    company = Company.objects.create(name="Acme", slug="acme-f4")
    job = _job("f-speed", company)
    User = get_user_model()
    for i in range(3):
        user = User.objects.create_user(email=f"s{i}@example.com", password="x" * 12)
        app = JobApplication.objects.create(user=user, job=job)
        JobApplication.objects.filter(pk=app.pk).update(
            first_response_at=app.applied_at + datetime.timedelta(hours=10 * (i + 1)),
        )
        if i == 1:
            assert "median_response_hours" not in (_get("f-speed")["company_snapshot"] or {})
    assert _get("f-speed")["company_snapshot"]["median_response_hours"] == 20.0


def test_fit_skills_near_comes_from_the_career_graph():
    _flag(True)
    job = _job("f-fit", Company.objects.create(name="Acme", slug="acme-f5"))
    for name in ("python", "django", "kubernetes"):
        JobTag.objects.create(job=job, tag=Tag.objects.create(name=name, slug=name))
    user = get_user_model().objects.create_user(email="fit@example.com", password="x" * 12)
    CareerProfile.objects.update_or_create(user=user, defaults={"skills": ["Python", "Flask"]})
    flask = Skill.objects.create(name="Flask", esco_uri="urn:t:flask")
    django = Skill.objects.create(name="Django", esco_uri="urn:t:django")
    Skill.objects.create(name="Python", esco_uri="urn:t:python")
    SkillRelationship.objects.create(from_skill=flask, to_skill=django, relationship_type="related_to")
    client = APIClient()
    client.force_authenticate(user)
    fit = _get("f-fit", client)["fit_skills"]
    assert fit == {"matched": ["python"], "near": ["django"], "missing": ["kubernetes"]}
    assert _get("f-fit")["fit_skills"] is None  # anonymous visitors get nothing
