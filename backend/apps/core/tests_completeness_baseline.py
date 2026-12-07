"""
AUDIT.md section 13 completeness baseline: robots and sitemap, error pages, security headers, health honesty.
This module doubles as a URLconf for the 500 test (adds one route that raises).
"""
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from django.urls import path
from rest_framework.test import APIClient

from config.urls import urlpatterns as _root_patterns

pytestmark = pytest.mark.django_db


def _boom(request):
    raise RuntimeError("SECRET-INTERNAL-DETAIL /srv/app/secret.py line 42")


urlpatterns = [path("api/v1/boom/", _boom), path("boom/", _boom)] + list(_root_patterns)
handler404 = "apps.core.seo.not_found"
handler500 = "apps.core.seo.server_error"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


# ── robots.txt and sitemap.xml ────────────────────────────────────────────────

def test_robots_txt_is_served_and_blocks_private_paths():
    r = APIClient().get("/robots.txt")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/plain")
    body = r.content.decode()
    assert "Disallow: /admin-api/" in body
    assert "Disallow: /api/" in body
    assert f"Disallow: /{settings.ADMIN_URL.lstrip('/')}" in body
    assert "Sitemap:" in body and "/sitemap.xml" in body


def test_sitemap_lists_public_pages_and_only_visible_jobs():
    from tests.factories import JobFactory

    # The sitemap lists only jobs with a verified employer link (apps.jobs.sitemaps.sitemap_jobs).
    verified = {"apply_url_verified": True, "direct_apply_url": "https://employer.example/careers/1"}
    visible = JobFactory(quality_state="active", slug="p11-visible-job", **verified)
    hidden = JobFactory(quality_state="expired", slug="p11-hidden-job", **verified) if _has_state("expired") else None
    r = APIClient().get("/sitemap.xml")
    assert r.status_code == 200 and r["Content-Type"].startswith("application/xml")
    xml = r.content.decode()
    assert "<urlset" in xml and "/pricing</loc>" in xml and "/legal</loc>" in xml
    assert "p11-visible-job" in xml
    if hidden is not None:
        assert "p11-hidden-job" not in xml
    assert "/admin" not in xml and "/api/" not in xml


def _has_state(value):
    from apps.jobs.models import Job

    field = Job._meta.get_field("quality_state")
    return any(value == c[0] for c in (field.choices or []))


def test_sitemap_is_cached():
    from tests.factories import JobFactory

    c = APIClient()
    c.get("/sitemap.xml")
    JobFactory(quality_state="active", slug="p11-added-after-cache", apply_url_verified=True,
               direct_apply_url="https://employer.example/careers/2")
    assert "p11-added-after-cache" not in c.get("/sitemap.xml").content.decode()
    cache.clear()
    assert "p11-added-after-cache" in c.get("/sitemap.xml").content.decode()


# ── 404 and 500 ───────────────────────────────────────────────────────────────

@override_settings(DEBUG=False, ROOT_URLCONF=__name__)
def test_unknown_api_path_returns_json_404_without_a_trace():
    r = APIClient().get("/api/v1/definitely-not-here/")
    assert r.status_code == 404 and r["Content-Type"].startswith("application/json")
    body = r.json()
    assert body["success"] is False
    assert "Traceback" not in r.content.decode()


@override_settings(DEBUG=False, ROOT_URLCONF=__name__)
def test_unknown_page_returns_a_plain_404_without_a_trace():
    r = APIClient().get("/definitely-not-here/")
    assert r.status_code == 404
    text = r.content.decode()
    assert "Traceback" not in text and "urlpatterns" not in text and "Using the URLconf" not in text


@override_settings(DEBUG=False, ROOT_URLCONF=__name__)
def test_api_500_is_json_and_hides_the_exception():
    c = APIClient(raise_request_exception=False)
    r = c.get("/api/v1/boom/")
    assert r.status_code == 500 and r["Content-Type"].startswith("application/json")
    text = r.content.decode()
    assert "SECRET-INTERNAL-DETAIL" not in text and "Traceback" not in text and "secret.py" not in text


@override_settings(DEBUG=False, ROOT_URLCONF=__name__)
def test_page_500_is_plain_and_hides_the_exception():
    r = APIClient(raise_request_exception=False).get("/boom/")
    assert r.status_code == 500
    text = r.content.decode()
    assert "SECRET-INTERNAL-DETAIL" not in text and "Traceback" not in text


# ── security headers ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", ["/health/", "/api/v1/core/plans/", "/api/v1/auth/login/"])
def test_api_responses_carry_security_headers(url):
    r = APIClient().get(url)
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["Referrer-Policy"]
    assert r.get("X-Frame-Options") in ("DENY", "SAMEORIGIN") or "frame-ancestors" in (
        r.get("Content-Security-Policy", "") + r.get("Content-Security-Policy-Report-Only", ""))


def test_production_settings_turn_the_hardening_switches_on():
    from pathlib import Path

    # Read the file: importing production settings needs DATABASE_URL and other secrets.
    src = (Path(settings.BASE_DIR) / "config" / "settings" / "production.py").read_text()
    for needle in ("SECURE_CONTENT_TYPE_NOSNIFF = True", 'X_FRAME_OPTIONS = "DENY"', "SECURE_HSTS_SECONDS"):
        assert needle in src


# ── health reports dependency failures ───────────────────────────────────────

class _BrokenCursor:
    def __enter__(self):
        raise RuntimeError("db down")

    def __exit__(self, *a):
        return False


def test_health_is_200_when_everything_is_up():
    r = APIClient().get("/health/detailed/")
    assert r.status_code == 200 and r.json()["data"]["status"] == "healthy"


def test_detailed_health_is_503_when_the_database_is_down():
    with patch("apps.core.views.connection.cursor", return_value=_BrokenCursor()):
        r = APIClient().get("/health/detailed/")
    assert r.status_code == 503
    data = r.json()
    assert data["success"] is False and data["data"]["checks"]["database"]["status"] == "error"
    assert "db down" not in r.content.decode()


def test_detailed_health_is_503_when_the_cache_is_down():
    with patch("django.core.cache.cache.set", side_effect=RuntimeError("cache down")):
        r = APIClient().get("/health/detailed/")
    assert r.status_code == 503
    assert r.json()["data"]["checks"]["redis"]["status"] == "error"


def test_simple_health_is_503_when_the_database_is_down():
    with patch("apps.core.views.connection.cursor", return_value=_BrokenCursor()):
        assert APIClient().get("/health/").status_code == 503
