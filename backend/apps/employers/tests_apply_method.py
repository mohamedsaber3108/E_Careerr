"""Employer-posted jobs and the direct-apply rule: quick apply on E-Career, or an external URL that passes the checks."""
import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.safe_fetch import SafeFetchResult, SSRFBlockedError
from apps.employers.apply_method import check_external_apply_url
from apps.employers.models import EmployerProfile, JobPosting
from apps.employers.tasks import verify_posting_apply_url
from apps.jobs.models import Company, Job
from apps.verification import models as vmodels

pytestmark = pytest.mark.django_db
User = get_user_model()
JOBS = "/api/v1/employer/jobs/"
FETCH = "apps.core.safe_fetch.safe_fetch"
QUEUE = "apps.employers.tasks.verify_posting_apply_url.delay"


@pytest.fixture(autouse=True)
def _blocked_cache():
    vmodels._blocked_cache = None
    yield
    vmodels._blocked_cache = None


@pytest.fixture
def company():
    return Company.objects.create(name="Acme Corp", slug="acme-corp", industry="technology", is_active=True,
                                  domain="acme.com", website="https://www.acme.com")


@pytest.fixture
def employer(company):
    user = User.objects.create_user(email="owner@acme.com", password="Pass1234!", role="employer")
    EmployerProfile.objects.create(user=user, company=company, job_title="HR", is_verified=True)
    return user


@pytest.fixture
def client(employer):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(employer).access_token}")
    return c


def _body(**extra):
    body = dict(title="Backend Engineer", description="Build APIs", requirements="Python", employment_type="full_time",
                experience_level="mid", remote_type="onsite", location="Cairo")
    body.update(extra)
    return body


def _errors(resp):
    text = str(resp.json())
    return text


# ── host rules (no network) ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("url,expected", [
    ("https://acme.com/careers/12", None),
    ("https://careers.acme.com/apply/9", None),
    ("https://www.acme.com/jobs", None),
    ("https://boards.greenhouse.io/acmecorp/jobs/1", None),
    ("https://jobs.lever.co/acme-corp/abc", None),
    ("https://acme-corp.recruitee.com/o/engineer", None),
    ("https://www.linkedin.com/jobs/view/1", "apply_url_aggregator"),
    ("https://eg.indeed.com/viewjob?jk=1", "apply_url_aggregator"),
    ("https://wuzzuf.net/jobs/p/x", "apply_url_aggregator"),
    ("https://www.bayt.com/en/egypt/jobs/x", "apply_url_aggregator"),
    ("https://notacme.com/careers", "apply_url_not_company_domain"),
    ("https://acme.com.evil.io/careers", "apply_url_not_company_domain"),
    ("https://jobs.evil.com/careers", "apply_url_not_company_domain"),  # a careers-looking name is not enough
    ("https://boards.greenhouse.io/othercorp/jobs/1", "apply_url_not_company_domain"),  # someone else's board
    ("ftp://acme.com/x", "apply_url_invalid"),
    ("", "apply_url_required"),
])
def test_host_rules(company, url, expected):
    assert check_external_apply_url(url, company) == expected


@pytest.mark.parametrize("url", [
    "https://boards.greenhouse.io/acmecorpevil/jobs/1",  # board name only starts with the company name
    "https://jobs.lever.co/acmecorp-fake/abc",
    "https://acmecorpscam.recruitee.com/o/engineer",
])
def test_an_ats_board_must_be_named_exactly_like_the_company(company, url):
    assert check_external_apply_url(url, company) == "apply_url_not_company_domain"


@pytest.mark.parametrize("site", ["greenhouse.io", "https://boards.greenhouse.io", "https://bit.ly/x1",
                                  "https://someone.wixsite.com/acme", "github.io", "https://www.linkedin.com/company/acme"])
def test_a_shared_host_as_the_company_website_authorises_nothing(site):
    shady = Company.objects.create(name="Shady Co", slug="shady-co", industry="technology", is_active=True,
                                   website=site, domain="")
    for url in ("https://boards.greenhouse.io/anyone/jobs/1", "https://bit.ly/x1", "https://x.wixsite.com/acme/jobs",
                "https://anyone.github.io/jobs", "https://greenhouse.io/other"):
        assert check_external_apply_url(url, shady) == "company_domain_missing"


def test_company_without_a_domain_is_told_to_add_one():
    bare = Company.objects.create(name="Bare Co", slug="bare-co", industry="technology", is_active=True)
    assert check_external_apply_url("https://bare.example/careers", bare) == "company_domain_missing"
    assert check_external_apply_url("https://boards.greenhouse.io/bareco/jobs/1", bare) is None


