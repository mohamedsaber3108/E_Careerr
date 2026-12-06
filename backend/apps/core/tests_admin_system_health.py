from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminNotification
from apps.monitoring.models import SyntheticCheckResult

User = get_user_model()
URL = "/api/v1/admin-api/system-health/summary/"
PROBES = "apps.core.admin_api_health._live_checks"


def _client(role="admin", email="h-admin@example.test"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.mark.django_db
def test_anonymous_and_plain_user_refused():
    assert APIClient().get(URL).status_code in (401, 403)
    assert _client(role="jobseeker", email="h-js@example.test").get(URL).status_code == 403


@pytest.mark.django_db
def test_summary_joins_checks_synthetic_alerts_and_hides_the_dsn(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://secret@host.invalid/1")
    SyntheticCheckResult.objects.create(name="/health/", status_code=200, passed=True, latency_ms=12.0)
    SyntheticCheckResult.objects.create(name="/health/", status_code=500, passed=False)
    AdminNotification.objects.create(category="health", severity="high", title="t", dedupe_key="k1")
    AdminNotification.objects.create(category="payments", severity="high", title="t", dedupe_key="k2")
    with mock.patch(PROBES, return_value=[{"name": "Database", "status": "healthy", "message": "ok"}]):
        res = _client().get(URL)
    assert res.status_code == 200
    d = res.json()["data"]
    assert d["overall"] == "warning"  # latest /health/ run failed
    assert [c["name"] for c in d["synthetic"]["checks"]] == ["/health/"]
    assert d["synthetic"]["checks"][0]["passed"] is False
    assert d["alerts"] == {"open_by_severity": {"high": 1}, "open_total": 1}  # payments alert excluded
    assert d["error_tracking"] == {"dsn_configured": True}
    assert "secret" not in res.content.decode()


@pytest.mark.django_db
def test_error_probe_makes_overall_error():
    with mock.patch(PROBES, return_value=[{"name": "Redis", "status": "error", "message": "down"}]):
        assert _client().get(URL).json()["data"]["overall"] == "error"


@pytest.mark.django_db
def test_live_probe_failure_does_not_break_the_panel():
    with mock.patch("apps.core.admin_api_views.SystemHealthView.get", side_effect=RuntimeError("boom")):
        res = _client().get(URL)
    assert res.status_code == 200
    assert res.json()["data"]["overall"] == "error"
