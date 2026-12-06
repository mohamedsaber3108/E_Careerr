"""Spec 04 task 4: company overview (team, jobs, applicants, usage, quality, response time, funnel)."""
import datetime
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.admin_api_companies import listing_quality
from apps.core.models import AdminRoleAssignment, CompanySubscription, FeatureFlag, SubscriptionPlan
from apps.employers.models import (
    EmployerProfile, EmployerTeamMember, JobApplication, JobPosting, TalentPool,
)
from apps.jobs.models import Company, Job, Source

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _on(on=True):
    FeatureFlag.objects.update_or_create(key="company_admin_insights",
                                         defaults={"label": "Company insights", "is_enabled": on})
    cache.clear()


def _admin():
    u = User.objects.create_user(email="co-ov@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c


def _post(owner, company, n, **kw):
    src = Source.objects.get_or_create(slug="ov-src", defaults={"name": "D", "url": "https://example.com"})[0]
    job = Job.objects.create(title=f"J{n}", slug=f"j-ov-{n}", company=company, location="Cairo",
                             location_type="onsite", industry="technology", experience_level="mid",
                             source_url=f"https://example.com/{n}", source=src, status="active",
                             posted_at=datetime.date(2026, 1, 1))
    data = dict(employer=owner, company=company, mirrored_job=job, title=f"J{n}", description="d" * 400,
                requirements="r" * 150, apply_url="https://example.com/apply", employment_type="full_time",
                experience_level="mid", remote_type="onsite", location="Cairo", status="published",
                salary_min=1, salary_max=2, apply_url_verified=True)
    data.update(kw)
    return JobPosting.objects.create(**data), job


@pytest.fixture
def world():
    co = Company.objects.create(name="Acme", slug="acme-ov", industry="technology", is_active=True, domain="acme.test")
    boss = User.objects.create_user(email="boss@acme.test", password=None, role="employer")
    prof = EmployerProfile.objects.create(user=boss, company=co, job_title="CEO", is_verified=True)
    return co, boss, prof


def _url(co):
    return f"/api/v1/admin-api/companies/{co.uuid}/overview/"


@pytest.mark.django_db
def test_off_by_default_and_needs_permission(world):
    co, _, _ = world
    c = _admin()
    r = c.get(_url(co))
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_off"
    _on()
    assert c.get(_url(co)).status_code == 200
    # a role with candidates only cannot read company insights
    agent = User.objects.create_user(email="sa@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=agent, role="support_agent")
    c2 = APIClient()
    c2.force_authenticate(agent)
    assert c2.get(_url(co)).status_code == 403
    verifier = User.objects.create_user(email="ev@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=verifier, role="employer_verifier")
    c3 = APIClient()
    c3.force_authenticate(verifier)
    assert c3.get(_url(co)).status_code == 200
    assert c.get(f"/api/v1/admin-api/companies/{'0' * 8}-0000-0000-0000-{'0' * 12}/overview/").status_code == 404


@pytest.mark.django_db
def test_overview_numbers_come_from_real_rows(world):
    co, boss, prof = world
    _on()
    now = timezone.now()
    p1, j1 = _post(prof, co, 1)
    _post(prof, co, 2, description="short", apply_url_verified=False, salary_min=None, views_count=7, clicks_count=3)
    _post(prof, co, 3, status="published", expires_at=now - timedelta(days=1))
    _post(prof, co, 4, status="draft")
    rec = User.objects.create_user(email="rec@acme.test", password=None, role="employer")
    EmployerTeamMember.objects.create(user=rec, company=co, role="recruiter", is_active=True, accepted_at=now)
    EmployerTeamMember.objects.create(company=co, invite_email="new@acme.test", role="viewer")
    plan = SubscriptionPlan.objects.create(name="Pro-ov", job_posting_limit=10, seat_limit=3)
    CompanySubscription.objects.create(company=co, plan=plan, status="active")
    TalentPool.objects.create(employer=prof, name="Pool")

    cands = [User.objects.create_user(email=f"c{i}@x.test", password=None) for i in range(3)]
    a1 = JobApplication.objects.create(user=cands[0], job=j1)
    JobApplication.objects.create(user=cands[1], job=j1)
    a3 = JobApplication.objects.create(user=cands[2], job=j1)
    a1.status = "viewed"
    a1.save()
    a3.status = "shortlisted"
    a3.save()
    JobApplication.objects.filter(pk=a1.pk).update(applied_at=now - timedelta(hours=10),
                                                   first_response_at=now - timedelta(hours=6))

    d = _admin().get(_url(co)).json()["data"]
    assert d["jobs"]["by_status"] == {"published": 3, "draft": 1}
    assert d["jobs"]["expired"] == 1
    assert d["team"]["active_seats"] == 1
    assert {m["email"] for m in d["team"]["members"]} == {"rec@acme.test", "new@acme.test"}
    assert d["applicants"]["by_stage"] == {"applied": 1, "viewed": 1, "shortlisted": 1}
    assert d["funnel"] == {"applied": 3, "viewed": 2, "shortlisted": 1, "rejected": 0}
    assert d["response_time"]["responded"] == 2
    assert d["usage"]["plan"]["name"] == "Pro-ov" and d["usage"]["plan"]["seat_limit"] == 3
    assert d["usage"]["views"] == 7 and d["usage"]["clicks"] == 3
    assert d["usage"]["applications_30d"] == 3 and d["usage"]["talent_pools"] == 1
    assert d["quality"]["average"] is not None
    worst = min(d["quality"]["listings"], key=lambda x: x["score"])
    assert set(worst["missing"]) >= {"description_300", "salary_range", "apply_url_verified"}
    assert "c0@x.test" not in str(d)  # no candidate identity


@pytest.mark.django_db
def test_response_time_is_set_once_when_status_leaves_applied(world):
    co, _, prof = world
    _, job = _post(prof, co, 1)
    u = User.objects.create_user(email="rt@x.test", password=None)
    a = JobApplication.objects.create(user=u, job=job)
    assert a.first_response_at is None
    a.status = "viewed"
    a.save(update_fields=["status"])
    a.refresh_from_db()
    first = a.first_response_at
    assert first is not None
    a.status = "shortlisted"
    a.save()
    a.refresh_from_db()
    assert a.first_response_at == first


@pytest.mark.django_db
def test_company_with_nothing_reports_null_not_zero_average(world):
    co, _, _ = world
    _on()
    d = _admin().get(_url(co)).json()["data"]
    assert d["quality"]["average"] is None and d["response_time"]["median_hours"] is None
    assert d["funnel"]["applied"] == 0


def test_listing_quality_weights_add_to_100():
    class P:
        description, requirements, salary_min, salary_max = "d" * 300, "r" * 100, 1, 2
        apply_url_verified, location = True, "Cairo"

    assert listing_quality(P()) == (100, [])
    P.apply_url_verified = False
    assert listing_quality(P()) == (75, ["apply_url_verified"])
