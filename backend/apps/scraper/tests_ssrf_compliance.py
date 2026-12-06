"""Scraping compliance: SSRF guard on every fetch path (no network; DNS and httpx are faked)."""
import socket
from unittest import mock

import pytest

from apps.core import safe_fetch as sf
from apps.core.safe_fetch import SSRFBlockedError

pytestmark = pytest.mark.django_db


def _gai(mapping):
    """getaddrinfo fake: host -> list of IP strings."""
    def fake(host, port=None, family=0, type=0, *a, **k):
        if host not in mapping:
            raise socket.gaierror("unknown")
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in mapping[host]]
    return fake


@pytest.mark.parametrize("ip", [
    "10.0.0.5", "172.16.3.4", "192.168.1.1", "127.0.0.1", "127.1.2.3", "169.254.169.254", "169.254.170.2",
    "100.100.100.200", "100.64.0.1", "0.0.0.0", "::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "fd00:ec2::254",
    "fe80::1", "224.0.0.1",
])
def test_internal_addresses_are_refused(ip):
    with pytest.raises(SSRFBlockedError):
        sf._check_ip(ip, "http://x.example/")


def test_public_addresses_pass():
    for ip in ("93.184.216.34", "8.8.8.8", "2606:4700:4700::1111"):
        sf._check_ip(ip, "http://x.example/")


def test_every_resolved_address_must_be_public():
    with mock.patch.object(sf.socket, "getaddrinfo", _gai({"mixed.example": ["93.184.216.34", "10.0.0.7"]})):
        with pytest.raises(SSRFBlockedError):
            sf._resolve_and_validate("mixed.example", "http://mixed.example/")
    with mock.patch.object(sf.socket, "getaddrinfo", _gai({"ok.example": ["93.184.216.34", "8.8.8.8"]})):
        assert sf._resolve_and_validate("ok.example", "http://ok.example/") == "93.184.216.34"


class _Resp:
    def __init__(self, status=200, location=""):
        self.status_code = status
        self.headers = {"location": location} if location else {}
        self.content = b"ok"


class _FakeClient:
    instances = []

    def __init__(self, *a, **k):
        self.calls = []
        _FakeClient.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def _do(self, url, headers=None, extensions=None, follow_redirects=False):
        self.calls.append((url, dict(headers or {}), dict(extensions or {})))
        return _FakeClient.script.pop(0)

    head = get = _do


def _run(script, mapping, url, **kw):
    _FakeClient.instances, _FakeClient.script = [], list(script)
    with mock.patch.object(sf.socket, "getaddrinfo", _gai(mapping)), mock.patch.object(sf.httpx, "Client", _FakeClient):
        return sf.safe_fetch(url, **kw)


def test_redirect_to_an_internal_host_is_blocked_after_the_first_hop():
    with pytest.raises(SSRFBlockedError):
        _run([_Resp(302, "https://metadata.example/latest")],
             {"jobs.example": ["93.184.216.34"], "metadata.example": ["169.254.169.254"]}, "https://jobs.example/a")


def test_redirect_to_loopback_ip_literal_is_blocked():
    with pytest.raises(SSRFBlockedError):
        _run([_Resp(301, "http://127.0.0.1:8000/admin")], {"jobs.example": ["93.184.216.34"]},
             "http://jobs.example/a", allow_http=True)


def test_connection_is_pinned_to_the_validated_ip_with_sni_and_there_is_no_unpinned_retry():
    res = _run([_Resp(200)], {"jobs.example": ["93.184.216.34"]}, "https://jobs.example/a", method="GET")
    assert res.status_code == 200
    (client,) = _FakeClient.instances
    url, headers, ext = client.calls[0]
    assert url.startswith("https://93.184.216.34:443/") and headers["Host"] == "jobs.example"
    assert ext == {"sni_hostname": "jobs.example"}


def test_a_connect_failure_returns_an_error_and_never_retries_by_host_name():
    class Boom(_FakeClient):
        def _do(self, *a, **k):
            self.calls.append(a)
            raise sf.httpx.ConnectError("tls mismatch")
        head = get = _do

    _FakeClient.instances = []
    with mock.patch.object(sf.socket, "getaddrinfo", _gai({"jobs.example": ["93.184.216.34"]})), \
         mock.patch.object(sf.httpx, "Client", Boom):
        res = sf.safe_fetch("https://jobs.example/a", method="GET")
    assert res.status_code == 0 and "failed" in res.error.lower()
    assert all(c[0][0].startswith("https://93.184.216.34") for c in (i.calls for i in _FakeClient.instances) if c)


def test_user_agent_is_honest():
    assert "E-CareerBot" in sf.USER_AGENT and "Mozilla" in sf.USER_AGENT and "+https://" in sf.USER_AGENT


