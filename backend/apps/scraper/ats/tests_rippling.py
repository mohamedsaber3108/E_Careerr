"""Tests for the Rippling ATS connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import rippling as rp

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_rippling.json")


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
    rp.requests = _FakeRequests(payload)
    return payload


def test_parses_fixture():
    _install()
    jobs = rp.fetch_rippling_jobs("acme")
    assert [j["title"] for j in jobs] == ["Data Analyst", "Account Executive"]
    assert jobs[0]["ats_platform"] == "rippling"
    assert jobs[0]["location"] == "Dubai, UAE"
    assert jobs[0]["ats_job_id"] == "aaaa1111-0000-4000-8000-000000000001"


def test_remote_flag_from_location():
    _install()
    jobs = rp.fetch_rippling_jobs("acme")
    assert jobs[0]["remote_type"] == "onsite"
    assert jobs[1]["remote_type"] == "remote"


def test_apply_url_is_per_vacancy():
    _install()
    jobs = rp.fetch_rippling_jobs("acme")
    assert jobs[0]["direct_apply_url"].endswith("/acme/jobs/aaaa1111-0000-4000-8000-000000000001")
    assert jobs[1]["direct_apply_url"] == (
        "https://ats.rippling.com/acme/jobs/aaaa1111-0000-4000-8000-000000000002"
    )
    assert len({j["direct_apply_url"] for j in jobs}) == len(jobs)


def test_empty_board():
    _install([])
    assert rp.fetch_rippling_jobs("acme") == []


def test_malformed_payloads_do_not_crash():
    for bad in ("null", {}, "x", [None, 5, {"uuid": "1"}, {"name": "n"}]):
        _install(bad)
        assert rp.fetch_rippling_jobs("acme") == []
    _install(ValueError("bad json"))
    assert rp.fetch_rippling_jobs("acme") == []


def test_bad_slug_rejected():
    _install()
    assert rp.fetch_rippling_jobs("../x") == []
