"""Release gate (ground rules: direct apply links): no path hands a user an apply URL for a job that is not
verified or whose host is a blocked aggregator. One table-driven test per path; the table is the bad jobs.
The paths are listed with file and line in audit/DIRECT_APPLY_GATE.md."""
import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.jobs.models import Company, Job
from apps.verification import models as vmodels

pytestmark = pytest.mark.django_db
User = get_user_model()

# (label, direct_apply_url, apply_url_verified): aggregators even when flagged verified, and an unverified employer URL.
BAD = [
    ("linkedin", "https://www.linkedin.com/jobs/view/123", True),
    ("indeed", "https://eg.indeed.com/viewjob?jk=9", True),
    ("wuzzuf", "https://wuzzuf.net/jobs/p/abc-engineer", True),
    ("bayt", "https://www.bayt.com/en/egypt/jobs/engineer-55/", True),
    ("unverified", "https://acme.example/careers/77", False),
]
GOOD = "https://boards.greenhouse.io/acme/jobs/1"
IDS = [b[0] for b in BAD]


@pytest.fixture(autouse=True)
def _cache():
    vmodels._blocked_cache = None
    yield
    vmodels._blocked_cache = None


def _job(slug, url, verified):
    company = Company.objects.create(name=f"Co {slug}", slug=f"co-{slug}")
    return Job.objects.create(
        company=company, title="Backend Engineer", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://board.example/src/" + slug,
        direct_apply_url=url, apply_url_verified=verified, posted_at=datetime.date.today(),
        quality_state="direct_verified",
    )


def _no_leak(blob, url):
    text = str(blob)
    assert url not in text, f"apply url leaked: {url}"
    assert "board.example/src" not in text, "source_url leaked"


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_public_list_similar_and_detail(label, url, verified):
    job = _job(f"gate-{label}", url, verified)
    _job("gate-sibling", GOOD, True)
    c = APIClient()
    for path in ("/api/v1/jobs/", f"/api/v1/jobs/{job.slug}/", f"/api/v1/jobs/{job.slug}/similar/"):
        r = c.get(path)
        assert r.status_code == 200, path
        _no_leak(r.json(), url)
    assert c.get(f"/api/v1/jobs/{job.slug}/").json()["data"]["can_apply_direct"] is False


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_apply_click_response(label, url, verified):
    job = _job(f"click-{label}", url, verified)
    user = User.objects.create_user(email=f"{label}-click@example.com", password="pw-12345-Ok")
    for client in (APIClient(), _auth(user)):
        data = client.post(f"/api/v1/jobs/{job.slug}/apply/", {"channel": "assisted"}, format="json").json()["data"]
        assert data["source_url"] is None and data.get("click_id") is None
        _no_leak(data, url)


def _auth(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_search_document_and_postgres_hit(label, url, verified):
    from apps.search.document import job_to_search_document
    from apps.search.plugins.postgres_plugin import PostgresSearchPlugin

    job = _job(f"search-{label}", url, verified)
    assert "direct_apply_url" not in job_to_search_document(job)
    hit = PostgresSearchPlugin()._job_to_dict(job)
    assert hit["direct_apply_url"] == "" and "source_url" not in hit


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_search_result_serializer_drops_a_stale_index_url(label, url, verified):
    from apps.search.serializers import SearchResultSerializer

    out = SearchResultSerializer().get_direct_apply_url(SimpleNamespace(data={"direct_apply_url": url}))
    if label == "unverified":
        pytest.skip("an unverified URL never reaches the index; the serializer only re-checks the host")
    assert out == ""
    assert SearchResultSerializer().get_direct_apply_url(SimpleNamespace(data={"direct_apply_url": GOOD})) == GOOD


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_cv_job_match_report(label, url, verified):
    from apps.career.cv_job_match_service import cv_job_match_service
    from apps.career.tests_cv_job_match import CV_TEXT, _Job, _Profile

    job = _Job()
    job.direct_apply_url, job.apply_url_verified = url, verified
    report = cv_job_match_service.build_report(profile=_Profile(), job=job, cv_text=CV_TEXT)
    assert report["job"]["direct_apply_url"] == ""


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_onboarding_report_jobs(label, url, verified):
    from apps.career import onboarding_service

    job = _job(f"onb-{label}", url, verified)
    user = User.objects.create_user(email=f"{label}-onb@example.com", password="pw-12345-Ok")
    engine = SimpleNamespace(get_recommendations=lambda n_recommendations=0: [
        {"job_id": str(job.uuid), "job_title": job.title, "company_name": "Co", "location": "x", "score": 1}])
    with patch("apps.search.recommendation_engine.get_recommendation_engine", return_value=engine):
        assert onboarding_service._direct_apply_jobs(user) == []


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_quick_apply_prepare(label, url, verified):
    from apps.employers.quick_apply_service import quick_apply_service

    job = _job(f"qa-{label}", url, verified)
    user = User.objects.create_user(email=f"{label}-qa@example.com", password="pw-12345-Ok")
    result = quick_apply_service.prepare_application(user, job)
    assert result["apply_url"] is None and result["apply_unavailable_reason"] == "apply_url_not_verified"


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_extension_endpoints_carry_no_job_url(label, url, verified):
    from apps.accounts.extension_tokens import ExtensionToken
    from apps.jobs.models import ApplyClick

    job = _job(f"ext-{label}", url, verified)
    user = User.objects.create_user(email=f"{label}-ext@example.com", password="pw-12345-Ok")
    ApplyClick.objects.create(user=user, job=job, channel="assisted")
    _, raw = ExtensionToken.create_token(user, "t")
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"ExtToken {raw}")
    confirm = c.post("/api/v1/jobs/apply-clicks/confirm/", {"host": "nowhere.example"}, format="json")
    profile = c.get("/api/v1/auth/extension/profile/")
    for r in (confirm, profile):
        _no_leak(r.content.decode(), url)
    pending = _auth(user).get("/api/v1/jobs/apply-clicks/pending/")
    _no_leak(pending.content.decode(), url)


@pytest.mark.parametrize("label,url,verified", BAD, ids=IDS)
def test_sitemap_and_job_alert_code_never_use_an_apply_field(label, url, verified):
    """Sitemap entries and job-alert emails link to the E-Career job page only (static check of the source)."""
    import inspect

    from apps.emails import tasks as email_tasks
    from apps.jobs.sitemaps import JobSitemap

    for source in (inspect.getsource(JobSitemap), inspect.getsource(email_tasks)):
        for field in ("direct_apply_url", "source_url", "public_apply_url"):
            assert field not in source.replace("send_dead_url_notification", ""), field
