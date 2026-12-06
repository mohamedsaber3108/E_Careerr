"""Tests for the Manatal careers-page connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import manatal as mt

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_manatal.json")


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
    mt.requests = _FakeRequests(payload)
    return payload


def test_parses_fixture_and_skips_job_without_hash():
    _install()
    jobs = mt.fetch_manatal_jobs("acme")
    assert [j["title"] for j in jobs] == ["Product Designer", "Customer Success Lead"]
    assert jobs[0]["ats_platform"] == "manatal"
    assert jobs[0]["location"] == "Cairo, Egypt"
    assert jobs[0]["ats_job_id"] == "5001"


def test_remote_flag():
    _install()
    jobs = mt.fetch_manatal_jobs("acme")
    assert jobs[0]["remote_type"] == "onsite"
    assert jobs[1]["remote_type"] == "remote"


def test_apply_url_is_per_vacancy():
    _install()
    jobs = mt.fetch_manatal_jobs("acme")
    assert jobs[0]["direct_apply_url"] == "https://www.careers-page.com/acme/job/a1b2c3d4"
    assert len({j["direct_apply_url"] for j in jobs}) == len(jobs)


def test_empty_board():
    _install({"count": 0, "next": None, "results": []})
    assert mt.fetch_manatal_jobs("acme") == []


def test_malformed_payloads_do_not_crash():
    for bad in ("null", [], "x", {"results": "no"}, {"results": [None, 5, {"id": 1}]}):
        _install(bad)
        assert mt.fetch_manatal_jobs("acme") == []
    _install(ValueError("bad json"))
    assert mt.fetch_manatal_jobs("acme") == []


def test_bad_slug_rejected():
    _install()
    assert mt.fetch_manatal_jobs("../x") == []
