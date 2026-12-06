"""sample_apply_links: read-only sample of Apply links, with the fetcher mocked (no network)."""
import datetime
import json
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command

from apps.core.safe_fetch import SafeFetchResult, SSRFBlockedError
from apps.jobs.models import Company, Job
from apps.verification import models as vmodels

pytestmark = pytest.mark.django_db
FETCH = "apps.jobs.management.commands.sample_apply_links.safe_fetch"
WAIT = "apps.scraper.politeness.wait_for_url_host"


@pytest.fixture(autouse=True)
def _blocked_cache():
    vmodels._blocked_cache = None
    yield
    vmodels._blocked_cache = None


def _job(slug, url, verified=True, title="Backend Engineer"):
    company = Company.objects.create(name=f"Co {slug}", slug=f"co-{slug}")
    return Job.objects.create(
        company=company, title=title, slug=slug, location="Remote", location_type="remote", industry="technology",
        experience_level="mid", description="d", source_url="https://board.example/x", direct_apply_url=url,
        apply_url_verified=verified, posted_at=datetime.date.today(), quality_state="direct_verified",
    )


def _page(final, status=200, body="<html><h1>Backend Engineer</h1></html>"):
    def fetch(url, **kw):
        assert kw["method"] == "GET" and kw["timeout"] == 10
        return SafeFetchResult(url=url, final_url=final or url, status_code=status, headers={}, content=body.encode())
    return fetch


def _run(*args):
    out = StringIO()
    with patch(WAIT):
        call_command("sample_apply_links", *args, stdout=out)
    return out.getvalue()


def test_reports_each_check_and_pass_rate_and_writes_nothing():
    _job("ok-ats", "https://boards.greenhouse.io/acme/jobs/1")
    _job("closed", "https://acme.example/jobs/2")
    _job("hidden-unverified", "https://acme.example/jobs/3", verified=False)
    pages = {
        "https://boards.greenhouse.io/acme/jobs/1": ("https://boards.greenhouse.io/acme/jobs/1", 200,
                                                      "<h1>Backend Engineer</h1>"),
        "https://acme.example/jobs/2": ("https://acme.example/jobs/2", 200, "<h1>Backend Engineer</h1> This job is no longer available"),
    }

    def fetch(url, **kw):
        final, status, body = pages[url]
        return SafeFetchResult(url=url, final_url=final, status_code=status, headers={}, content=body.encode())

    before = list(Job.objects.values_list("pk", "apply_url_verified", "quality_state", "apply_url_checked_at"))
    with patch(FETCH, side_effect=fetch):
        data = json.loads(_run("--n", "10", "--json"))
    assert list(Job.objects.values_list("pk", "apply_url_verified", "quality_state", "apply_url_checked_at")) == before
    t = data["totals"]
    assert t["sampled"] == 2 and t["passed"] == 1 and t["pass_percent"] == 50.0
    rows = {r["slug"]: r for r in data["rows"]}
    assert rows["ok-ats"]["known_ats"] == "greenhouse" and rows["ok-ats"]["final_host"] == "boards.greenhouse.io"
    assert rows["ok-ats"]["posting"] == "present" and rows["ok-ats"]["ok"] is True
    assert rows["closed"]["posting"] == "closed" and rows["closed"]["ok"] is False


def test_final_host_on_blocked_aggregator_fails():
    _job("agg", "https://acme.example/redir/1")
    with patch(FETCH, side_effect=_page("https://www.indeed.com/viewjob?jk=1")):
        data = json.loads(_run("--json"))
    row = data["rows"][0]
    assert row["blocked_aggregator"] is True and row["ok"] is False and row["final_host"] == "www.indeed.com"
    assert data["totals"]["blocked_aggregator_final_host"] == 1


def test_errors_ssrf_and_404_are_reported_not_raised():
    _job("e1", "https://a.example/1")
    _job("e2", "https://b.example/2")
    _job("e3", "https://c.example/3")

    def fetch(url, **kw):
        if "a.example" in url:
            raise SSRFBlockedError(url, "private ip")
        if "b.example" in url:
            raise RuntimeError("boom")
        return SafeFetchResult(url=url, final_url=url, status_code=404, headers={}, content=b"")

    with patch(FETCH, side_effect=fetch):
        data = json.loads(_run("--json"))
    assert data["totals"]["sampled"] == 3 and data["totals"]["passed"] == 0
    assert data["totals"]["fetch_failed"] == 2
    reasons = {r["slug"]: r["reason"] for r in data["rows"]}
    assert reasons["e1"].startswith("ssrf_blocked") and reasons["e2"] == "error:RuntimeError"


def test_n_limits_the_sample_and_output_file_is_written(tmp_path):
    for i in range(5):
        _job(f"many-{i}", f"https://acme.example/jobs/{i}")
    out = tmp_path / "sub" / "sample.md"
    with patch(FETCH, side_effect=_page("")):
        text = _run("--n", "3", "--seed", "1", "--output", str(out))
    assert "wrote" in text
    body = out.read_text()
    assert "Sampled 3 public jobs" in body and "Pass rate: 100.0%" in body
