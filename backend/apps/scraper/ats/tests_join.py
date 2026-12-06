"""Tests for the JOIN ATS connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import join as jn

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_join.json")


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
    jn.requests = _FakeRequests(payload)
    return payload


def test_parses_fixture_and_skips_job_without_param():
    _install()
    jobs = jn.fetch_join_jobs("acme")
    assert [j["title"] for j in jobs] == ["QA Engineer", "DevOps Engineer"]
    assert jobs[0]["ats_platform"] == "join"
    assert jobs[0]["location"] == "Alexandria, Egypt"
    assert jobs[0]["ats_job_id"] == "7001"


def test_remote_flag():
    _install()
    jobs = jn.fetch_join_jobs("acme")
    assert jobs[0]["remote_type"] == "onsite"
    assert jobs[1]["remote_type"] == "remote"


def test_apply_url_is_per_vacancy():
    _install()
    jobs = jn.fetch_join_jobs("acme")
    assert jobs[0]["direct_apply_url"] == "https://join.com/companies/acme/7001-qa-engineer"
    assert len({j["direct_apply_url"] for j in jobs}) == len(jobs)


def test_empty_board():
    _install({"items": []})
    assert jn.fetch_join_jobs("acme") == []


def test_malformed_payloads_do_not_crash():
    for bad in ("null", [], "x", {"items": "no"}, {"items": [None, 5, {"id": 1}]}):
        _install(bad)
        assert jn.fetch_join_jobs("acme") == []
    _install(ValueError("bad json"))
    assert jn.fetch_join_jobs("acme") == []


def test_bad_slug_rejected():
    _install()
    assert jn.fetch_join_jobs("../x") == []
