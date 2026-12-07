"""P01: console home tiles (permission per tile, 60 second cache per permission set, payments state)."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, AdminRoleAssignment, ApprovalRequest, FeatureFlag
from apps.core.admin_api_home import TILES

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/admin-api/home/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def admin():
    return User.objects.create_user(email="home-adm@example.test", password=None, role="admin")


def _tiles(user):
    r = _client(user).get(URL)
    assert r.status_code == 200, r.content
    return r.json()["data"]["tiles"]


def test_super_admin_sees_every_tile_with_its_module_link():
    boss = User.objects.create_user(email="home-boss@example.test", password=None, is_superuser=True)
    t = _tiles(boss)
    assert set(t) == set(TILES)
    assert t["users"]["module"] == "users" and t["approvals"]["module"] == "approvals"
    assert t["users"]["total"] >= 1 and t["users"]["new_7d"] >= 1


def test_admin_tiles_are_exactly_those_its_permissions_allow(admin):
    from apps.core import rbac

    allowed = rbac.user_permissions(admin)
    assert set(_tiles(admin)) == {k for k, (perm, _b, _m) in TILES.items() if perm in allowed}


def test_a_tile_needs_its_own_permission():
    mod = User.objects.create_user(email="home-mod@example.test", password=None)
    AdminRoleAssignment.objects.create(user=mod, role="job_moderator")
    t = _tiles(mod)
    assert set(t) == {"jobs"}  # job_moderator holds jobs.moderate but not users.view, finance.view, ...
    assert t["jobs"]["active"] == 0 and t["jobs"]["verified_pct"] is None


def test_candidate_is_refused():
    u = User.objects.create_user(email="home-c@example.test", password=None, role="jobseeker")
    assert _client(u).get(URL).status_code == 403
    assert APIClient().get(URL).status_code in (401, 403)


@override_settings(PAYMENTS_ENABLED=False)
def test_payments_off_is_reported():
    boss = User.objects.create_user(email="home-boss2@example.test", password=None, is_superuser=True)
    assert _tiles(boss)["payments"] == {"enabled": False, "module": "pricing"}


@override_settings(PAYMENTS_ENABLED=True)
def test_payments_on_is_reported():
    boss = User.objects.create_user(email="home-boss3@example.test", password=None, is_superuser=True)
    assert _tiles(boss)["payments"]["enabled"] is True


def test_counts_alerts_and_pending_approvals():
    admin = User.objects.create_user(email="home-boss4@example.test", password=None, is_superuser=True)
    from django.utils import timezone
    from datetime import timedelta

    AdminNotification.objects.create(category="health", severity="critical", title="x", dedupe_key="k1")
    AdminNotification.objects.create(category="health", severity="info", title="y", dedupe_key="k2", status="resolved")
    ApprovalRequest.objects.create(action="a", summary="s", expires_at=timezone.now() + timedelta(days=1))
    t = _tiles(admin)
    assert t["alerts"] == {"open": 1, "critical": 1, "module": "notifications"}
    assert t["approvals"]["pending"] == 1


def test_cached_for_everyone_with_the_same_permissions(admin):
    other = User.objects.create_user(email="home-adm2@example.test", password=None, role="admin")
    first = _tiles(admin)["users"]["total"]
    User.objects.create_user(email="home-new@example.test", password=None)
    assert _tiles(other)["users"]["total"] == first  # served from the 60 second cache, not recounted
    cache.clear()
    assert _tiles(other)["users"]["total"] == first + 1


def test_different_permission_sets_do_not_share_an_answer(admin):
    mod = User.objects.create_user(email="home-mod2@example.test", password=None)
    AdminRoleAssignment.objects.create(user=mod, role="job_moderator")
    _tiles(admin)
    assert set(_tiles(mod)) == {"jobs"}


def test_switch_off_refuses(admin):
    FeatureFlag.objects.update_or_create(key="admin_home_tiles", defaults={"label": "x", "is_enabled": False})
    assert _client(admin).get(URL).status_code == 403


def test_issues_tile_counts_open_issues_and_links_to_the_issue_center():
    from apps.monitoring.models import Issue

    boss = User.objects.create_user(email="home-boss5@example.test", password=None, is_superuser=True)
    Issue.objects.create(title="a", severity="critical", status="open")
    Issue.objects.create(title="b", severity="info", status="open")
    Issue.objects.create(title="c", severity="critical", status="fixed")
    assert TILES["issues"][0] == "system.health"
    assert _tiles(boss)["issues"] == {"open": 2, "critical": 1, "module": "issues"}


def test_revenue_tile_needs_finance_view_and_links_to_pricing():
    boss = User.objects.create_user(email="home-boss6@example.test", password=None, is_superuser=True)
    mod = User.objects.create_user(email="home-mod3@example.test", password=None)
    AdminRoleAssignment.objects.create(user=mod, role="job_moderator")
    assert TILES["revenue"][0] == "finance.view" and TILES["revenue"][2] == "pricing"
    tile = _tiles(boss)["revenue"]
    assert tile["module"] == "pricing" and tile["currency"] == "EGP" and tile["net_30d"] == 0
    assert "revenue" not in _tiles(mod)
