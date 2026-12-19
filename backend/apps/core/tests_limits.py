"""
P11: rate limits. config.settings.test switches throttling off, so these tests put the real rates
(read from config/settings/base.py) back for the duration of one test and check the first request
over the limit gets 429.
"""
import inspect

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

User = get_user_model()

pytestmark = pytest.mark.django_db


def _base_source() -> str:
    from config.settings import base

    return inspect.getsource(base)


@pytest.fixture(autouse=True)
def _real_rates(monkeypatch):
    cache.clear()
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", {
        "anon": "30/minute", "user": "100/minute", "burst": "10/second", "auth": "10/minute",
        "admin_exports": "5/hour", "legal_public": "120/minute", "analytics_events": "60/minute",
    })
    yield
    cache.clear()


def test_configured_rates_match_the_ones_these_tests_assume():
    src = _base_source()
    for needle in ('"auth": "10/minute"', '"admin_exports": "5/hour"', '"analytics_events": "60/minute"'):
        assert needle in src


def test_login_is_throttled_after_ten_attempts_a_minute():
    c = APIClient()
    codes = [c.post("/api/v1/auth/login/", {"email": "nobody@example.test", "password": "FAKE-TEST-wrong-pass-123"},
                    format="json").status_code for _ in range(11)]
    assert 429 not in codes[:10]
    assert codes[10] == 429


def test_register_shares_the_auth_throttle():
    c = APIClient()
    codes = [c.post("/api/v1/auth/register/", {}, format="json").status_code for _ in range(11)]
    assert codes[10] == 429


def test_login_throttle_is_per_client_address():
    c = APIClient()
    for _ in range(11):
        c.post("/api/v1/auth/login/", {"email": "x@example.test", "password": "FAKE-TEST-wrong-pass-123"}, format="json")
    other = APIClient(REMOTE_ADDR="10.9.8.7")
    assert other.post("/api/v1/auth/login/", {"email": "x@example.test", "password": "FAKE-TEST-wrong-pass-123"},
                      format="json").status_code != 429


def test_export_requests_are_throttled_at_five_an_hour():
    admin = User.objects.create_user(email="p11-limits-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    codes = [c.post("/api/v1/admin-api/exports/", {"kind": "no-such-kind", "reason": "limits test"},
                    format="json").status_code for _ in range(6)]
    assert all(code not in (401, 403) for code in codes[:5]), codes
    assert 429 not in codes[:5]
    assert codes[5] == 429


def test_export_list_is_not_throttled_like_creating_one():
    admin = User.objects.create_user(email="p11-limits-admin2@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    for _ in range(7):
        c.post("/api/v1/admin-api/exports/", {"kind": "no-such-kind", "reason": "limits test"}, format="json")
    assert c.get("/api/v1/admin-api/exports/").status_code != 429


def test_analytics_events_are_throttled_at_sixty_a_minute():
    c = APIClient()
    codes = [c.post("/api/v1/analytics/events/", {"events": []}, format="json").status_code for _ in range(61)]
    assert 429 not in codes[:60]
    assert codes[60] == 429
