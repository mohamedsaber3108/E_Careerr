"""Admin page gate (spec 01 req 1.2): a page shows only when its flag is on, the user holds its code and its health
probe passes. Off flag -> 404 and no sidebar entry; no code -> 403 and no entry; probe down -> 503 and no entry."""
from unittest import mock

import pytest
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse

from apps.core import rbac
from apps.core.admin_gates import module_visible, table_probe
from apps.core.admin_upgrade import sidebar_navigation
from apps.core.models import AdminRoleAssignment, CustomRole, FeatureFlag

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _settings():
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


@pytest.fixture(autouse=True)
def _no_slow_probes():
    with mock.patch("apps.core.admin_pages_ops._celery_queues", return_value=[]), \
            mock.patch("apps.core.admin_api_health._live_checks",
                       return_value=[{"name": "Database", "status": "healthy", "message": "ok"}]):
        yield


def _user(email, *, superuser=False, perms=None):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if perms is not None:
        r = CustomRole.objects.create(name=f"limited-{email}", permissions=perms)
        AdminRoleAssignment.objects.create(user=u, role=f"{rbac.CUSTOM_PREFIX}{r.pk}")
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss():
    return _user("gate-boss@example.test", superuser=True)


def _set_flag(key, on):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})


def _links(user):
    request = RequestFactory().get("/admin/")
    request.user = user
    return {i["link"] for g in sidebar_navigation(request) for i in g["items"]}


# (url name, flag key, flag default when no row, permission code the page needs)
FLAGGED = [("admin:cms_preview", "cms_console", False, "content.review"),
           ("admin:security_centre", "security_console", False, "audit.view"),
           ("admin:analytics_candidate", "analytics_console", True, "reports.view")]


@pytest.mark.parametrize("name,flag,_default,_code", FLAGGED)
def test_flag_off_gives_404_and_hides_the_page(boss, name, flag, _default, _code):
    _set_flag(flag, False)
    assert _client(boss).get(reverse(name)).status_code == 404
    assert reverse(name) not in _links(boss)


@pytest.mark.parametrize("name,flag,_default,_code", FLAGGED)
def test_flag_on_opens_and_lists_the_page(boss, name, flag, _default, _code):
    _set_flag(flag, True)
    assert _client(boss).get(reverse(name)).status_code == 200
    assert reverse(name) in _links(boss)


@pytest.mark.parametrize("name,flag,default,_code", FLAGGED)
def test_a_missing_flag_row_follows_the_old_registry_default(boss, name, flag, default, _code):
    """Flags that default OFF in moduleRegistry.ts (flagOffByDefault) stay off until a row turns them on."""
    FeatureFlag.objects.filter(key=flag).delete()
    from apps.core.flags import clear_cache

    clear_cache(flag)
    assert (_client(boss).get(reverse(name)).status_code == 200) is default
    assert (reverse(name) in _links(boss)) is default


@pytest.mark.parametrize("name,flag,_default,code", FLAGGED)
def test_no_code_gives_403_and_hides_the_page(name, flag, _default, code):
    _set_flag(flag, True)
    limited = _user("gate-limited@example.test", perms=["django_admin.access"])
    assert _client(limited).get(reverse(name)).status_code == 403
    assert reverse(name) not in _links(limited)


def _break(monkeypatch, label):
    real = django_apps.get_model

    def fake(model_label, *a, **kw):
        if model_label == label:
            raise LookupError("probe down")
        return real(model_label, *a, **kw)

    monkeypatch.setattr(django_apps, "get_model", fake)


@pytest.mark.parametrize("name,label", [("admin:ops_approvals", "core.ApprovalRequest"),
                                        ("admin:ops_notifications", "core.AdminNotification"),
                                        ("admin:ai_config", "intelligence.AIGatewayConfig"),
                                        ("admin:payments_finance", "payments.Payment")])
