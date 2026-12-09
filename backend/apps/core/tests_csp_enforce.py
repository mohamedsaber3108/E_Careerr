"""SEC-14: CSP_ENFORCE switch, per-path profiles, gateway origin, nonce, cookie flags, report summary."""
from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from apps.core import csp_middleware
from apps.monitoring import csp_reports

RO = "Content-Security-Policy-Report-Only"
ENF = "Content-Security-Policy"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


def test_default_is_report_only(settings):
    settings.CSP_ENFORCE = False
    r = Client().get("/health/")
    assert RO in r.headers and ENF not in r.headers
    assert "report-uri /api/v1/monitoring/csp-report/" in r.headers[RO]


def test_enforce_sends_enforcing_header_only(settings):
    settings.CSP_ENFORCE = True
    r = Client().get("/health/")
    assert ENF in r.headers and RO not in r.headers
    assert "report-uri /api/v1/monitoring/csp-report/" in r.headers[ENF]


def test_same_policy_in_both_modes(settings):
    settings.CSP_ENFORCE = False
    a = Client().get("/health/").headers[RO]
    settings.CSP_ENFORCE = True
    b = Client().get("/health/").headers[ENF]
    assert a == b


def test_api_profile_has_no_unsafe_script(settings):
    settings.MPGS_BASE_URL = "https://test-gateway.example.com/api/rest/version/100"
    policy = csp_middleware.build_policy("/api/v1/jobs/")
    script = [p for p in policy.split("; ") if p.startswith("script-src")][0]
    assert "'unsafe-inline'" not in script and "'unsafe-eval'" not in script
    assert "https://test-gateway.example.com" in script
    # origin only: no path leaks into the policy
    assert "/api/rest" not in policy


def test_gateway_origin_ignored_when_unset_or_not_https(settings):
    for value in ("", "http://insecure.example.com", "not a url"):
        settings.MPGS_BASE_URL = value
        assert csp_middleware.gateway_origin() == ""


def test_admin_profile_uses_nonce_not_unsafe_inline():
    policy = csp_middleware.build_policy("/admin/login/", "abc123")
    script = [p for p in policy.split("; ") if p.startswith("script-src")][0]
    assert "'nonce-abc123'" in script and "'unsafe-eval'" in script
    assert "'unsafe-inline'" not in script


def test_docs_profile_allows_cdn_only_there():
    assert "cdn.jsdelivr.net" in csp_middleware.build_policy("/api/docs/")
    assert "cdn.jsdelivr.net" not in csp_middleware.build_policy("/api/v1/jobs/")
    assert "cdn.jsdelivr.net" not in csp_middleware.build_policy("/admin/")


@pytest.mark.django_db
def test_admin_response_carries_fresh_nonce_each_time():
    a = Client().get("/admin/login/").headers[RO]
    b = Client().get("/admin/login/").headers[RO]
    assert "'nonce-" in a and a != b


def test_cookie_flags_are_explicit(settings):
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.CSRF_COOKIE_SAMESITE == "Lax"


def test_csp_enforce_defaults_off_in_settings(settings):
    assert settings.CSP_ENFORCE is False


def _run(*args):
    out = StringIO()
    call_command("csp_report_summary", *args, stdout=out)
    return out.getvalue()


def test_summary_groups_by_directive_and_blocked_origin():
    csp_reports.record([("script-src", "evil.example.com"), ("script-src", "evil.example.com"),
                        ("img-src", "cdn.example.com"), ("script-src", "inline")])
    data = csp_reports.grouped(days=7)
    assert data["total"] == 4
    assert data["by_directive"] == {"script-src": 3, "img-src": 1}
    assert data["by_blocked"]["evil.example.com"] == 2
    text = _run("--days", "7")
    assert "4 total" in text and "evil.example.com" in text and "script-src" in text


def test_summary_respects_day_window():
    # a report recorded on a day outside the window is not counted
    csp_reports.record([("style-src", "old.example.com")], today=date.today() - timedelta(days=5))
    assert csp_reports.grouped(days=3)["total"] == 0
    assert csp_reports.grouped(days=7)["total"] >= 1


def test_summary_command_empty_and_bad_days():
    assert "No reports stored" in _run()
    with pytest.raises(CommandError):
        _run("--days", "99")
