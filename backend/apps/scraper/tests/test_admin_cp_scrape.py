"""Admin control plane, scraper operations: resume-all, stop-all, immutable defence in depth."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import reverse

from apps.core.models import AdminRoleAssignment, AuditEvent, CustomRole, FeatureFlag

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _settings():
    cache.clear()
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _client(email, permissions=None, superuser=False):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if permissions is not None:
        role = CustomRole.objects.create(name=f"r-{email}", permissions=["django_admin.access", *permissions])
        AdminRoleAssignment.objects.create(user=u, role=f"custom:{role.pk}", granted_by=u, reason="test")
    c = Client()
    c.force_login(u)
    return c


def _flag(enabled):
    FeatureFlag.objects.update_or_create(key="scraping", defaults={
        "label": "Scraping", "category": "scraping", "is_enabled": enabled})


URL = lambda: reverse("admin:source_action", kwargs={"key": "resume_all"})  # noqa: E731


@pytest.mark.django_db
def test_resume_forbidden_without_code():
    _flag(False)
    c = _client("viewer@example.test", ["sources.view"])
    assert c.get(URL()).status_code == 403
    assert c.post(URL(), {"reason": "back on"}).status_code == 403
    assert FeatureFlag.objects.get(key="scraping").is_enabled is False


@pytest.mark.django_db
def test_resume_needs_reason():
    _flag(False)
    c = _client("ops@example.test", ["sources.view", "sources.stop_all"])
    assert c.post(URL(), {"reason": ""}).status_code == 400
    assert FeatureFlag.objects.get(key="scraping").is_enabled is False


@pytest.mark.django_db
def test_resume_turns_flag_on_and_audits():
    from apps.core.flags import is_enabled

    _flag(False)
    assert is_enabled("scraping", default=True) is False
    c = _client("ops2@example.test", ["sources.view", "sources.stop_all"])
    assert c.get(URL()).status_code == 200
    r = c.post(URL(), {"reason": "incident over"})
    assert r.status_code == 302
    assert FeatureFlag.objects.get(key="scraping").is_enabled is True
    assert is_enabled("scraping", default=False) is True
    ev = AuditEvent.objects.filter(action="sources.resume_all").get()
    assert ev.target == "scraping"


@pytest.mark.django_db
def test_operations_page_shows_resume_only_when_stopped():
    c = _client("ops3@example.test", ["sources.view", "sources.stop_all"])
    _flag(False)
    page = c.get(reverse("admin:scraper_operations"))
    assert page.status_code == 200 and b"resume-all" in page.content
    _flag(True)
    page = c.get(reverse("admin:scraper_operations"))
    assert b"resume-all" not in page.content


@pytest.mark.django_db
def test_resume_asks_step_up_when_stale(monkeypatch):
    from apps.core import admin_stepup

    _flag(False)
    c = _client("ops4@example.test", ["sources.view", "sources.stop_all"])
    monkeypatch.setattr(admin_stepup, "is_fresh", lambda request: False)
    r = c.post(URL(), {"reason": "ok now"})
    assert r.status_code == 200
    assert FeatureFlag.objects.get(key="scraping").is_enabled is False
    assert AuditEvent.objects.filter(action="sources.resume_all").count() == 0


def test_defence_in_depth_models_are_immutable():
    from django.apps import apps

    from apps.core.admin_upgrade import is_immutable

    for label in ("users.RecommendationFeedback", "notifications.CampaignSend", "notifications.CampaignDelivery",
                  "career.OnboardingProgress", "career.CareerBrain", "career.CoverLetter"):
        assert is_immutable(apps.get_model(label)), label
