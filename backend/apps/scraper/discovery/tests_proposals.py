"""Discovery to proposals: JobSpy and Common Crawl candidates queue for staff review. No network, no fetch."""
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.jobs.models import Job, Source
from apps.scraper.discovery import proposals as px
from apps.scraper.models import SourceProposal

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"

JOBSPY_ROWS = [
    {"title": "Backend Engineer", "company_name": "Nile Tech", "description": "x", "location": "Cairo, Egypt",
     "source": "indeed_egypt", "source_url": "https://eg.indeed.com/viewjob?jk=1"},
    {"title": "Data Analyst", "company_name": "Nile Tech", "description": "y", "location": "Giza, Egypt",
     "source": "indeed_egypt", "source_url": "https://eg.indeed.com/viewjob?jk=2"},
    {"title": "QA", "company_name": "Delta Foods", "description": "", "location": "Alexandria",
     "source": "indeed_egypt", "source_url": "https://eg.indeed.com/viewjob?jk=3"},
    {"title": "x", "company_name": "", "location": ""},
    {"title": "y", "company_name": "nan", "location": ""},
]


def _flag(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": on})


def test_jobspy_rows_become_one_proposal_per_company_without_any_aggregator_url():
    out = px.queue_jobspy(JOBSPY_ROWS, "jobspy_egypt")
    assert out["created"] == 2
    nile = SourceProposal.objects.get(name="Nile Tech")
    assert nile.origin == "jobspy_egypt" and nile.region == "egypt" and nile.country == "EG"
    assert nile.evidence["postings"] == 2 and nile.evidence["titles"] == ["Backend Engineer", "Data Analyst"]
    assert nile.status == "open" and nile.dedupe_key.startswith("name:")
    blob = repr([(p.careers_url, p.board_url, p.evidence) for p in SourceProposal.objects.all()])
    assert "indeed" not in blob and "viewjob" not in blob
    assert Source.objects.count() == 0 and Job.objects.count() == 0  # never a Source or a job


def test_gulf_region_and_country_from_the_location_text():
    px.queue_jobspy([{"title": "t", "company_name": "Gulf Co", "location": "Dubai, United Arab Emirates"}], "jobspy_gulf")
    p = SourceProposal.objects.get()
    assert (p.region, p.country) == ("gulf", "AE")
    px.queue_jobspy([{"title": "t", "company_name": "Gulf Two", "location": "UAE"}], "jobspy_gulf")
    assert SourceProposal.objects.get(name="Gulf Two").region == "gulf"


def test_same_employer_is_queued_once_and_counted_again():
    assert px.queue_jobspy(JOBSPY_ROWS[:1], "jobspy_egypt")["created"] == 1
    out = px.queue_jobspy(JOBSPY_ROWS[:1], "jobspy_egypt")
    assert out["created"] == 0 and out["seen_again"] == 1
    assert SourceProposal.objects.count() == 1 and SourceProposal.objects.get().seen_count == 2


def test_existing_sources_are_not_proposed_again():
    Source.objects.create(name="Nile Tech", slug="nile-tech", url="https://niletech.example.eg/careers", type="scraper")
    Source.objects.create(name="Acme Board", slug="acme", url="https://boards.greenhouse.io/acme", type="ats",
                          ats_platform="greenhouse")
    assert px.queue_jobspy(JOBSPY_ROWS[:2], "jobspy_egypt")["exists_source"] == 1
    assert px.queue_candidate({"name": "Other", "careers_url": "https://www.niletech.example.eg/jobs"}, "x") == "exists_source"
    assert px.queue_candidate({"name": "Acme", "platform": "greenhouse", "slug": "acme"}, "common_crawl") == "exists_source"
    assert SourceProposal.objects.count() == 0


def test_aggregator_urls_are_refused():
    for url in ("https://www.linkedin.com/jobs/view/1", "https://eg.indeed.com/viewjob?jk=9", "https://www.bayt.com/en/job/1"):
        assert px.queue_candidate({"name": "X", "careers_url": url}, "jobspy_egypt") == "aggregator"
    assert px.queue_candidate({"name": "", "careers_url": ""}, "x") == "invalid"
    assert SourceProposal.objects.count() == 0


def test_careers_url_dedupes_by_domain_and_detects_the_board():
    assert px.queue_candidate({"name": "Delta", "careers_url": "https://www.delta.example.com.eg/careers"}, "common_crawl") == "created"
    assert px.queue_candidate({"name": "Delta Foods", "careers_url": "https://delta.example.com.eg/jobs"}, "jobspy_egypt") == "seen_again"
    p = SourceProposal.objects.get()
    assert p.domain == "delta.example.com.eg" and p.region == "egypt" and p.country == "EG"
    assert px.queue_candidate({"name": "Acme", "careers_url": "https://jobs.lever.co/acme-corp"}, "common_crawl") == "created"
    lever = SourceProposal.objects.get(platform="lever")
    assert lever.slug == "acme-corp" and lever.board_url == "https://jobs.lever.co/acme-corp" and lever.domain == ""
    assert lever.dedupe_key == "lever:acme-corp"


def test_common_crawl_candidates_and_region_by_tld():
    out = px.queue_common_crawl([
        {"name": "Acme", "slug": "acme", "ats_platform": "greenhouse"},
        {"name": "Acme", "slug": "acme", "ats_platform": "greenhouse"},
        {"name": "Weird", "slug": "weird", "ats_platform": "unknownats"},
    ])
    # an unknown platform still names an employer: it is queued by name, never as a board
    assert out["created"] == 2 and out["seen_again"] == 1 and out["invalid"] == 0
    assert SourceProposal.objects.get(name="Weird").platform == ""
    p = SourceProposal.objects.get(name="Acme")
    assert (p.origin, p.platform, p.board_url) == ("common_crawl", "greenhouse", "https://boards.greenhouse.io/acme")
    assert px.region_for("common_crawl", "firm.sa") == ("gulf", "SA")
    assert px.region_for("common_crawl", "firm.eg") == ("egypt", "EG")
    assert px.region_for("common_crawl", "firm.de") == ("other", "")


def test_a_dismissed_employer_is_not_queued_again():
    px.queue_jobspy(JOBSPY_ROWS[:1], "jobspy_egypt")
    SourceProposal.objects.update(status="dismissed")
    out = px.queue_jobspy(JOBSPY_ROWS[:1], "jobspy_egypt")
    assert out["created"] == 0 and SourceProposal.objects.filter(status="open").count() == 0


def test_run_discovery_needs_the_switch_and_never_fetches_at_queue_time():
    with mock.patch("apps.scraper.regional.scrape_region_egypt", return_value=JOBSPY_ROWS) as eg, \
         mock.patch("apps.scraper.regional.scrape_region_gulf", return_value=[]) as gulf:
        assert px.run_discovery() == {"skipped": "feature_disabled"}
        eg.assert_not_called()
        _flag("scraper_discovery")
        with mock.patch("apps.core.safe_fetch.safe_fetch") as fetch, mock.patch("requests.get") as rg:
            out = px.run_discovery()
        fetch.assert_not_called()
        rg.assert_not_called()
    assert out["jobspy_egypt"]["created"] == 2 and out["jobspy_gulf"]["created"] == 0


def test_celery_task_and_beat_rows_exist():
    from apps.scraper import tasks
    from apps.scraper.management.commands.seed_beat_schedule import SCHEDULES
    from config.celery import app

    assert tasks.discover_source_proposals() == {"skipped": "feature_disabled"}
    assert "apps.scraper.tasks.discover_source_proposals" in {v["task"] for v in app.conf.beat_schedule.values()}
    assert any(t.endswith("discover_source_proposals") for _n, t, _c in SCHEDULES)


def test_common_crawl_convenience_function_queues_proposals_only():
    from apps.scraper.discovery import common_crawl as cc

    with mock.patch.object(cc.common_crawl_discovery, "discover_companies",
                           return_value=[{"name": "Acme", "slug": "acme", "ats_platform": "lever"}]):
        assert cc.discover_companies_from_common_crawl() == {"skipped": "feature_disabled"}
        _flag("scraper_discovery")
        out = cc.discover_companies_from_common_crawl()
    assert out["created"] == 1 and out["discovered"] == 1 and Source.objects.count() == 0


# ---- admin API ----

def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def admin():
    _flag("scraper_control_center")
    return User.objects.create_user(email="adm-prop@example.test", password=None, role="admin")


@pytest.fixture
def two():
    px.queue_jobspy(JOBSPY_ROWS[:3], "jobspy_egypt")
    px.queue_candidate({"name": "Gulf Co", "careers_url": "https://gulfco.example.ae/careers"}, "common_crawl")
    return list(SourceProposal.objects.order_by("name"))


def test_list_filters_by_region_origin_and_status(admin, two):
    c = _client(admin)
    assert len(c.get(BASE + "proposals/").json()["data"]["results"]) == 3
    eg = c.get(BASE + "proposals/?region=egypt").json()["data"]["results"]
    assert {r["name"] for r in eg} == {"Delta Foods", "Nile Tech"}
    assert [r["name"] for r in c.get(BASE + "proposals/?region=gulf").json()["data"]["results"]] == ["Gulf Co"]
    assert len(c.get(BASE + "proposals/?origin=common_crawl").json()["data"]["results"]) == 1
    assert c.get(BASE + "proposals/?status=dismissed").json()["data"]["results"] == []


def test_list_and_dismiss_need_the_switch_and_permission(admin, two):
    u = User.objects.create_user(email="v-prop@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    assert _client(u).get(BASE + "proposals/").status_code == 403
    assert _client(u).post(BASE + f"proposals/{two[0].uuid}/dismiss/", {"reason": "x"}, format="json").status_code == 403
    _flag("scraper_control_center", on=False)
    assert _client(admin).get(BASE + "proposals/").status_code == 403


def test_dismiss_needs_a_reason_is_audited_and_final(admin, two):
    url = BASE + f"proposals/{two[0].uuid}/dismiss/"
    assert _client(admin).post(url, {}, format="json").status_code == 400
    r = _client(admin).post(url, {"reason": "not hiring"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["status"] == "dismissed"
    ev = AuditEvent.objects.get(action="sources.proposal_dismiss")
    assert ev.reason == "not hiring" and ev.target == f"source_proposal:{two[0].uuid}"
    assert _client(admin).post(url, {"reason": "again"}, format="json").status_code == 409


def test_accept_through_the_wizard_links_the_source_and_audits(admin, two):
    prop = SourceProposal.objects.get(name="Gulf Co")
    body = {"url": "https://gulfco.example.ae/careers", "name": "Gulf Co", "compliance_note": "public page",
            "reason": "accept proposal", "proposal": str(prop.uuid)}
    with mock.patch("apps.scraper.compliance.check_robots", return_value=True):
        r = _client(admin).post(BASE + "sources/from-url/", body, format="json")
    assert r.status_code == 201
    prop.refresh_from_db()
    s = Source.objects.get(name="Gulf Co")
    assert prop.status == "accepted" and prop.source_id == s.pk and s.is_active is False  # never auto-activated
    assert AuditEvent.objects.filter(action="sources.proposal_accept", target=f"source_proposal:{prop.uuid}").exists()
    again = dict(body, url="https://gulfco.example.ae/jobs")
    with mock.patch("apps.scraper.compliance.check_robots", return_value=True):
        assert _client(admin).post(BASE + "sources/from-url/", again, format="json").status_code == 409
    assert Source.objects.filter(name="Gulf Co").count() == 1
