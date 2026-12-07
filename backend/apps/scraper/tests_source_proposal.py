"""'Add source from a careers URL' wizard: propose (no writes) and create paused. Fetch is always mocked."""
import json
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.core.safe_fetch import SafeFetchResult, SSRFBlockedError
from apps.jobs.models import Source
from apps.scraper import source_proposal as sp

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/sources/"
PAGE = "https://acme.example.com/careers"

JOBS = [{"title": f"Job {i}", "location": "Cairo", "direct_apply_url": f"https://jobs.lever.co/acme/{i}"}
        for i in range(8)]
LD = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Analyst", "description": "d",
      "datePosted": "2026-12-01", "hiringOrganization": {"@type": "Organization", "name": "Acme"},
      "jobLocation": {"@type": "Place", "address": {"addressLocality": "Cairo", "addressCountry": "EG"}},
      "url": "https://acme.example.com/careers/analyst"}


def _res(html, status=200, final=PAGE):
    return SafeFetchResult(url=PAGE, final_url=final, status_code=status, headers={}, content=html.encode())


def _propose(html, **kw):
    return sp.propose(PAGE, fetch=lambda *a, **k: _res(html, **kw), robots=lambda s, save=False: True,
                      connector=lambda p, s: JOBS)


def test_detects_ats_from_page_link_and_previews_five_jobs():
    out = _propose('<a href="https://jobs.lever.co/acme-corp">Open roles</a>')
    assert (out["platform"], out["slug"], out["found_in"]) == ("lever", "acme-corp", "page_link")
    assert out["board_url"] == "https://jobs.lever.co/acme-corp"
    assert out["source_kind"] == "ats_board" and len(out["preview"]) == 5 and out["preview_total"] == 8


def test_detects_ats_from_the_url_itself_and_subdomain_boards():
    r = sp.propose("https://acme.recruitee.com/", fetch=lambda *a, **k: _res("", final="https://acme.recruitee.com/"),
                   robots=lambda s, save=False: True, connector=lambda p, s: [])
    assert (r["platform"], r["slug"], r["board_url"]) == ("recruitee", "acme", "https://acme.recruitee.com")


def test_falls_back_to_jsonld_preview():
    html = f'<script type="application/ld+json">{json.dumps(LD)}</script>'
    out = _propose(html)
    assert out["platform"] == "" and out["source_kind"] == "careers_page"
    assert out["jsonld_postings"] == 1 and out["preview"][0]["title"] == "Analyst"


def test_aggregator_host_refused_before_any_request():
    fetch = mock.Mock()
    for u in ("https://www.linkedin.com/jobs/view/1", "https://www.indeed.com/q-jobs.html"):
        with pytest.raises(sp.ProposalError) as e:
            sp.propose(u, fetch=fetch, robots=lambda s, save=False: True)
        assert e.value.code == "aggregator_host"
    fetch.assert_not_called()


def test_robots_disallow_ssrf_and_unreachable_are_refused():
    with pytest.raises(sp.ProposalError) as e:
        sp.propose(PAGE, fetch=mock.Mock(), robots=lambda s, save=False: False)
    assert e.value.code == "robots_disallowed"

    def blocked(*a, **k):
        raise SSRFBlockedError(PAGE, "private address")
    with pytest.raises(sp.ProposalError) as e:
        sp.propose(PAGE, fetch=blocked, robots=lambda s, save=False: True)
    assert e.value.code == "blocked_target"
    with pytest.raises(sp.ProposalError) as e:
        sp.propose(PAGE, fetch=lambda *a, **k: _res("", status=404), robots=lambda s, save=False: True)
    assert e.value.code == "unreachable"
    with pytest.raises(sp.ProposalError) as e:
        sp.propose("ftp://x.example.com", fetch=mock.Mock())
    assert e.value.code == "bad_url"


def test_connector_failure_gives_empty_preview_not_an_error():
    def boom(p, s):
        raise RuntimeError("down")
    out = sp.propose(PAGE, fetch=lambda *a, **k: _res('<a href="https://jobs.lever.co/acme">x</a>'),
                     robots=lambda s, save=False: True, connector=boom)
    assert out["platform"] == "lever" and out["preview"] == []


# ---- API ----

def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def admin():
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})
    return User.objects.create_user(email="adm-wiz@example.test", password=None, role="admin")


