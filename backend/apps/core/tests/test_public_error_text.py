"""
Public search and vector routes must not show internal error text (F7), and
only an admin by role may change the Rashid config (F5).
"""
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

LEAK = "connection to typesense at 10.0.0.7:8108 refused for key prefix abc"


SEARCH_CASES = [
    ("apps.search.views.search_service.search_jobs", "/api/v1/search/jobs/", {"q": "python"}),
    ("apps.search.views.search_service.autocomplete_jobs", "/api/v1/search/autocomplete/", {"q": "py"}),
    ("apps.search.views.search_service.get_facets", "/api/v1/search/facets/", {}),
    ("apps.vectors.views.get_vector_service", "/api/v1/vectors/search/semantic/", {"q": "python"}),
    ("apps.vectors.views.get_vector_service", "/api/v1/vectors/search/hybrid/", {"q": "python"}),
]


@pytest.mark.django_db
@pytest.mark.parametrize("target,url,params", SEARCH_CASES)
def test_public_search_error_hides_internal_text(target, url, params):
    # create=True: SearchService has no get_facets today (finding F8), so the
    # facets route always takes this error branch.
    with patch(target, side_effect=RuntimeError(LEAK), create=True):
        resp = APIClient().get(url, params)
    # The route exists and really took the error branch (no vacuous pass on 404).
    assert resp.status_code == 500, f"{url} -> {resp.status_code}"
    assert LEAK not in resp.content.decode()
    assert "unavailable" in resp.content.decode()


def _client(role, staff=False):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(
        email=f"{role}-{staff}@test.com", password="TestPass123!", role=role
    )
    if staff:
        user.is_staff = True
        user.save(update_fields=["is_staff"])
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    return c


@pytest.mark.django_db
def test_rashid_config_patch_refuses_staff_without_admin_role():
    resp = _client("jobseeker", staff=True).patch("/api/v1/rashid/config/", {}, format="json")
    assert resp.status_code == 403


@pytest.mark.django_db
def test_rashid_config_patch_allows_admin_role():
    resp = _client("admin").patch("/api/v1/rashid/config/", {}, format="json")
    assert resp.status_code == 200


@pytest.mark.django_db
def test_rashid_config_patch_refuses_anonymous():
    resp = APIClient().patch("/api/v1/rashid/config/", {}, format="json")
    assert resp.status_code in (401, 403)