# ---- verification stages ----

def test_redirect_resolver_refuses_internal_targets():
    from apps.verification.stages.redirect_resolver import RedirectResolverStage

    with mock.patch.object(sf.socket, "getaddrinfo", _gai({"intranet.example": ["10.1.2.3"]})):
        r = RedirectResolverStage().run("http://intranet.example/job/1")
    assert r.final_url == "" and r.error.startswith("SSRF blocked")


def test_posting_presence_refuses_internal_targets_and_redirects_into_them():
    from apps.verification.stages.posting_presence import PostingPresenceStage

    with mock.patch.object(sf.socket, "getaddrinfo", _gai({"intranet.example": ["127.0.0.1"]})):
        out = PostingPresenceStage().run("http://intranet.example/job/1", "Engineer")
    assert out.reason.startswith("ssrf_blocked")
    _FakeClient.instances, _FakeClient.script = [], [_Resp(302, "http://meta.example/")]
    with mock.patch.object(sf.socket, "getaddrinfo", _gai({"jobs.example": ["93.184.216.34"], "meta.example": ["169.254.169.254"]})), \
         mock.patch.object(sf.httpx, "Client", _FakeClient):
        out = PostingPresenceStage().run("http://jobs.example/job/1", "Engineer")
    assert out.reason.startswith("ssrf_blocked")


def test_domain_verifier_tls_check_never_connects_to_an_internal_address():
    from apps.verification.stages.domain_verifier import DomainVerifierStage

    with mock.patch.object(sf.socket, "getaddrinfo", _gai({"intranet.example": ["10.1.2.3"]})), \
         mock.patch("socket.create_connection") as conn:
        assert DomainVerifierStage()._check_ssl("intranet.example") is False
    conn.assert_not_called()


# ---- connectors and discovery ----

@pytest.mark.parametrize("slug", ["evil.com/x", "a@evil.com", "evil.com#", "a b", "x?y=1", "..", ""])
def test_connectors_refuse_slugs_that_could_change_the_host(slug):
    from apps.scraper.ats import ashby, breezy, greenhouse, lever, recruitee

    for mod, fn in ((greenhouse, "fetch_greenhouse_jobs"), (lever, "fetch_lever_jobs"), (ashby, "fetch_ashby_jobs"),
                    (breezy, "fetch_breezy_jobs"), (recruitee, "fetch_recruitee_jobs")):
        with mock.patch.object(mod, "requests") as req:
            assert getattr(mod, fn)(slug) == []
            req.get.assert_not_called()


def test_a_normal_slug_still_reaches_the_connector():
    from apps.scraper.ats import greenhouse

    class R:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            return {"jobs": []}
    with mock.patch.object(greenhouse.requests, "get", return_value=R()) as g:
        assert greenhouse.fetch_greenhouse_jobs("stripe") == []
        g.assert_called()


def test_discovery_does_not_probe_a_hostile_slug():
    from apps.scraper.pipeline.source_discovery import discover_ats

    fetch = mock.Mock(return_value=(200, {}))
    res = discover_ats("evil.com/x", fetcher=fetch)
    assert res.healthy is False
    fetch.assert_not_called()


def test_discovery_fetcher_is_ssrf_guarded_and_returns_json():
    from apps.scraper.pipeline.source_discovery import safe_json_fetcher

    class Res:
        status_code = 200
        content = b'{"jobs": [1]}'
    with mock.patch("apps.core.safe_fetch.safe_fetch", return_value=Res()) as f, \
         mock.patch("apps.scraper.politeness.wait_for_url_host") as wait:
        assert safe_json_fetcher("https://api.example/x") == (200, {"jobs": [1]})
    f.assert_called_once()
    wait.assert_called_once()
    with mock.patch("apps.core.safe_fetch.safe_fetch", side_effect=SSRFBlockedError("u", "private")):
        assert safe_json_fetcher("https://api.example/x") == (0, None)


def test_careers_page_fetch_needs_robots_and_uses_safe_fetch():
    from apps.jobs.models import Source
    from apps.scraper import tasks

    class Res:
        status_code, final_url, content = 200, "https://acme.example/careers", b"<html>x</html>"
        is_live = True
    s = Source(name="A", slug="a", url="https://acme.example/careers", robots_allowed=False)
    with pytest.raises(ValueError):
        tasks._fetch_careers_page(s)
    s.robots_allowed = True
    with mock.patch("apps.core.safe_fetch.safe_fetch", return_value=Res()) as f, \
         mock.patch("apps.scraper.politeness.wait_for_url_host") as wait:
        text, final = tasks._fetch_careers_page(s)
    assert text == "<html>x</html>" and final == "https://acme.example/careers"
    f.assert_called_once()
    wait.assert_called_once()
