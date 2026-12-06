"""P01: redirect manager (safe links, loops, audit rows, flag, public lookup)."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag, Redirect

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/redirects/"
PUBLIC = "/api/v1/core/redirects/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def flag_on():
    FeatureFlag.objects.update_or_create(key="redirects_manager", defaults={"label": "x", "is_enabled": True})


@pytest.fixture
def admin():
    return User.objects.create_user(email="rd-adm@example.test", password=None, role="admin")


def _make(admin, **over):
    body = {"source": "/old", "target": "/jobs", **over}
    return _client(admin).post(BASE, body, format="json")


def test_flag_off_refuses_admin_and_public_is_empty(admin):
    assert _client(admin).get(BASE).status_code == 403
    Redirect.objects.create(source="/x", target="/y")
    assert APIClient().get(PUBLIC).json()["data"]["redirects"] == []


def test_reviewer_without_publish_is_refused(flag_on):
    u = User.objects.create_user(email="rd-rev@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="content_reviewer")
    assert _client(u).post(BASE, {"source": "/a", "target": "/b"}, format="json").status_code == 403


def test_create_update_delete_are_audited(flag_on, admin):
    r = _make(admin)
    assert r.status_code == 201, r.content
    uid = r.json()["data"]["uuid"]
    p = _client(admin).patch(f"{BASE}{uid}/", {"target": "/companies", "status_code": 302}, format="json")
    assert p.status_code == 200 and p.json()["data"]["status_code"] == 302
    assert _client(admin).delete(f"{BASE}{uid}/").status_code == 200
    actions = list(AuditEvent.objects.filter(action__startswith="redirect.").values_list("action", flat=True))
    assert sorted(actions) == ["redirect.create", "redirect.delete", "redirect.update"]


@pytest.mark.parametrize("target", [
    "javascript:alert(1)", "//evil.example", "https://evil.example/x", "/x?next=https://evil.example",
    "mailto:a@b.c", "/a\\b",
])
def test_unsafe_or_external_targets_refused(flag_on, admin, target):
    assert _make(admin, target=target).status_code == 400


@pytest.mark.parametrize("source", ["old", "/api/v1/x", "/admin/x", "//x", "/a/../b", "/a b"])
def test_bad_sources_refused(flag_on, admin, source):
    assert _make(admin, source=source).status_code == 400


def test_loops_refused(flag_on, admin):
    assert _make(admin, source="/a", target="/b").status_code == 201
    assert _make(admin, source="/b", target="/a").json()["errors"]["code"] == "redirect_loop"
    assert _make(admin, source="/c", target="/c").status_code == 400


def test_duplicate_source_conflicts(flag_on, admin):
    assert _make(admin).status_code == 201
    assert _make(admin, target="/other").status_code == 409


def test_public_path_lookup_returns_only_the_match(flag_on, admin):
    Redirect.objects.create(source="/old", target="/jobs", status_code=301)
    Redirect.objects.create(source="/other", target="/companies")
    c = APIClient()
    assert [r["target"] for r in c.get(PUBLIC + "?path=/old/").json()["data"]["redirects"]] == ["/jobs"]
    assert c.get(PUBLIC + "?path=/old%3Futm=1").json()["data"]["redirects"][0]["source"] == "/old"
    assert c.get(PUBLIC + "?path=/missing").json()["data"]["redirects"] == []


def test_public_lists_only_active(flag_on, admin):
    Redirect.objects.create(source="/on", target="/jobs", status_code=301)
    Redirect.objects.create(source="/off", target="/jobs", is_active=False)
    rows = APIClient().get(PUBLIC).json()["data"]["redirects"]
    assert [r["source"] for r in rows] == ["/on"]
