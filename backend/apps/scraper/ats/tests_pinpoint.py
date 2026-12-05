"""Tests for the Pinpoint connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import pinpoint as pp

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_pinpoint.json")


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
    pp.requests = _FakeRequests(payload)
    return payload


def test_parses_fixture():
    _install()
    jobs = pp.fetch_pinpoint_jobs("acme")
    assert [j["title"] for j in jobs] == ["Backend Engineer", "Support Specialist"]
    assert jobs[0]["ats_platform"] == "pinpoint"
    assert jobs[0]["location"] == "Cairo, Egypt"
    assert jobs[0]["scraped_at"] == "2026-11-20T09:00:00Z"
    assert jobs[1]["scraped_at"] == "2026-11-25T09:00:00Z"


def test_remote_flag():
    _install()
    jobs = pp.fetch_pinpoint_jobs("acme")
    assert jobs[0]["remote_type"] == "hybrid"
    assert jobs[1]["remote_type"] == "remote"


def test_apply_url_is_per_vacancy():
    _install()
    jobs = pp.fetch_pinpoint_jobs("acme")
    assert jobs[0]["direct_apply_url"] == "https://acme.pinpointhq.com/en/postings/1001"
    # url missing in payload -> built from id on the ATS host
    assert jobs[1]["direct_apply_url"] == "https://acme.pinpointhq.com/en/postings/1002"
    assert len({j["direct_apply_url"] for j in jobs}) == len(jobs)


def test_empty_board():
    _install({"data": []})
    assert pp.fetch_pinpoint_jobs("acme") == []


def test_malformed_payloads_do_not_crash():
    for bad in ("null", [], "x", {"data": "x"}, {"data": [None, 5, {"id": "1"}, {"title": "t"}]}):
        _install(bad)
        assert pp.fetch_pinpoint_jobs("acme") == []
    _install(ValueError("bad json"))
    assert pp.fetch_pinpoint_jobs("acme") == []


def test_bad_slug_rejected():
    _install()
    assert pp.fetch_pinpoint_jobs("evil.com/x") == []
