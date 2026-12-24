"""Patch 01: collectors that lost the job text. Payload shapes follow the platforms' public documentation."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.scraper.ats.ashby import AshbyScraper
from apps.scraper.ats.lever import LeverScraper
from apps.scraper.pipeline import enrich
from apps.skills.job_skills import names
from tests.factories import JobFactory

SR = {"jobAd": {"sections": {
    "companyDescription": {"title": "Company", "text": "<p>FAKE-TEST-Co</p>"},
    "jobDescription": {"title": "Job", "text": "<p>Build reports in Power BI</p>"},
    "qualifications": {"title": "Needs", "text": "<ul><li>SQL</li></ul>"}}}}
WD = {"jobPostingInfo": {"jobDescription": "<p>Python and Docker</p>"}}


class _Resp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def _answers(monkeypatch, body):
    calls = []
    monkeypatch.setattr("apps.scraper.politeness.call", lambda fn, url, **kw: calls.append(url) or _Resp(body))
    return calls


def test_ashby_reads_the_documented_fields(monkeypatch):
    _answers(monkeypatch, {"jobs": [{"title": "Analyst", "jobUrl": "https://jobs.ashbyhq.com/x/1", "id": "1", "location": "Cairo",
                                     "descriptionHtml": "<p>SQL</p>", "publishedAt": "2026-12-01T00:00:00Z",
                                     "isRemote": True, "workplaceType": "Hybrid"}]})
    job = AshbyScraper("x").fetch_jobs()[0]
    assert job["description"] == "<p>SQL</p>" and job["remote_type"] == "hybrid"
    assert job["raw_data"]["posted_at"] == "2026-12-01T00:00:00Z"


def test_lever_keeps_the_requirement_lists():
    text = LeverScraper._full_text({"description": "<p>Intro</p>", "lists": [{"text": "You have", "content": "<li>Excel</li>"}],
                                    "additional": "<p>Benefits</p>"})
    assert text == "<p>Intro</p><h3>You have</h3><ul><li>Excel</li></ul><p>Benefits</p>"


def _empty_job(platform, url, **kw):
    return JobFactory(title="Analyst", description="", quality_state="direct_verified", ats_platform=platform, direct_apply_url=url,
                      apply_url_verified=True, expires_at=timezone.now() + timedelta(days=9), **kw)


@pytest.mark.django_db
@pytest.mark.parametrize("platform,url,body,called,skills", [
    ("smartrecruiters", "https://jobs.smartrecruiters.com/Co/744000-analyst", SR,
     "https://api.smartrecruiters.com/v1/companies/Co/postings/744000", {"power bi", "sql"}),
    ("workday", "https://co.wd5.myworkdayjobs.com/Site/job/Cairo/Analyst_JR1", WD,
     "https://co.wd5.myworkdayjobs.com/wday/cxs/co/Site/job/Cairo/Analyst_JR1", {"python", "docker"}),
])
def test_empty_jobs_get_their_text_and_skills(monkeypatch, platform, url, body, called, skills):
    calls = _answers(monkeypatch, body)
    job = _empty_job(platform, url)
    job.tags.clear()
    before = job.updated_at
    assert enrich.enrich_empty_jobs() == {"tried": 1, "filled": 1, "failed": 0}
    job.refresh_from_db()
    assert calls == [called] and job.description and "<" not in job.description
    assert names(job) >= skills and job.updated_at == before
    assert enrich.enrich_empty_jobs()["tried"] == 0


@pytest.mark.django_db
def test_icims_reads_the_job_posting_data_of_the_page(monkeypatch):
    page = '<script type="application/ld+json">{"@type": "JobPosting", "description": "&lt;p&gt;AutoCAD&lt;/p&gt;"}</script>'
    asked = []
    monkeypatch.setattr("apps.scraper.politeness.call",
                        lambda fn, url, **kw: asked.append(url) or type("R", (), {"text": page, "raise_for_status": lambda self: None})())
    job = _empty_job("icims", "https://careers-co.icims.com/jobs/12/engineer/job")
    assert enrich.enrich_empty_jobs()["filled"] == 1
    job.refresh_from_db()
    assert job.description == "AutoCAD" and asked == ["https://careers-co.icims.com/jobs/12/engineer/job?in_iframe=1"]


@pytest.mark.django_db
def test_a_job_without_text_is_not_asked_again_every_hour_and_foreign_hosts_never(monkeypatch):
    calls = _answers(monkeypatch, {})
    _empty_job("smartrecruiters", "https://jobs.smartrecruiters.com/Co/1")
    _empty_job("workday", "https://evil.example.test/Site/job/1")
    assert enrich.enrich_empty_jobs() == {"tried": 1, "filled": 0, "failed": 0}
    assert enrich.enrich_empty_jobs()["tried"] == 0 and len(calls) == 1


@pytest.mark.django_db
def test_seen_again_fills_only_an_empty_text():
    job = _empty_job("ashby", "https://jobs.ashbyhq.com/x/1")
    assert enrich.fill_missing(job, {"description": "<p>Excel</p>"}) and job.description == "Excel"
    assert not enrich.fill_missing(job, {"description": "<p>Other</p>"})
