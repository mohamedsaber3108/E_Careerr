import json
from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.monitoring import csp_reports

pytestmark = pytest.mark.django_db
URL = "/api/v1/monitoring/csp-report/"
LEGACY = {"csp-report": {
    "document-uri": "https://jobs.usamif.com/app/profile?token=SECRET&email=a@b.test",
    "violated-directive": "script-src-elem", "effective-directive": "script-src-elem",
    "blocked-uri": "https://evil.example.org/x.js?user=sara@example.test", "source-file": "https://jobs.usamif.com/a.js",
    "script-sample": "alert('sara@example.test')", "original-policy": "default-src 'self'"}}
MODERN = [{"type": "csp-violation", "url": "https://jobs.usamif.com/app/jobs?q=sara", "body": {
    "effectiveDirective": "img-src", "blockedURL": "https://cdn.logos.example/l.png?x=1", "sample": "secret"}}]


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()


def _on(on=True):
    FeatureFlag.objects.update_or_create(key="csp_reports", defaults={"label": "c", "is_enabled": on})
    cache.clear()


def _post(body, client=None, content_type="application/csp-report"):
    return (client or APIClient()).post(URL, data=json.dumps(body), content_type=content_type)


def test_off_by_default_drops_reports_but_answers_204():
    assert _post(LEGACY).status_code == 204
    assert csp_reports.summary()["total"] == 0


def test_legacy_and_modern_reports_count_directive_and_host_only():
    _on()
    assert _post(LEGACY).status_code == 204
    assert _post(MODERN, content_type="application/reports+json").status_code == 204
    s = csp_reports.summary()
    assert s["total"] == 2
    assert {(r["directive"], r["blocked"]) for r in s["top"]} == {("script-src-elem", "evil.example.org"),
                                                                   ("img-src", "cdn.logos.example")}
    stored = repr(cache.get(f"csp:agg:{date.today().isoformat()}"))
    for private in ("SECRET", "sara", "a@b.test", "token", "alert(", "/app/profile", "jobs.usamif.com", "x.js"):
        assert private not in stored


def test_keywords_and_junk_are_normalised():
    assert csp_reports.parse(json.dumps({"csp-report": {"effective-directive": "script-src", "blocked-uri": "inline"}}).encode()) == [("script-src", "inline")]
    assert csp_reports.parse(json.dumps({"csp-report": {"effective-directive": "img-src", "blocked-uri": "data:image/png;base64,AAA"}}).encode()) == [("img-src", "data")]
    assert csp_reports.parse(json.dumps({"csp-report": {"effective-directive": "X Y!", "blocked-uri": "http://bad host/"}}).encode()) == [("other", "other")]
    assert csp_reports.parse(b"not json") == [] and csp_reports.parse(b"[1, 2]") == []


def test_body_over_8_kb_is_refused_and_not_counted():
    _on()
    big = {"csp-report": {"effective-directive": "img-src", "blocked-uri": "https://a.example/" + "x" * 9000}}
    assert _post(big).status_code == 413
    assert csp_reports.summary()["total"] == 0


def test_throttle_per_address(settings):
    _on()
    c = APIClient()
    codes = [_post(LEGACY, c).status_code for _ in range(32)]
    assert codes[:30] == [204] * 30 and codes[30:] == [429, 429]


def test_the_day_table_is_capped_and_old_days_age_out():
    _on()
    pairs = [("img-src", f"h{i}.example") for i in range(csp_reports.MAX_KEYS_PER_DAY + 50)]
    assert csp_reports.record(pairs) == csp_reports.MAX_KEYS_PER_DAY
    assert csp_reports.record([("img-src", "h0.example")]) == 1  # an existing row still counts
    csp_reports.record([("font-src", "old.example")], today=date.today() - timedelta(days=3))
    assert csp_reports.summary(days=2)["total"] == csp_reports.MAX_KEYS_PER_DAY + 1
    assert csp_reports.summary(days=7)["total"] == csp_reports.MAX_KEYS_PER_DAY + 2


def test_summary_is_in_the_system_health_answer():
    from unittest import mock

    _on()
    _post(LEGACY)
    admin = get_user_model().objects.create_user(email="csp-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    with mock.patch("apps.core.admin_api_health._live_checks", return_value=[]):
        d = c.get("/api/v1/admin-api/system-health/summary/").json()["data"]
    assert d["csp_reports"]["total"] == 1 and d["csp_reports"]["top"][0]["blocked"] == "evil.example.org"
