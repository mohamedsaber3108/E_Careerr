"""Spec 01 task 4: a switched-off feature is refused by the backend (not only hidden)."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag, FeatureOverride

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _switch(key, on):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})


def _client(role="jobseeker", email="enf@example.test"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _is_flag_refusal(r):
    return r.status_code == 403 and r.json().get("errors", {}).get("code") == "feature_disabled"


# (flag, method, url, role)
CASES = [
    ("rashid", "get", "/api/v1/rashid/conversations/", "jobseeker"),
    ("rashid", "get", "/api/v1/rashid/profile/", "jobseeker"),
    ("recommendations", "get", "/api/v1/career/recommendations/", "jobseeker"),
    ("recommendations", "get", "/api/v1/search/recommendations/", "jobseeker"),
    ("recommendations", "get", "/api/v1/profile/recommendations/", "jobseeker"),
    ("checkout", "post", "/api/v1/payments/checkout/", "jobseeker"),
    ("checkout", "post", "/api/v1/payments/mpgs/session/", "jobseeker"),
    ("admin_agent", "post", "/api/v1/admin-api/copilot/chat/", "admin"),
]


@pytest.mark.django_db
@pytest.mark.parametrize("flag,method,url,role", CASES)
def test_switched_off_feature_is_refused(flag, method, url, role, settings):
    if flag == "checkout":
        # With PAYMENTS_ENABLED off every pay endpoint answers 503 payments_disabled first (P09); turn it on so this
        # test still proves the `checkout` switch itself refuses.
        settings.PAYMENTS_ENABLED = True
    c, _ = _client(role)
    _switch(flag, False)
    r = getattr(c, method)(url, {}, format="json") if method == "post" else getattr(c, method)(url)
    assert _is_flag_refusal(r), (flag, url, r.status_code, r.content[:200])


@pytest.mark.django_db
@pytest.mark.parametrize("flag,method,url,role", CASES)
def test_switched_on_feature_is_not_blocked_by_the_switch(flag, method, url, role):
    c, _ = _client(role, email="on-" + flag + "@example.test")
    _switch(flag, True)
    r = getattr(c, method)(url, {}, format="json") if method == "post" else getattr(c, method)(url)
    assert not _is_flag_refusal(r), (flag, url)


@pytest.mark.django_db
def test_quick_apply_and_voice_are_gated():
    c, _ = _client()
    _switch("assisted_apply", False)
    _switch("voice", False)
    import uuid

    for url in (f"/api/v1/employer/quick-apply/{uuid.uuid4()}/prepare/",
                f"/api/v1/employer/quick-apply/{uuid.uuid4()}/record/"):
        assert _is_flag_refusal(c.post(url, {}, format="json")), url
    assert _is_flag_refusal(c.post("/api/v1/interviews/1/voice-answer/", {}, format="multipart"))


@pytest.mark.django_db
def test_override_off_for_one_user_blocks_only_that_user():
    f = FeatureFlag.objects.get(key="recommendations")
    c1, u1 = _client(email="o1@example.test")
    c2, u2 = _client(email="o2@example.test")
    FeatureOverride.objects.create(flag=f, scope_type="user", scope_id=str(u1.pk), enabled=False)
    assert _is_flag_refusal(c1.get("/api/v1/career/recommendations/"))
    assert not _is_flag_refusal(c2.get("/api/v1/career/recommendations/"))


@pytest.mark.django_db
def test_scraping_tasks_skip_when_switched_off():
    from apps.scraper.tasks import scrape_all_sources, scrape_single_source

    _switch("scraping", False)
    assert scrape_all_sources.run() == {"skipped": "feature_disabled"}
    assert scrape_single_source("00000000-0000-0000-0000-000000000000") == {"skipped": "feature_disabled"}
