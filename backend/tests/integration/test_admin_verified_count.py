"""O19-8.2 audit: admin overview counts listed jobs and those with a verified employer URL."""
import pytest
from rest_framework import status
from rest_framework.test import APIClient

from tests.factories import JobFactory

URL = "/api/v1/analytics/stats/"


@pytest.mark.django_db
class TestAdminVerifiedApplyCount:
    def _seed(self):
        # Listed and verified with a URL: the only rows that count as verified.
        JobFactory(quality_state="direct_verified", apply_url_verified=True,
                   direct_apply_url="https://careers.example.com/a")
        JobFactory(quality_state="active", apply_url_verified=True,
                   direct_apply_url="https://careers.example.com/b")
        # Listed, not verified.
        JobFactory(quality_state="probably_active", apply_url_verified=False,
                   direct_apply_url="https://careers.example.com/c")
        # Listed, flag set but no URL: not verified (has_verified_direct_apply is False).
        JobFactory(quality_state="needs_verification", apply_url_verified=True, direct_apply_url="")
        # Not listed: expired, and a hidden quality state.
        JobFactory(quality_state="active", is_expired=True, apply_url_verified=True,
                   direct_apply_url="https://careers.example.com/d")
        JobFactory(quality_state="broken", apply_url_verified=True,
                   direct_apply_url="https://careers.example.com/e")

    def test_counts_match_public_list(self, admin_client):
        self._seed()
        data = admin_client.get(URL).json()["data"]
        assert data["listed_jobs"] == 4
        assert data["listed_verified_apply"] == 2

        public = APIClient().get("/api/v1/jobs/?page_size=1").json()["data"]
        assert public["count"] == data["listed_jobs"]

    def test_requires_admin(self, auth_client):
        assert auth_client.get(URL).status_code == status.HTTP_403_FORBIDDEN

    def test_anonymous_refused(self, api_client):
        assert api_client.get(URL).status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