def test_flag_off_and_permission(admin):
    FeatureFlag.objects.filter(key="scraper_control_center").update(is_enabled=False)
    assert _client(admin).post(BASE + "propose/", {"url": PAGE}, format="json").status_code == 403
    FeatureFlag.objects.filter(key="scraper_control_center").update(is_enabled=True)
    u = User.objects.create_user(email="viewer-wiz@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    assert _client(u).post(BASE + "propose/", {"url": PAGE}, format="json").status_code == 403


def test_propose_endpoint_writes_nothing_and_maps_errors(admin):
    with mock.patch("apps.scraper.source_proposal.safe_fetch", return_value=_res('<a href="https://jobs.lever.co/acme">x</a>')), \
         mock.patch("apps.scraper.source_proposal.compliance.check_robots", return_value=True), \
         mock.patch("apps.scraper.tasks._dispatch_structured_ats", return_value=JOBS):
        r = _client(admin).post(BASE + "propose/", {"url": PAGE}, format="json")
    assert r.status_code == 200 and r.json()["data"]["slug"] == "acme" and len(r.json()["data"]["preview"]) == 5
    assert Source.objects.count() == 0
    bad = _client(admin).post(BASE + "propose/", {"url": "https://www.linkedin.com/jobs/1"}, format="json")
    assert bad.status_code == 400 and bad.json()["errors"] is not None or bad.status_code == 400


BODY = {"url": PAGE, "name": "Acme Careers", "platform": "lever", "slug": "acme",
        "compliance_note": "Public board, robots allow it.", "reason": "new customer source"}


def test_create_paused_audited_with_server_built_board_url(admin):
    with mock.patch("apps.scraper.compliance.check_robots", return_value=True) as robots:
        r = _client(admin).post(BASE + "from-url/", {**BODY, "board_url": "https://evil.example.com/x"}, format="json")
    assert r.status_code == 201
    s = Source.objects.get(name="Acme Careers")
    assert s.is_active is False and s.url == "https://jobs.lever.co/acme" and s.source_kind == "ats_board"
    assert s.ats_platform == "lever" and s.compliance_note.startswith("Public board")
    robots.assert_called_once()
    assert AuditEvent.objects.filter(action="sources.create_from_url").exists()


def test_create_requires_note_reason_and_rejects_aggregator_and_duplicates(admin):
    c = _client(admin)
    assert c.post(BASE + "from-url/", {**BODY, "compliance_note": " "}, format="json").status_code == 400
    assert c.post(BASE + "from-url/", {**BODY, "reason": ""}, format="json").status_code == 400
    assert c.post(BASE + "from-url/", {**BODY, "url": "https://www.indeed.com/x"}, format="json").status_code == 400
    assert c.post(BASE + "from-url/", {**BODY, "platform": "nope"}, format="json").status_code == 400
    assert c.post(BASE + "from-url/", {**BODY, "slug": "a/b"}, format="json").status_code == 400
    assert Source.objects.count() == 0
    with mock.patch("apps.scraper.compliance.check_robots", return_value=True):
        assert c.post(BASE + "from-url/", BODY, format="json").status_code == 201
        assert c.post(BASE + "from-url/", BODY, format="json").status_code == 409


def test_connector_receives_the_validated_platform_slug_not_the_name(admin):
    from apps.scraper.orchestrator import ScraperOrchestrator

    with mock.patch("apps.scraper.compliance.check_robots", return_value=True):
        assert _client(admin).post(BASE + "from-url/", BODY, format="json").status_code == 201
    s = Source.objects.get(name="Acme Careers")
    assert s.slug == "acme-lever"
    with mock.patch("apps.scraper.ats.lever.fetch_lever_jobs", return_value=[]) as fetch:
        ScraperOrchestrator().scrape_source_fetch_only(s)
    fetch.assert_called_once_with("acme")


def test_robots_request_runs_outside_the_transaction_and_its_result_is_stored(admin):
    from django.db import connection

    depth = []

    def robots(probe, save=True):
        depth.append(len(connection.savepoint_ids))
        return False

    before = len(connection.savepoint_ids)
    with mock.patch("apps.scraper.compliance.check_robots", side_effect=robots):
        assert _client(admin).post(BASE + "from-url/", BODY, format="json").status_code == 201
    assert depth == [before]
    s = Source.objects.get(name="Acme Careers")
    assert s.robots_allowed is False and s.robots_checked_at is not None


def test_non_uuid_proposal_is_a_400_not_a_500(admin):
    with mock.patch("apps.scraper.compliance.check_robots", return_value=True):
        r = _client(admin).post(BASE + "from-url/", {**BODY, "proposal": "not-a-uuid"}, format="json")
    assert r.status_code == 400 and Source.objects.count() == 0


def test_careers_page_without_ats_creates_a_page_source(admin):
    body = {k: v for k, v in BODY.items() if k not in ("platform", "slug")}
    with mock.patch("apps.scraper.compliance.check_robots", return_value=True):
        r = _client(admin).post(BASE + "from-url/", body, format="json")
    assert r.status_code == 201
    s = Source.objects.get()
    assert s.source_kind == "careers_page" and s.url == PAGE and s.is_active is False
