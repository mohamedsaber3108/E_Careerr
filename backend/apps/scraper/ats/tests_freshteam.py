"""Tests for the Freshteam ATS connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import freshteam as ft

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_freshteam.json")


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _FakeRequests:
    def __init__(self, payload):
        self.payload = payload

    def get(self, url, **kw):
        return _Resp(self.payload)

    class RequestException(Exception):
        pass


def _install(payload=None):
    if payload is None:
        with open(_FIXTURE, encoding="utf-8") as fh:
            payload = json.load(fh)
    ft.requests = _FakeRequests(payload)
    return payload


def test_parses_fixture_and_drops_off_host_link():
    _install()
    jobs = ft.fetch_freshteam_jobs("acme")
    assert [j["title"] for j in jobs] == ["Backend Engineer", "Support Specialist"]
    assert jobs[0]["ats_platform"] == "freshteam"
    assert jobs[0]["location"] == "Cairo, Cairo, Egypt"
    assert jobs[0]["ats_job_id"] == "9001"


def test_remote_flag():
    _install()
    jobs = ft.fetch_freshteam_jobs("acme")
    assert jobs[0]["remote_type"] == "onsite"
    assert jobs[1]["remote_type"] == "remote"


def test_apply_url_is_per_vacancy_on_ats_host():
    _install()
    jobs = ft.fetch_freshteam_jobs("acme")
    assert jobs[0]["direct_apply_url"] == "https://acme.freshteam.com/jobs/AbC123/backend-engineer"
    assert len({j["direct_apply_url"] for j in jobs}) == len(jobs)
    assert all(".freshteam.com/" in j["direct_apply_url"] for j in jobs)


def test_empty_board():
    _install([])
    assert ft.fetch_freshteam_jobs("acme") == []


def test_malformed_payloads_do_not_crash():
    for bad in ("null", {}, "x", [None, 5, {"id": 1}, {"title": "n"}]):
        _install(bad)
        assert ft.fetch_freshteam_jobs("acme") == []
    _install(ValueError("bad json"))
    assert ft.fetch_freshteam_jobs("acme") == []


def test_bad_slug_rejected():
    _install()
    assert ft.fetch_freshteam_jobs("../x") == []
    assert ft.fetch_freshteam_jobs("a.b") == []
