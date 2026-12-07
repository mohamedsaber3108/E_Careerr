"""Tests for Extension Token auth (Phase 5.4)."""
import pytest
from django.urls import reverse
from rest_framework import status


@pytest.mark.django_db
class TestExtensionTokenLifecycle:
    def test_create_token(self, auth_client):
        url = reverse("accounts:extension-token-list")
        response = auth_client.post(url, {"name": "My Extension"})
        assert response.status_code == status.HTTP_201_CREATED
        data = response.data["data"]
        assert data["token"].startswith("eck_")
        assert data["name"] == "My Extension"

    def test_list_tokens_hides_raw(self, auth_client):
        url = reverse("accounts:extension-token-list")
        auth_client.post(url, {"name": "Token A"})
        response = auth_client.get(url)
        assert response.status_code == status.HTTP_200_OK
        tokens = response.data["data"]
        assert len(tokens) >= 1
        for t in tokens:
            assert "token" not in t
            assert "token_hash" not in t

    def test_revoke_token(self, auth_client):
        url = reverse("accounts:extension-token-list")
        create_resp = auth_client.post(url, {"name": "To Revoke"})
        token_id = create_resp.data["data"]["id"]
        revoke_url = reverse("accounts:extension-token-revoke", kwargs={"token_id": token_id})
        response = auth_client.delete(revoke_url)
        assert response.status_code == status.HTTP_200_OK

    def test_extension_profile_with_token(self, auth_client, user):
        create_url = reverse("accounts:extension-token-list")
        create_resp = auth_client.post(create_url, {"name": "For Profile"})
        raw_token = create_resp.data["data"]["token"]

        from rest_framework.test import APIClient
        ext_client = APIClient()
        ext_client.credentials(HTTP_AUTHORIZATION=f"ExtToken {raw_token}")
        profile_url = reverse("accounts:extension-profile")
        response = ext_client.get(profile_url)
        assert response.status_code == status.HTTP_200_OK

    def _ext_client(self, auth_client):
        from rest_framework.test import APIClient

        raw = auth_client.post(reverse("accounts:extension-token-list"), {"name": "P"}).data["data"]["token"]
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"ExtToken {raw}")
        return c

    def test_extension_profile_maps_phone_and_linkedin_from_existing_fields(self, auth_client, user):
        from apps.career.models import CareerProfile

        cp, _ = CareerProfile.objects.get_or_create(user=user)
        cp.cv_parsed_data = {"phone": "+20 100 000 0000"}
        cp.linkedin_data = {"url": "https://linkedin.com/in/mona"}
        cp.save()
        data = self._ext_client(auth_client).get(reverse("accounts:extension-profile")).json()["data"]
        assert data["phone"] == "+20 100 000 0000"
        assert data["linkedin_url"] == "https://linkedin.com/in/mona"

    def test_extension_profile_leaves_phone_and_linkedin_out_when_empty(self, auth_client, user):
        from apps.career.models import CareerProfile

        CareerProfile.objects.get_or_create(user=user)
        data = self._ext_client(auth_client).get(reverse("accounts:extension-profile")).json()["data"]
        assert "phone" not in data and "linkedin_url" not in data

    def test_unauthenticated_cannot_create(self, api_client):
        url = reverse("accounts:extension-token-list")
        response = api_client.post(url, {"name": "Nope"})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
