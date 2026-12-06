"""Tests for the JobScore connector (fixture shape unconfirmed live)."""
import json
import os

from apps.scraper.ats import jobscore as mod

_FIXTURE = os.path.join(os.path.dirname(__file__), "tests_fixtures_jobscore.json")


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


def test_parses_fixture_and_skips_jobs_without_url():
    _install()
    jobs = mod.fetch_jobscore_jobs("acme")
    assert [j["title"] for j in jobs] == ["Accountant", "Remote Writer"]
    assert jobs[0]["ats_platform"] == "jobscore" and jobs[0]["location"] == "Giza, Egypt"
    assert jobs[0]["scraped_at"] == "2026-11-18T08:00:00Z" and jobs[1]["scraped_at"] == "2026-11-26T08:00:00Z"
    assert [j["remote_type"] for j in jobs] == ["onsite", "remote"]


def test_apply_url_is_per_vacancy():
    _install()
    jobs = mod.fetch_jobscore_jobs("acme")
    assert jobs[0]["direct_apply_url"].endswith("/accountant-js1")
    assert jobs[1]["direct_apply_url"].endswith("/writer-js2")
    assert jobs[1]["ats_job_id"] == jobs[1]["direct_apply_url"]  # no id in feed: the vacancy URL identifies it


def test_list_shape_accepted():
    _install([{"id": "1", "title": "T", "url": "https://careers.jobscore.com/careers/acme/jobs/t-1"}])
    assert len(mod.fetch_jobscore_jobs("acme")) == 1


def test_malformed_payloads_and_bad_slug():
    for bad in ({"jobs": "x"}, "x", "null", {"jobs": [None, 5, {"id": "1"}, {"title": "t"}]}):
        _install(bad)
        assert mod.fetch_jobscore_jobs("acme") == []
    _install(ValueError("bad json"))
    assert mod.fetch_jobscore_jobs("acme") == []
    _install()
    assert mod.fetch_jobscore_jobs("evil.com/x") == []
