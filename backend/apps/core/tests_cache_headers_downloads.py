"""AUDIT.md 12.10 (caching) and 12.2 (downloads): private API answers are not cacheable; nobody downloads another
user's file. Staff export downloads are owner-only already: tests_approvals_notifications_exports.py::
test_download_is_owner_only_and_expires."""
import uuid

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()
pytestmark = pytest.mark.django_db


def _user(email):
    return User.objects.create_user(email=email, password=None, role="jobseeker")


def test_signed_in_api_answers_are_private_and_not_stored():
    c = APIClient()
    c.force_authenticate(_user("p11-cache@example.test"))
    r = c.get("/api/v1/users/me/", HTTP_AUTHORIZATION="Bearer x")
    assert "no-store" in r["Cache-Control"] and "private" in r["Cache-Control"]
    assert "Authorization" in r["Vary"]


def test_cookie_carrying_api_answers_are_private_too():
    c = APIClient()
    c.cookies["ecareer_access"] = "x"
    r = c.get("/api/v1/jobs/")
    assert "no-store" in r["Cache-Control"]


def test_public_views_that_set_their_own_cache_header_keep_it():
    r = APIClient().get("/api/v1/core/cms/blocks/?page=home", HTTP_AUTHORIZATION="Bearer x")
    assert r["Cache-Control"] == "public, max-age=60"


def test_non_api_paths_are_untouched():
    r = APIClient().get("/robots.txt", HTTP_AUTHORIZATION="Bearer x")
    assert "no-store" not in r.get("Cache-Control", "")


def test_no_view_caches_a_response_per_user_without_the_user_in_the_key():
    """Static guard: the cache helpers that take a user id (profile) are not used by any view, and no view module
    uses cache_page. If this fails, key the new cache entry on the user id."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[1]
    offenders = []
    for path in root.rglob("*.py"):
        name = str(path)
        if "tests" in name or "migrations" in name or name.endswith("core/cache.py"):
            continue
        text = path.read_text(errors="ignore")
        if re.search(r"\bcache_page\b", text) or re.search(r"set_cache_user_profile|cache_user_profile", text):
            offenders.append(name)
    assert not offenders, offenders


def test_resume_export_refuses_another_users_resume():
    from apps.resume.models import Resume

    a, b = _user("p11-res-a@example.test"), _user("p11-res-b@example.test")
    resume = Resume.objects.create(user=a, title="A CV")
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(b)
    r = c.post("/api/v1/resume/export/", {"resume_id": str(resume.uuid), "format": "json"}, format="json")
    assert r.status_code in (403, 404)
    assert "A CV" not in r.content.decode()
    r = c.post("/api/v1/resume/export/", {"resume_id": str(uuid.uuid4()), "format": "json"}, format="json")
    assert r.status_code in (403, 404)


def test_candidate_cv_status_shows_only_the_callers_file():
    a, b = _user("p11-cv-a@example.test"), _user("p11-cv-b@example.test")
    from apps.career.models import CareerProfile

    CareerProfile.objects.get_or_create(user=a)
    ca = APIClient()
    ca.force_authenticate(a)
    cb = APIClient()
    cb.force_authenticate(b)
    assert cb.get("/api/v1/career/cv/status/").status_code in (200, 404)
    assert "p11-cv-a" not in cb.get("/api/v1/career/cv/status/").content.decode()
