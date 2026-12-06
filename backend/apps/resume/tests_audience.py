"""The CV builder API is for job seekers (and admins, as before). Employer accounts get 403; anonymous gets 401."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()
pytestmark = pytest.mark.django_db

URLS = [
    "/api/v1/resume/resumes/",
    "/api/v1/resume/profile-sections/",
    "/api/v1/resume/skill-verifications/",
]


def _client(role):
    user = User.objects.create_user(email=f"{role}@resume.example", password="Pass1234!", role=role)
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.mark.parametrize("url", URLS)
def test_candidate_allowed(url):
    assert _client("jobseeker").get(url).status_code == 200


@pytest.mark.parametrize("url", URLS)
def test_legacy_user_role_allowed(url):
    assert _client("user").get(url).status_code == 200


@pytest.mark.parametrize("url", URLS)
def test_admin_still_allowed(url):
    assert _client("admin").get(url).status_code == 200


@pytest.mark.parametrize("url", URLS)
def test_employer_refused(url):
    resp = _client("employer").get(url)
    assert resp.status_code == 403


def test_employer_cannot_create_or_export():
    c = _client("employer")
    assert c.post("/api/v1/resume/resumes/", {"title": "x"}, format="json").status_code == 403
    assert c.post("/api/v1/resume/export/", {}, format="json").status_code == 403


@pytest.mark.parametrize("url", URLS)
def test_anonymous_401(url):
    assert APIClient().get(url).status_code == 401


def test_templates_stay_public():
    assert APIClient().get("/api/v1/resume/templates/").status_code == 200
