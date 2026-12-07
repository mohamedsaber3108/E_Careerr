"""Spec 09 task 2: error tracking is off without SENTRY_DSN and scrubs PII."""

import sys

from apps.core import error_tracking as et


def test_off_when_dsn_unset(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.setitem(et._state, "initialised", False)
    monkeypatch.delitem(sys.modules, "sentry_sdk", raising=False)
    assert et.init_error_tracking() is False
    assert "sentry_sdk" not in sys.modules  # SDK not even imported: no network possible


def test_off_when_dsn_blank(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "   ")
    assert et.init_error_tracking() is False


def test_rates_fall_back_on_bad_values(monkeypatch):
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "abc")
    assert et._rate("SENTRY_TRACES_SAMPLE_RATE", 0.0) == 0.0
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "7")
    assert et._rate("SENTRY_TRACES_SAMPLE_RATE", 0.0) == 0.0
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "0.25")
    assert et._rate("SENTRY_TRACES_SAMPLE_RATE", 0.0) == 0.25
    monkeypatch.delenv("SENTRY_TRACES_SAMPLE_RATE")
    assert et._rate("SENTRY_TRACES_SAMPLE_RATE", 0.0) == 0.0


def test_scrub_removes_pii():
    event = {
        "request": {
            "url": "https://x.test/api?email=ann@example.com",
            "data": {"cv_text": "my CV"},
            "cookies": {"sessionid": "abc"},
            "query_string": "token=zzz",
            "headers": {"Authorization": "Bearer abcdefghijkl", "Cookie": "a=b", "Accept": "json"},
        },
        "user": {"id": 5, "email": "ann@example.com", "ip_address": "1.2.3.4"},
        "extra": {"cv_text": "Ann's CV", "count": 3, "note": "mail bob@example.com now"},
        "exception": {"values": [{"type": "ValueError", "value": "bad Bearer abcdefghijkl for ann@example.com"}]},
    }
    out = et.scrub_event(event)
    blob = str(out)
    assert "ann@example.com" not in blob and "bob@example.com" not in blob
    assert "abcdefghijkl" not in blob and "Ann's CV" not in blob and "my CV" not in blob
    assert "data" not in out["request"] and "cookies" not in out["request"]
    assert out["request"]["headers"]["Authorization"] == et.REDACTED
    assert out["request"]["headers"]["Cookie"] == et.REDACTED
    assert out["request"]["headers"]["Accept"] == "json"
    assert out["user"] == {"id": 5}
    assert out["extra"]["count"] == 3
    assert out["exception"]["values"][0]["type"] == "ValueError"


def test_scrub_drops_event_on_internal_error():
    class Boom(dict):
        def get(self, *a, **k):
            raise RuntimeError("x")

    assert et.scrub_event(Boom()) is None
