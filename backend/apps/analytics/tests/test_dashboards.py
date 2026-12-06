"""Spec 08 task 4: dashboards and data dictionary."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analytics import dashboards, dictionary
from apps.core.models import AdminRoleAssignment, FeatureFlag
from apps.events.models import EventLog

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/analytics/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key="analytics_console", defaults={"label": "Analytics console", "is_enabled": on})
    cache.clear()


def _client(email="an@example.test", role="admin", bundle=None):
    u = User.objects.create_user(email=email, password=None, role=role)
    if bundle:
        AdminRoleAssignment.objects.create(user=u, role=bundle)
    c = APIClient()
    c.force_authenticate(u)
    return c


def test_flag_off_by_default():
    assert _client().get(BASE + "dictionary/").status_code == 403


def test_permission_required_server_side():
    _flag()
    assert _client("plain@example.test", role="jobseeker").get(BASE + "dictionary/").status_code == 403
    assert _client("an2@example.test", role="jobseeker", bundle="analyst").get(BASE + "dictionary/").status_code == 200
    assert _client("sup@example.test", role="jobseeker", bundle="support_agent").get(BASE + "dictionary/").status_code == 403


def test_every_metric_is_defined_and_nothing_extra():
    _flag()
    for name in dictionary.DASHBOARDS:
        data = dashboards.build(name, 30)
        assert set(data["metrics"]) == dashboards.metric_keys(name), name
        assert data["generated_at"]


def test_dictionary_has_both_languages():
    for m in dictionary.METRICS:
        assert m.definition_en and m.definition_ar and m.label_en and m.label_ar and m.source


def test_candidate_numbers_and_days_clamp():
    _flag()
    u = User.objects.create_user(email="c1@example.test", password=None, role="jobseeker")
    EventLog.objects.create(event_type="job_viewed", category="job", user=u)
    EventLog.objects.create(event_type="job_viewed", category="job", user=u)
    EventLog.objects.create(event_type="job_applied", category="job", user=u, data={"source": "job_apply_view"})
    r = _client().get(BASE + "dashboards/candidate/?days=99999")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["days"] == 365
    assert d["metrics"]["job_views"] == 2 and d["metrics"]["apply_clicks"] == 1
    assert d["metrics"]["view_to_apply_rate"] == 50.0
    assert d["metrics"]["signups"] >= 1
    assert d["top_events"][0]["event"] == "job_viewed"


def test_unknown_dashboard_404():
    _flag()
    assert _client().get(BASE + "dashboards/nope/").status_code == 404
