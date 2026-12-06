from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, AuditEvent, FeatureFlag
from apps.core.safe_fetch import SafeFetchResult
from apps.monitoring import incidents, tasks
from apps.monitoring.models import Incident

User = get_user_model()
URL = "/api/v1/admin-api/incidents/"
FETCH = "apps.core.safe_fetch.safe_fetch"
SYN = dict(MONITORING_SYNTHETIC_ENABLED=True, FRONTEND_URL="https://app.example.test",
           ALLOWED_HOSTS=["app.example.test"], MONITORING_SYNTHETIC_CHECKS=None)


def _on(on=True):
    FeatureFlag.objects.update_or_create(key="incident_center", defaults={"label": "i", "is_enabled": on})
    from django.core.cache import cache
    cache.clear()


def _client(role="admin", email="inc-admin@example.test"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c


def _res(code):
    return SafeFetchResult(url="x", final_url="x", status_code=code, headers={})


@pytest.mark.django_db
def test_off_by_default_routes_refuse_and_nothing_opens():
    assert _client().get(URL).status_code == 403
    assert incidents.open_incident(title="t", severity="high", source="manual") is None
    assert Incident.objects.count() == 0


@pytest.mark.django_db
def test_plain_user_refused():
    _on()
    assert _client("jobseeker", "inc-js@example.test").get(URL).status_code == 403


@pytest.mark.django_db
def test_full_lifecycle_is_audited_with_timeline_and_review():
    _on()
    c = _client()
    r = c.post(URL, {"title": "Search down", "severity": "high", "note": "reported"}, format="json")
    assert r.status_code == 201
    iid = r.json()["data"]["id"]
    act = f"{URL}{iid}/action/"
    assert c.post(act, {"action": "review", "summary": "x"}, format="json").status_code == 409  # not resolved yet
    assert c.post(act, {"action": "acknowledge"}, format="json").status_code == 200
    assert c.post(act, {"action": "acknowledge"}, format="json").status_code == 409
    assert c.post(act, {"action": "note", "text": "restarted worker"}, format="json").status_code == 200
    assert c.post(act, {"action": "resolve", "note": "fixed"}, format="json").status_code == 200
    d = c.post(act, {"action": "review", "summary": "Worker OOM", "root_cause": "leak",
                     "follow_ups": "add alert"}, format="json").json()["data"]
    assert d["status"] == "resolved" and d["review"]["root_cause"] == "leak"
    assert [e["kind"] for e in d["entries"]] == ["opened", "status", "note", "status", "review"]
    actions = set(AuditEvent.objects.filter(action__startswith="incident.").values_list("action", flat=True))
    assert actions == {"incident.open", "incident.acknowledge", "incident.note", "incident.resolve",
                       "incident.review"}
    assert c.get(f"{URL}?status=resolved").json()["data"]["incidents"][0]["id"] == iid


@pytest.mark.django_db
def test_same_key_adds_to_open_incident_and_raises_severity():
    _on()
    a = incidents.open_incident(title="t", severity="high", source="alert", dedupe_key="k")
    b = incidents.open_incident(title="t", severity="critical", source="alert", dedupe_key="k", detail="again")
    assert a.pk == b.pk and Incident.objects.count() == 1
    b.refresh_from_db()
    assert b.severity == "critical" and b.entries.count() == 2


@pytest.mark.django_db
def test_failed_synthetic_check_opens_after_three_failures_and_recovery_resolves():
    _on()
    from django.test import override_settings
    with override_settings(**SYN):
        with mock.patch(FETCH, return_value=_res(500)), mock.patch("apps.monitoring.synthetic.notify_ops"):
            tasks.run_synthetic_checks()
            tasks.run_synthetic_checks()
            assert Incident.objects.count() == 0
            tasks.run_synthetic_checks()
        assert Incident.objects.filter(source="synthetic", status="open").count() == 3
        with mock.patch(FETCH, return_value=_res(200)), mock.patch("apps.monitoring.synthetic.notify_ops"):
            tasks.run_synthetic_checks()
    assert Incident.objects.filter(status="resolved").count() == 3


@pytest.mark.django_db
def test_critical_alert_opens_incident_once_and_other_severity_does_not():
    _on()
    AdminNotification.objects.create(category="health", severity="critical", title="DB down", dedupe_key="db")
    AdminNotification.objects.create(category="health", severity="high", title="slow", dedupe_key="slow")
    assert tasks.sweep_incidents() == {"touched": 1}
    tasks.sweep_incidents()
    assert Incident.objects.count() == 1 and Incident.objects.get().title == "DB down"


@pytest.mark.django_db
def test_sweep_does_nothing_while_off():
    AdminNotification.objects.create(category="health", severity="critical", title="DB down", dedupe_key="db")
    assert tasks.sweep_incidents() == {"touched": 0}
    assert Incident.objects.count() == 0
