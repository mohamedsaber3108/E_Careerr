"""
AUDIT.md section 9 limits: unspoofable throttle keys, shared throttle state, cache outage behaviour,
Retry-After on 429, and upload size limits.
"""
import copy
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

pytestmark = pytest.mark.django_db

PROD = Path(settings.BASE_DIR) / "config" / "settings" / "production.py"
RATES = {"anon": "30/minute", "user": "100/minute", "burst": "10/second", "auth": "10/minute",
         "admin_exports": "5/hour", "legal_public": "120/minute", "analytics_events": "60/minute"}
LOGIN = {"email": "nobody@example.test", "password": "FAKE-TEST-wrong-pass-123"}


@pytest.fixture(autouse=True)
def _rates(monkeypatch):
    cache.clear()
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", RATES)
    yield
    cache.clear()


def _behind_one_proxy():
    rf = copy.deepcopy(settings.REST_FRAMEWORK)
    rf["NUM_PROXIES"] = 1
    return override_settings(REST_FRAMEWORK=rf)


# ── (1) forged X-Forwarded-For ────────────────────────────────────────────────

def test_production_settings_take_the_stated_number_of_proxies():
    # The count comes from the NUM_PROXIES environment value (default 1 when unset; an invalid value stops startup;
    # tests_limit_bypass.py boots production with each value).
    text = PROD.read_text()
    assert 'REST_FRAMEWORK["NUM_PROXIES"] = int(_num_proxies)' in text and 'REST_FRAMEWORK["NUM_PROXIES"] = 1' not in text


@pytest.mark.parametrize("path,body", [
    ("/api/v1/auth/login/", LOGIN),
    ("/api/v1/auth/register/", {}),
    ("/api/v1/auth/password/reset/", {"email": "nobody@example.test"}),
])
def test_forged_forwarded_for_does_not_reset_the_anonymous_throttle(path, body):
    from django.urls import resolve, Resolver404

    try:
        resolve(path)
    except Resolver404:
        pytest.skip(f"{path} is not routed")
    c = APIClient()
    with _behind_one_proxy():
        codes = []
        for i in range(12):
            # nginx appends the real client address; the client controls everything before it
            codes.append(c.post(path, body, format="json",
                                HTTP_X_FORWARDED_FOR=f"10.{i}.{i}.{i}, 203.0.113.9").status_code)
    assert 429 in codes, codes


def test_a_different_real_client_address_has_its_own_throttle():
    c = APIClient()
    with _behind_one_proxy():
        for i in range(11):
            c.post("/api/v1/auth/login/", LOGIN, format="json", HTTP_X_FORWARDED_FOR=f"1.1.1.{i}, 203.0.113.9")
        other = c.post("/api/v1/auth/login/", LOGIN, format="json", HTTP_X_FORWARDED_FOR="1.1.1.1, 198.51.100.7")
    assert other.status_code != 429


# ── (2) throttle state is shared between processes ───────────────────────────

def test_production_cache_is_redis_so_throttle_counters_are_shared():
    from config.settings import base

    assert base.CACHES["default"]["BACKEND"] == "django_redis.cache.RedisCache"
    text = PROD.read_text()
    assert "CACHES" not in text, "production.py must not replace the shared Redis cache"
    assert "locmem" not in text.lower() and "dummy" not in text.lower()


# ── (3) cache outage ──────────────────────────────────────────────────────────

class _DownCache:
    """What django_redis does with IGNORE_EXCEPTIONS and Redis unreachable: reads miss, writes do nothing."""

    def get(self, key, default=None, *a, **k):
        return default

    def set(self, *a, **k):
        return None

    def delete(self, *a, **k):
        return None


class _RaisingCache(_DownCache):
    def get(self, *a, **k):
        raise ConnectionError("redis down")

    set = delete = get