def test_probe_down_gives_503_and_hides_the_page(boss, monkeypatch, name, label):
    assert reverse(name) in _links(boss)
    _break(monkeypatch, label)
    assert _client(boss).get(reverse(name)).status_code == 503
    assert reverse(name) not in _links(boss)
    monkeypatch.undo()
    assert _client(boss).get(reverse(name)).status_code == 200
    assert reverse(name) in _links(boss)


def test_cms_editor_follows_the_cms_gate(boss):
    from apps.core.models_cms import CmsBlock

    block = CmsBlock.objects.create(page="home", key="hero", title="Hero", created_by=boss)
    url = reverse("admin:core_cmsblock_editor", args=[block.uuid])
    _set_flag("cms_console", False)
    assert _client(boss).get(url).status_code == 404
    _set_flag("cms_console", True)
    assert _client(boss).get(url).status_code == 200


def test_module_visible_reasons(boss):
    request = RequestFactory().get("/admin/")
    request.user = boss
    _set_flag("cms_console", False)
    assert module_visible(request, flag="cms_console") == (False, "flag_off")
    assert module_visible(request, flag="cms_console", flag_default=False) == (False, "flag_off")
    assert module_visible(request, code="reports.view") == (True, "")
    assert module_visible(request, probe=lambda: False) == (False, "unhealthy")

    def boom():
        raise RuntimeError("down")

    assert module_visible(request, probe=boom) == (False, "unhealthy")
    assert module_visible(request, probe=table_probe("core.AuditEvent")) == (True, "")
    assert module_visible(request, probe=table_probe("core.NoSuchModel"))[1] == "unhealthy"


def test_health_page_shows_a_dash_not_zero_when_the_probes_cannot_run(boss):
    with mock.patch("apps.core.admin_api_health.SystemHealthSummaryView.get", side_effect=RuntimeError("x")):
        r = _client(boss).get(reverse("admin:ops_health"))
    assert r.status_code == 200
    assert ("Open health and security alerts", "-") in [(str(k), v) for k, v in r.context["facts"]]


def test_ai_draft_preview_is_readable_fields_not_a_dict(boss):
    from apps.core import approvals
    from apps.core.admin_pages_ops import readable_preview

    fields = readable_preview({"kind": "fields", "fields": {"subject_en": "Hello", "body_ar": "مرحبا"}})
    assert fields["fields"] == [("Subject (English)", "Hello"), ("Message (Arabic)", "مرحبا")]
    text = readable_preview({"kind": "text", "title": "Engineer", "language": "en", "before": "old", "after": "new",
                             "model": "m1"})
    assert text["before"] == "old" and text["after"] == "new" and ("Model", "m1") in [(str(a), b) for a, b in text["fields"]]
    assert readable_preview({"kind": "pairs", "pairs": [{"before": "a", "after": "ب"}]})["pairs"] == [("a", "ب")]
    assert readable_preview({"kind": "unavailable"})["kind"] == "unavailable"
    assert readable_preview(None) is None
    assert approvals.ACTIONS  # the registry the page reads is loaded


def test_approvals_page_renders_the_preview_without_a_raw_dict(boss):
    from apps.analytics.models import WinbackDraft
    from apps.analytics.winback import ACTION
    from apps.core import approvals

    maker = _user("gate-maker@example.test", superuser=True)
    draft = WinbackDraft.objects.create(kind=next(iter(dict(WinbackDraft.KINDS))), subject_en="Hello there",
                                        body_en="Come back soon", subject_ar="أهلا", body_ar="عد قريبا")
    approvals.create_request(user=maker, action=ACTION, payload={"draft_id": draft.pk}, summary="Win-back test")
    html = _client(boss).get(reverse("admin:ops_approvals")).content.decode()
    assert "Hello there" in html and "Come back soon" in html
    assert "{'kind'" not in html and "&#x27;kind&#x27;" not in html and "'fields'" not in html
