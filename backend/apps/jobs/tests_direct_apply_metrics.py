from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.jobs.metrics_views import CACHE_KEY
from apps.jobs.models import Source
from apps.jobs.tests_direct_apply_report import _job

pytestmark = pytest.mark.django_db
URL = "/api/v1/admin-api/direct-apply/metrics/"
User = get_user_model()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.delete(CACHE_KEY)
    yield
    cache.delete(CACHE_KEY)


def _client(role=None, staff=False):
    c = APIClient()
    if role:
        u = User.objects.create_user(email=f"{role}-{staff}@example.test", password=None, role=role)
        u.is_staff = staff
        u.save(update_fields=["is_staff"])
        c.force_authenticate(u)
    return c


def test_anonymous_denied():
    assert APIClient().get(URL).status_code in (401, 403)


def test_non_staff_denied():
    assert _client("jobseeker").get(URL).status_code == 403


def test_staff_gets_counts():
    a = Source.objects.create(name="A", slug="a", url="https://a.example")
    _job("v1", a, url="https://acme.example/1", verified=True)
    _job("m1", a, state="needs_verification")
    r = _client("admin", staff=True).get(URL)
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["total_visible"] == 2
    assert d["verified_direct"] == 1
    assert d["missing_direct_url"] == 1
    assert d["verified_percent"] == 50.0
    assert d["generated_at"]
    assert d["by_source"][0]["source"] == "A"
    for k in ("unverified_direct_url", "blocked_aggregator_host", "checked_last_7_days"):
        assert k in d


def test_result_is_cached_and_top_50():
    c = _client("admin", staff=True)
    fake = {"by_source": [{"source": str(i)} for i in range(60)], "generated_at": "x"}
    with mock.patch("apps.jobs.metrics_views.build_report", return_value=fake) as m:
        first = c.get(URL).json()["data"]
        second = c.get(URL).json()["data"]
    assert m.call_count == 1
    assert len(first["by_source"]) == 50
    assert first == second
