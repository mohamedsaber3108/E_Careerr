"""Employer resolver tests: mocked page fetch and mocked connectors, no network."""
from unittest import mock

import pytest

from apps.scraper.pipeline import employer_resolver as er

pytestmark = pytest.mark.django_db

AGG = "https://www.linkedin.com/jobs/view/123"


class FakeJob:
    def __init__(self):
        self.direct_apply_url = ""
        self.apply_url_verified = False
        self.quality_state = "needs_verification"
        self.legitimacy_flags = []
        self.field_provenance = {}
        self.saved = None

    def save(self, update_fields=None):
        self.saved = update_fields


class FakeBoard:
    def __init__(self, jobs):
        self.jobs = jobs

    def fetch_jobs(self):
        return self.jobs


def query(**kw):
    base = dict(title="Senior Backend Engineer", company_name="Acme Corp", location="Cairo, Egypt",
                aggregator_url=AGG, company_id="c1")
    base.update(kw)
    return er.ResolverQuery(**base)


@pytest.fixture(autouse=True)
def enabled(settings):
    settings.SCRAPER_EMPLOYER_RESOLVER_ENABLED = True


def test_outbound_ats_link_found_high_confidence():
    page = '<a href="https://www.linkedin.com/safety/go?url=https%3A%2F%2Fboards.greenhouse.io%2Facmecorp%2Fjobs%2F42">Apply</a>'
    with mock.patch.object(er, "_known_boards", return_value=[]):
        res = er.resolve_employer_link(query(), fetch=lambda u: page)
    assert res.url == "https://boards.greenhouse.io/acmecorp/jobs/42"
    assert res.method == "outbound_link" and res.accepted


def test_ats_board_match_resolved():
    board = FakeBoard([
        {"title": "Marketing Lead", "location": "Cairo", "direct_apply_url": "https://jobs.lever.co/acme/1"},
        {"title": "Senior Backend Engineer", "location": "Cairo", "direct_apply_url": "https://jobs.lever.co/acme/2"},
    ])
    with mock.patch.object(er, "_known_boards", return_value=[("lever", "acme")]):
        res = er.resolve_employer_link(query(), fetch=lambda u: "", connector_factory=lambda p, s: board)
    assert res.url == "https://jobs.lever.co/acme/2"
    assert res.method == "ats_board" and res.accepted


def test_weak_match_is_held_and_not_published():
    board = FakeBoard([{"title": "Backend Developer Intern", "location": "Berlin",
                        "direct_apply_url": "https://jobs.lever.co/acme/9"}])
    job = FakeJob()
    with mock.patch.object(er, "_known_boards", return_value=[("lever", "acme")]):
        res = er.resolve_employer_link(query(), fetch=lambda u: "", connector_factory=lambda p, s: board)
    assert not res.accepted
    assert er.apply_resolution(job, res) == "held"
    assert job.direct_apply_url == ""
    assert er.HELD_FLAG in job.legitimacy_flags
    assert job.quality_state == "needs_verification"


def test_accepted_result_sets_unverified_candidate():
    page = '<a href="https://boards.greenhouse.io/acmecorp/jobs/42">Apply</a>'
    job = FakeJob()
    with mock.patch.object(er, "_known_boards", return_value=[]):
        res = er.resolve_employer_link(query(), fetch=lambda u: page)
    assert er.apply_resolution(job, res) == "resolved"
    assert job.direct_apply_url.startswith("https://boards.greenhouse.io/")
    assert job.apply_url_verified is False


def test_aggregator_url_never_stored():
    job = FakeJob()
    for url in ("https://www.linkedin.com/jobs/view/1", "https://apply.indeed.com/x", "https://bayt.com/j/1"):
        out = er.apply_resolution(job, er.ResolverResult(url=url, confidence=0.99, method="x"))
        assert out == "noop"
    assert job.direct_apply_url == "" and job.saved is None
    # aggregator links on the page are never picked as candidates
    page = '<a href="https://www.indeed.com/viewjob?jk=1">x</a> <a href="https://www.glassdoor.com/job/1">y</a>'
    with mock.patch.object(er, "_known_boards", return_value=[]):
        assert er.resolve_employer_link(query(), fetch=lambda u: page).url == ""


def test_disabled_is_noop(settings):
    settings.SCRAPER_EMPLOYER_RESOLVER_ENABLED = False
    fetch = mock.Mock(return_value="x")
    res = er.resolve_employer_link(query(), fetch=fetch)
    assert res.method == "disabled" and not res.url
    fetch.assert_not_called()
    job = FakeJob()
    assert er.apply_resolution(job, er.ResolverResult(url="https://jobs.lever.co/a/1", confidence=1.0)) == "noop"
    assert job.direct_apply_url == ""
