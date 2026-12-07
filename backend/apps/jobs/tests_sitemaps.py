"""Sitemap: SPA paths, only visible jobs with a verified direct apply link, never API URLs."""
import datetime

import pytest
from apps.jobs.models import Company, Job

pytestmark = pytest.mark.django_db


def _job(slug, company, **kw):
    data = dict(
        company=company, title="Backend Engineer", slug=slug, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="Test", source_url="https://board.example/l/1",
        direct_apply_url="https://acme.example/careers/" + slug, apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    data.update(kw)
    return Job.objects.create(**data)


def _job_urls():
    from apps.jobs.sitemaps import JobSitemap

    sm = JobSitemap()
    return [sm.location(j) for j in sm.items()]


def test_job_and_company_urls_are_spa_paths():
    from apps.jobs.sitemaps import CompanySitemap

    company = Company.objects.create(name="Acme", slug="acme-sm")
    _job("sm-ok", company)
    assert _job_urls() == ["/jobs/sm-ok"]
    sm = CompanySitemap()
    assert [sm.location(c) for c in sm.items()] == ["/companies/acme-sm"]


def test_unverified_or_unlinked_jobs_are_left_out():
    company = Company.objects.create(name="Acme", slug="acme-sm2")
    _job("sm-unverified", company, apply_url_verified=False)
    _job("sm-nourl", company, direct_apply_url="")
    _job("sm-rejected", company, quality_state="rejected")
    _job("sm-expired", company, is_expired=True)
    _job("sm-listed", company)
    assert _job_urls() == ["/jobs/sm-listed"]


def test_static_pages_are_the_public_spa_routes():
    from apps.jobs.sitemaps import StaticPagesSitemap

    sm = StaticPagesSitemap()
    locs = [sm.location(i) for i in sm.items()]
    assert "/jobs" in locs and "/pricing" in locs and "/about" in locs and all(loc.startswith("/") for loc in locs)
    assert not any("/api/" in loc or "/app/" in loc for loc in locs)
