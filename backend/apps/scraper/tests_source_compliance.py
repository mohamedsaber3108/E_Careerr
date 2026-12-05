import pytest
from django.urls import reverse

from apps.core.safe_fetch import SafeFetchResult
from apps.jobs.models import Source
from apps.scraper import compliance

pytestmark = pytest.mark.django_db

ALLOW = b"User-agent: *\nDisallow: /private/\n"
DENY = b"User-agent: *\nDisallow: /\n"


def _fetch(body, status=200):
    def fake(url, **kw):
        assert kw.get("timeout")
        return SafeFetchResult(url=url, final_url=url, status_code=status, headers={}, content=body)
    return fake


def _src(slug="s1", note="ToS permits", active=False, **kw):
    return Source.objects.create(
        name=slug, slug=slug, url="https://example.com/jobs", compliance_note=note,
        is_active=active, **kw)


def _start(client, src):
    url = reverse("source-control", kwargs={"source_uuid": src.uuid})
    return client.post(url, {"action": "start"}, format="json")


def test_check_robots_allowed_and_denied(monkeypatch):
    s = _src()
    monkeypatch.setattr(compliance, "safe_fetch", _fetch(ALLOW))
    assert compliance.check_robots(s) is True
    s.refresh_from_db()
    assert s.robots_allowed is True and s.robots_checked_at
    monkeypatch.setattr(compliance, "safe_fetch", _fetch(DENY))
    assert compliance.check_robots(s) is False


def test_check_robots_unknown_on_failure(monkeypatch):
    s = _src()
    monkeypatch.setattr(compliance, "safe_fetch", _fetch(b"", status=0))
    assert compliance.check_robots(s) is None


def test_guard_flag_off_old_behaviour(settings):
    settings.SCRAPER_REQUIRE_COMPLIANCE = False
    compliance.assert_can_activate(_src(note=""))


def test_guard_allows_note_and_allowed_robots(settings):
    settings.SCRAPER_REQUIRE_COMPLIANCE = True
    compliance.assert_can_activate(_src(robots_allowed=True))


def test_guard_refuses_disallowed_missing_note_and_unchecked(settings):
    settings.SCRAPER_REQUIRE_COMPLIANCE = True
    for src in (_src("a", robots_allowed=False), _src("b", note="", robots_allowed=True),
                _src("c", robots_allowed=None)):
        with pytest.raises(compliance.SourceNotCompliant) as ei:
            compliance.assert_can_activate(src)
        assert ei.value.as_dict()["code"] == "source_not_compliant"


def test_admin_start_refused_then_ok(settings, admin_client):
    settings.SCRAPER_REQUIRE_COMPLIANCE = True
    client = admin_client
    bad = _src("bad", robots_allowed=False)
    resp = _start(client, bad)
    assert resp.status_code == 409 and resp.data["code"] == "source_not_compliant"
    bad.refresh_from_db()
    assert bad.is_active is False
    good = _src("good", robots_allowed=True)
    assert _start(client, good).status_code == 200
    good.refresh_from_db()
    assert good.is_active is True


def test_existing_active_source_untouched(settings):
    settings.SCRAPER_REQUIRE_COMPLIANCE = True
    s = _src("old", note="", active=True)
    s.refresh_from_db()
    assert s.is_active is True and s.robots_allowed is None
    assert Source.objects.filter(is_active=True, slug="old").count() == 1