# ── the form API ────────────────────────────────────────────────────────────────────────────
def test_quick_apply_posting_needs_no_url_and_checks_nothing(client):
    with patch(QUEUE) as queued:
        r = client.post(JOBS, _body(apply_method="quick"), format="json")
    assert r.status_code == 201, r.content
    post = JobPosting.objects.get()
    assert post.apply_url == "" and post.apply_url_verified is False
    queued.assert_not_called()
    detail = client.get(f"{JOBS}{post.pk}/").json()
    data = detail.get("data", detail)
    assert data["apply_method"] == "quick" and data["apply_url_status"] == "not_needed"


def test_quick_method_drops_a_url_that_was_sent(client):
    with patch(QUEUE):
        r = client.post(JOBS, _body(apply_method="quick", apply_url="https://acme.com/careers/1"), format="json")
    assert r.status_code == 201 and JobPosting.objects.get().apply_url == ""


def test_external_posting_is_saved_unverified_and_queued(client):
    with patch(QUEUE) as queued:
        r = client.post(JOBS, _body(apply_method="external", apply_url="https://acme.com/careers/1"), format="json")
    assert r.status_code == 201, r.content
    post = JobPosting.objects.get()
    assert post.apply_url == "https://acme.com/careers/1" and post.apply_url_verified is False
    queued.assert_called_once_with(post.pk)
    data = client.get(f"{JOBS}{post.pk}/").json()
    data = data.get("data", data)
    assert data["apply_method"] == "external" and data["apply_url_status"] == "pending"


def test_a_url_with_no_method_means_external_and_none_means_quick(client):
    with patch(QUEUE):
        client.post(JOBS, _body(apply_url="https://acme.com/careers/2"), format="json")
        client.post(JOBS, _body(title="Second"), format="json")
    assert {p.title: bool(p.apply_url) for p in JobPosting.objects.all()} == {"Backend Engineer": True, "Second": False}


@pytest.mark.parametrize("url,code", [
    ("", "apply_url_required"),
    ("https://www.linkedin.com/jobs/view/1", "apply_url_aggregator"),
    ("https://wuzzuf.net/jobs/p/x", "apply_url_aggregator"),
    ("https://jobs.evil.com/careers", "apply_url_not_company_domain"),
    ("https://acme.com.evil.io/x", "apply_url_not_company_domain"),
])
def test_external_posting_with_a_bad_url_is_refused_with_a_code(client, url, code):
    with patch(QUEUE) as queued:
        r = client.post(JOBS, _body(apply_method="external", apply_url=url), format="json")
    assert r.status_code == 400 and f"[{code}]" in _errors(r)
    assert not JobPosting.objects.exists()
    queued.assert_not_called()


def test_changing_the_url_resets_verification_and_checks_again(client, employer, company):
    post = JobPosting.objects.create(
        employer=employer.employer_profile, company=company, title="T", description="d", requirements="r",
        apply_url="https://acme.com/careers/1", apply_url_verified=True,
        apply_url_checked_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        employment_type="full_time", experience_level="mid", remote_type="onsite", location="Cairo")
    with patch(QUEUE) as queued:
        r = client.patch(f"{JOBS}{post.pk}/", {"apply_url": "https://acme.com/careers/2"}, format="json")
    assert r.status_code == 200, r.content
    post.refresh_from_db()
    assert post.apply_url_verified is False and post.apply_url_checked_at is None
    queued.assert_called_once_with(post.pk)
    with patch(QUEUE):  # switching to quick apply clears the URL and the verified state
        client.patch(f"{JOBS}{post.pk}/", {"apply_method": "quick"}, format="json")
    post.refresh_from_db()
    assert post.apply_url == "" and post.apply_url_verified is False


def test_publishing_a_quick_apply_posting_is_allowed(client):
    with patch(QUEUE):
        pk = client.post(JOBS, _body(apply_method="quick"), format="json").json()
    pk = pk.get("data", pk)["id"]
    r = client.post(f"{JOBS}{pk}/publish/")
    assert r.status_code == 200, r.content
    assert JobPosting.objects.get(pk=pk).status == "pending_review"


# ── the background check ────────────────────────────────────────────────────────────────────
def _post(employer, company, url, **extra):
    return JobPosting.objects.create(
        employer=employer.employer_profile, company=company, title="Backend Engineer", description="d",
        requirements="r", apply_url=url, employment_type="full_time", experience_level="mid",
        remote_type="onsite", location="Cairo", **extra)


