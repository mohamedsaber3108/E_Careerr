"""
Public health endpoints must not show internal error text (review finding
F2-F4 on PR #1). The detail goes to the log; the reply says "unavailable".
"""
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

LEAK = "password authentication failed for user internal_db_user at 10.0.0.5"


class _BrokenCursor:
    def __enter__(self):
        raise RuntimeError(LEAK)

    def __exit__(self, *a):
        return False


@pytest.mark.django_db
@pytest.mark.parametrize("url", ["/health/", "/health/detailed/"])
def test_core_health_hides_database_error(url):
    with patch("apps.core.views.connection.cursor", return_value=_BrokenCursor()):
        resp = APIClient().get(url)
    assert LEAK not in resp.content.decode()
    assert "unavailable" in resp.content.decode()


@pytest.mark.django_db
def test_core_detailed_health_hides_cache_error():
    with patch("django.core.cache.cache.set", side_effect=RuntimeError(LEAK)):
        resp = APIClient().get("/health/detailed/")
    assert LEAK not in resp.content.decode()


@pytest.mark.django_db
def test_search_health_hides_error():
    with patch("apps.search.views.search_service.health_check", side_effect=RuntimeError(LEAK)):
        resp = APIClient().get("/api/v1/search/health/")
    assert resp.status_code == 500
    assert LEAK not in resp.content.decode()


@pytest.mark.django_db
def test_vector_health_hides_error():
    with patch("apps.vectors.views.get_vector_service", side_effect=RuntimeError(LEAK)):
        resp = APIClient().get("/api/v1/vectors/health/")
    assert resp.status_code == 500
    assert LEAK not in resp.content.decode()
