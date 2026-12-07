"""P01: server-side page, search and ordering on the company verification queue and the approvals inbox."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import ApprovalRequest
from apps.employers.models import EmployerProfile
from apps.jobs.models import Company

User = get_user_model()
BASE = "/api/v1/admin-api"
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


@pytest.fixture
def admin():
    u = User.objects.create_user(email="lp-adm@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c


def _employer(n, **over):
    company = Company.objects.create(name=f"Company {n:02d}", slug=f"company-{n}", domain="x.test")
    user = User.objects.create_user(email=f"hr{n}@x.test", password=None, role="employer")
    fields = {"verification_requested_at": timezone.now() - timedelta(days=30 - n), **over}
    return EmployerProfile.objects.create(user=user, company=company, job_title="HR", **fields)


def test_companies_page_size_and_total(admin):
    for n in range(1, 8):
        _employer(n)
    d = admin.get(f"{BASE}/company-verifications/?page_size=3&page=2").json()["data"]
    assert (d["count"], d["page"], d["page_size"], d["total_pages"]) == (7, 2, 3, 3)
    assert [r["company"]["name"] for r in d["results"]] == ["Company 04", "Company 05", "Company 06"]


def test_companies_page_is_clamped_and_page_size_capped(admin):
    for n in range(1, 4):
        _employer(n)
    d = admin.get(f"{BASE}/company-verifications/?page=99&page_size=500").json()["data"]
    assert d["page"] == 1 and d["page_size"] == 100 and len(d["results"]) == 3


def test_companies_search_and_ordering(admin):
    for n in range(1, 4):
        _employer(n)
    d = admin.get(f"{BASE}/company-verifications/?search=company 02").json()["data"]
    assert [r["company"]["name"] for r in d["results"]] == ["Company 02"] and d["count"] == 1
    d = admin.get(f"{BASE}/company-verifications/?search=hr3@").json()["data"]
    assert d["count"] == 1
    d = admin.get(f"{BASE}/company-verifications/?ordering=-company").json()["data"]
    assert [r["company"]["name"] for r in d["results"]] == ["Company 03", "Company 02", "Company 01"]


def test_companies_state_filter_runs_in_the_database(admin):
    now = timezone.now()
    _employer(1)
    _employer(2, verification_rejected_at=now, verification_requested_at=now - timedelta(days=1))
    _employer(3, is_verified=True)
    counts = {s: admin.get(f"{BASE}/company-verifications/?state={s}").json()["data"]["count"]
              for s in ("pending", "rejected", "verified", "all")}
    assert counts == {"pending": 1, "rejected": 1, "verified": 1, "all": 3}


@pytest.mark.parametrize("query", ["ordering=password", "page=abc", "page_size=0", "page=-1"])
def test_bad_list_params_are_400(admin, query):
    assert admin.get(f"{BASE}/company-verifications/?{query}").status_code == 400
    assert admin.get(f"{BASE}/approvals/?{query}").status_code == 400


def _approval(n, **over):
    return ApprovalRequest.objects.create(
        action="exports.big", summary=f"Summary {n}", risk="medium", expires_at=timezone.now() + timedelta(days=1),
        **over)


def test_approvals_pagination_search_ordering(admin):
    for n in range(1, 6):
        _approval(n)
    d = admin.get(f"{BASE}/approvals/?page_size=2&page=3").json()["data"]
    assert (d["count"], d["total_pages"], len(d["results"])) == (5, 3, 1)
    d = admin.get(f"{BASE}/approvals/?search=Summary 4").json()["data"]
    assert [r["summary"] for r in d["results"]] == ["Summary 4"]
    d = admin.get(f"{BASE}/approvals/?ordering=created_at").json()["data"]
    assert [r["summary"] for r in d["results"]][:2] == ["Summary 1", "Summary 2"]
    assert admin.get(f"{BASE}/approvals/?status=executed").json()["data"]["count"] == 0
