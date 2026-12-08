"""Admin control plane home: KPI cards, one card per visible area, quick links, role filtering, real counts."""
import re
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.urls import reverse

from apps.core import rbac
from apps.core.models import AdminNotification, AdminRoleAssignment, ApprovalRequest

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _settings():
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _staff(email, *, superuser=False, role=None):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if role:
        AdminRoleAssignment.objects.create(user=u, role=role)
    return u


def _home(user, **extra):
    c = Client()
    c.force_login(user)
    return c.get(reverse("admin:index"), **extra)


def _areas(html):
    return re.findall(r'data-area="([a-z]+)"', html)


@pytest.fixture
def boss(db):
    return _staff("dash-boss@example.test", superuser=True)


@pytest.fixture
def moderator(db):
    return _staff("dash-mod@example.test", role="job_moderator")


def test_super_admin_sees_every_area_in_order_and_the_header(boss):
    r = _home(boss)
    assert r.status_code == 200
    html = r.content.decode()
    assert _areas(html) == ["users", "jobs", "companies", "payments", "legal", "ai", "monitoring", "settings"]
    assert 'data-testid="admin-home"' in html


def test_job_moderator_sees_only_its_areas_and_no_payments(moderator):
    r = _home(moderator)
    assert r.status_code == 200
    areas = _areas(r.content.decode())
    assert "jobs" in areas
    assert "payments" not in areas and "legal" not in areas
    assert reverse("admin:payments_finance") not in r.content.decode()


def test_no_area_card_for_an_area_without_visible_items(moderator):
    from apps.core.admin_upgrade import sidebar_navigation

    r = _home(moderator)
    req = mock.Mock(user=moderator)
    shown = {g["title"] for g in sidebar_navigation(r.wsgi_request) if g.get("separator")}
    assert len(_areas(r.content.decode())) == len(shown)
    for card in r.context["area_cards"]:
        assert card["items"]


def test_counts_match_the_database(boss):
    from django.core.cache import cache
    from django.utils import timezone

    from apps.core.admin_notifications import CATEGORIES, raise_notification

    cache.clear()
    raise_notification(category=CATEGORIES[0], severity="warning", title="First alert", dedupe_key="dash-1")
    raise_notification(category=CATEGORIES[0], severity="critical", title="Second alert", dedupe_key="dash-2")
    r = _home(boss)
    links = {q["title"]: q for q in r.context["quick_links"]}
    assert AdminNotification.objects.filter(status="open").count() == 2
    assert links["Open alerts"]["count"] == 2
    pending = ApprovalRequest.objects.filter(status="pending", expires_at__gt=timezone.now()).count()
    assert links["Approvals waiting"]["count"] == pending
    user_card = next(c for c in r.context["cards"] if c["icon"] == "group")
    assert user_card["value"] == User.objects.count()


def test_quick_links_only_for_pages_the_role_may_open(boss, moderator):
    from apps.core.models import FeatureFlag

    # The security centre is gated by its console switch (off by default); a quick link shows only when it is on.
    FeatureFlag.objects.update_or_create(key="security_console", defaults={"label": "Security console", "is_enabled": True})
    boss_titles = {q["title"] for q in _home(boss).context["quick_links"]}
    assert {"Go-live checks", "Security centre", "Finance overview", "Scraper operations"} <= boss_titles
    mod_titles = {q["title"] for q in _home(moderator).context["quick_links"]}
    assert "Finance overview" not in mod_titles and "Security centre" not in mod_titles


def test_arabic_home_is_rtl(boss):
    r = _home(boss, HTTP_ACCEPT_LANGUAGE="ar")
    assert r.status_code == 200
    html = r.content.decode()
    assert 'dir="rtl"' in html or 'lang="ar"' in html