@pytest.mark.parametrize("path,body", [
    ("/api/v1/auth/login/", LOGIN),
    ("/api/v1/auth/register/", {}),
    ("/api/v1/auth/password/reset/", {"email": "nobody@example.test"}),
])
@pytest.mark.parametrize("down", [_DownCache, _RaisingCache])
def test_auth_endpoints_fail_closed_with_retry_after_when_the_cache_is_down(monkeypatch, path, body, down):
    monkeypatch.setattr(SimpleRateThrottle, "cache", down())
    r = APIClient(raise_request_exception=False).post(path, body, format="json")
    assert r.status_code == 429, r.status_code
    assert r["Retry-After"] == "30"


def test_mfa_verify_fails_closed_when_the_cache_is_down(monkeypatch):
    from apps.accounts.views import AuthRateThrottle
    from apps.accounts import views_mfa

    monkeypatch.setattr(SimpleRateThrottle, "cache", _DownCache())
    mfa_views = [v for n, v in vars(views_mfa).items() if isinstance(v, type) and hasattr(v, "throttle_classes")
                 and AuthRateThrottle in (getattr(v, "throttle_classes", None) or [])]
    assert mfa_views, "no MFA view uses the auth throttle"
    for view in mfa_views:
        throttle = AuthRateThrottle()
        assert throttle.allow_request(None, view()) is False
        assert throttle.wait() == 30


def test_normal_read_endpoints_still_work_when_the_cache_is_down(monkeypatch):
    monkeypatch.setattr(SimpleRateThrottle, "cache", _DownCache())
    assert APIClient().get("/api/v1/core/plans/").status_code == 200
    assert APIClient().get("/health/").status_code == 200


def test_auth_throttle_still_counts_normally_when_the_cache_is_up():
    c = APIClient()
    codes = [c.post("/api/v1/auth/login/", LOGIN, format="json").status_code for _ in range(11)]
    assert 429 not in codes[:10] and codes[10] == 429


def test_the_shared_cache_ignores_exceptions_so_a_redis_outage_is_not_a_500():
    from config.settings import base

    assert base.CACHES["default"]["OPTIONS"]["IGNORE_EXCEPTIONS"] is True


# ── (4) 429 carries Retry-After ──────────────────────────────────────────────

def test_throttled_responses_include_retry_after():
    c = APIClient()
    last = None
    for _ in range(11):
        last = c.post("/api/v1/auth/login/", LOGIN, format="json")
    assert last.status_code == 429
    assert int(last["Retry-After"]) > 0


def test_throttled_analytics_response_includes_retry_after():
    c = APIClient()
    last = None
    for _ in range(61):
        last = c.post("/api/v1/analytics/events/", {"events": []}, format="json")
    assert last.status_code == 429 and int(last["Retry-After"]) > 0


# ── (5) upload limits ────────────────────────────────────────────────────────

def test_production_caps_request_bodies():
    text = PROD.read_text()
    assert "DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024" in text
    assert "FILE_UPLOAD_MAX_MEMORY_SIZE = 2_621_440" in text


def test_the_file_size_limit_is_ten_megabytes_by_default():
    assert settings.MAX_UPLOAD_SIZE == 10 * 1024 * 1024


def test_oversized_cv_is_refused_with_400_before_parsing(django_user_model):
    user = django_user_model.objects.create_user(email="p11-upload@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(user)
    big = SimpleUploadedFile("cv.pdf", b"%PDF-1.4\n" + b"0" * (11 * 1024 * 1024), content_type="application/pdf")
    r = c.post("/api/v1/profile/profile/upload_cv/", {"cv_file": big}, format="multipart")
    assert r.status_code == 400, r.content[:300]
    assert "too large" in r.content.decode().lower()


def test_oversized_avatar_is_refused_with_400(django_user_model):
    user = django_user_model.objects.create_user(email="p11-avatar@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(user)
    big = SimpleUploadedFile("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * (11 * 1024 * 1024), content_type="image/png")
    r = c.post("/api/v1/users/me/avatar/", {"avatar": big}, format="multipart")
    assert r.status_code == 400
