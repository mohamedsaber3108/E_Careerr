"""Personio feed parsing refuses DTDs and entities before parsing and caps the body size."""
import os

import pytest

from apps.scraper.ats import personio as ps

_DIR = os.path.dirname(__file__)


class _Resp:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


class _FakeRequests:
    def __init__(self, content):
        self.content = content

    def get(self, url, **kw):
        return _Resp(self.content)

    class RequestException(Exception):
        pass


def _read(name):
    with open(os.path.join(_DIR, name), "rb") as fh:
        return fh.read()


def _install(name):
    content = _read(name)
    ps.requests = _FakeRequests(content)
    return content


def test_billion_laughs_refused():
    _install("tests_fixtures_personio_billion_laughs.xml")
    assert ps.fetch_personio_jobs("evil") == []
    with pytest.raises(ps.UnsafeFeed):
        ps.parse_feed(_read("tests_fixtures_personio_billion_laughs.xml"))


def test_external_entity_refused():
    _install("tests_fixtures_personio_xxe.xml")
    assert ps.fetch_personio_jobs("evil") == []
    with pytest.raises(ps.UnsafeFeed):
        ps.parse_feed(_read("tests_fixtures_personio_xxe.xml"))


def test_declarations_refused_in_any_case_or_encoding():
    for body in (b"<!DOCTYPE a><a/>", b"<a><!ENTITY x 'y'></a>", b"<!doctype a><a/>",
                 "<!DOCTYPE a><a/>".encode("utf-16")):
        with pytest.raises(ps.UnsafeFeed):
            ps.parse_feed(body)


def test_oversized_feed_refused():
    with pytest.raises(ps.UnsafeFeed):
        ps.parse_feed(b"<a>" + b"x" * ps.MAX_FEED_BYTES + b"</a>")


def test_normal_feed_still_parses():
    content = _install("tests_fixtures_personio.xml")
    assert ps.parse_feed(content).tag == "workzag-jobs"
    assert len(ps.fetch_personio_jobs("f24")) == 2
