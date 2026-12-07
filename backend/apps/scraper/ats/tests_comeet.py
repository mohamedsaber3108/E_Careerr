"""Tests for the Comeet connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import comeet as mod

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_comeet.json")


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
        self.calls = []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return _Resp(self.payload)

    class RequestException(Exception):
        pass


def _install(payload=None):
    if payload is None:
        with open(_FIXTURE, encoding="utf-8") as fh:
            payload = json.load(fh)
    mod.requests = _FakeRequests(payload)
    return mod.requests


SLUG = "12.345:ABCDEF1234567890"


def test_parses_fixture_and_skips_positions_without_own_link():
    _install()
    jobs = mod.fetch_comeet_jobs(SLUG)
    assert [j["title"] for j in jobs] == ["Data Analyst", "Support Lead"]
    assert jobs[0]["ats_platform"] == "comeet" and jobs[0]["location"] == "Cairo, Egypt"
    assert jobs[0]["scraped_at"] == "2026-11-20T09:00:00Z"
    assert [j["remote_type"] for j in jobs] == ["onsite", "remote"]
    assert jobs[1]["location"] == "Remote, EG"


def test_apply_url_is_per_vacancy():
    _install()
    jobs = mod.fetch_comeet_jobs(SLUG)
    assert jobs[0]["direct_apply_url"] == "https://www.acme.example/careers/o/A1.B2"
    assert jobs[1]["direct_apply_url"].endswith("/support-lead/C3.D4")
    assert len({j["direct_apply_url"] for j in jobs}) == len(jobs)


def test_token_sent_as_param_not_in_url():
    fake = _install()
    mod.fetch_comeet_jobs(SLUG)
    url, kw = fake.calls[0]
    assert "ABCDEF1234567890" not in url and kw["params"]["token"] == "ABCDEF1234567890"
    assert "/company/12.345/positions" in url


def test_malformed_payloads_and_bad_slugs():
    for bad in ({"a": 1}, "x", "null", [None, 5, {"uid": "1"}, {"name": "t"}]):
        _install(bad)
        assert mod.fetch_comeet_jobs(SLUG) == []
    _install(ValueError("bad json"))
    assert mod.fetch_comeet_jobs(SLUG) == []
    _install()
    for slug in ("", "no-token", "a/b:ABCDEF1234567890", "12.345:short"):
        assert mod.fetch_comeet_jobs(slug) == []
