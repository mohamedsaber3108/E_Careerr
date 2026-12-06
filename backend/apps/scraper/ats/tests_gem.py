"""Tests for the Gem connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import gem as mod

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_gem.json")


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
        self.last_url = url
        return _Resp(self.payload)

    class RequestException(Exception):
        pass


def _install(payload=None):
    if payload is None:
        with open(_FIXTURE, encoding="utf-8") as fh:
            payload = json.load(fh)
    mod.requests = _FakeRequests(payload)
    return payload


def test_parses_fixture():
    _install()
    jobs = mod.fetch_gem_jobs("acme")
    assert [j["title"] for j in jobs] == ["Data Engineer", "Designer"]
    assert jobs[0]["ats_platform"] == "gem"
    assert jobs[0]["location"] == "Cairo, Egypt"
    assert jobs[0]["scraped_at"] == "2026-11-20T09:00:00Z"
    assert jobs[1]["scraped_at"] == "2026-11-25T09:00:00Z"
    assert [j["remote_type"] for j in jobs] == ["hybrid", "remote"]


def test_apply_url_is_per_vacancy():
    _install()
    jobs = mod.fetch_gem_jobs("acme")
    assert jobs[0]["direct_apply_url"] == "https://jobs.gem.com/acme/g1"
    assert jobs[1]["direct_apply_url"] == "https://jobs.gem.com/acme/g2"


def test_empty_and_malformed_do_not_crash():
    _install([])
    assert mod.fetch_gem_jobs("acme") == []
    for bad in ({"a": 1}, "x", "null", [None, 5, {"id": "1"}, {"title": "t"}]):
        _install(bad)
        assert mod.fetch_gem_jobs("acme") == []
    _install(ValueError("bad json"))
    assert mod.fetch_gem_jobs("acme") == []


def test_bad_slug_rejected():
    _install()
    assert mod.fetch_gem_jobs("evil.com/x") == []