def _page(final=None, status=200, body="<html><h1>Backend Engineer</h1></html>"):
    def fetch(url, **kw):
        assert kw["method"] == "GET"
        return SafeFetchResult(url=url, final_url=final or url, status_code=status, headers={}, content=body.encode())
    return fetch


def test_background_check_verifies_a_reachable_company_page(employer, company):
    post = _post(employer, company, "https://acme.com/careers/1")
    with patch(FETCH, side_effect=_page()):
        verify_posting_apply_url(post.pk)
    post.refresh_from_db()
    assert post.apply_url_verified is True and post.apply_url_checked_at is not None


@pytest.mark.parametrize("label,fetch", [
    ("404", _page(status=404)),
    ("redirect to an aggregator", _page(final="https://www.indeed.com/viewjob?jk=1")),
    ("redirect off the company domain", _page(final="https://careers.other-company.example/x")),
    ("vacancy closed", _page(body="<h1>Backend Engineer</h1> This job is no longer available")),
    ("ssrf", SSRFBlockedError("http://10.0.0.1", "private ip")),
    ("network error", RuntimeError("boom")),
], ids=lambda v: v if isinstance(v, str) else "")
def test_background_check_fails_closed(employer, company, label, fetch):
    post = _post(employer, company, "https://acme.com/careers/1")
    side = fetch if isinstance(fetch, BaseException) else None
    with patch(FETCH, side_effect=side or fetch):
        verify_posting_apply_url(post.pk)
    post.refresh_from_db()
    assert post.apply_url_verified is False and post.apply_url_checked_at is not None


def test_background_check_never_fetches_a_url_that_fails_the_host_rules(employer, company):
    post = _post(employer, company, "https://www.linkedin.com/jobs/view/1")
    with patch(FETCH) as fetch:
        verify_posting_apply_url(post.pk)
    fetch.assert_not_called()
    post.refresh_from_db()
    assert post.apply_url_verified is False


def test_failed_recheck_takes_the_apply_button_off_a_published_job(employer, company):
    job = Job.objects.create(
        company=company, title="Backend Engineer", slug="pub-1", location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://acme.com/careers/1",
        direct_apply_url="https://acme.com/careers/1", apply_url_verified=True, quality_state="direct_verified",
        posted_at=datetime.date.today(), field_provenance={"apply_method": "external"})
    post = _post(employer, company, "https://acme.com/careers/1", status="published", mirrored_job=job,
                 apply_url_verified=True)
    assert job.can_apply_direct is True
    with patch(FETCH, side_effect=_page(status=404)):
        verify_posting_apply_url(post.pk)
    job.refresh_from_db()
    assert job.apply_url_verified is False and job.can_apply_direct is False
    assert job.quality_state == "needs_verification"


# ── what the approved job shows ─────────────────────────────────────────────────────────────
def _approve(post):
    from apps.employers.admin import JobPostingAdmin

    post.status = "pending_review"
    post.save()
    request = RequestFactory().post("/")
    request.user = User.objects.create_user(email=f"adm{post.pk}@x.com", password="Pass1234!", role="admin", is_staff=True)
    request.session = {}
    request._messages = SimpleNamespace(add=lambda *a, **k: None)
    JobPostingAdmin(JobPosting, AdminSite()).approve_jobs(request, JobPosting.objects.filter(pk=post.pk))
    post.refresh_from_db()
    return post.mirrored_job


def test_approved_external_job_has_no_apply_button_until_verified(employer, company):
    job = _approve(_post(employer, company, "https://acme.com/careers/1"))
    assert job.direct_apply_url == "https://acme.com/careers/1" and job.apply_url_verified is False
    assert job.can_apply_direct is False and job.public_apply_url is None
    assert job.offers_on_platform_apply is False  # the employer chose their own page, not quick apply
    resp = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()["data"]
    assert resp["can_apply_direct"] is False and resp["direct_apply_url"] is None


def test_approved_external_job_with_a_verified_url_shows_the_button(employer, company):
    job = _approve(_post(employer, company, "https://acme.com/careers/1", apply_url_verified=True))
    assert job.can_apply_direct is True and job.offers_on_platform_apply is False


def test_approved_quick_apply_job_takes_applications_on_e_career(employer, company):
    job = _approve(_post(employer, company, ""))
    assert job.direct_apply_url == "" and job.can_apply_direct is False
    assert job.offers_on_platform_apply is True and job.quality_state == "direct_verified"
    data = APIClient().get(f"/api/v1/jobs/{job.slug}/").json()["data"]
    assert data["on_platform_apply"] is True and data["direct_apply_url"] is None
