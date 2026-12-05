"""A-01 (B7a): permission catalogue, role bundles, assignments, gates."""
import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.models import AdminRoleAssignment

User = get_user_model()
ADMIN_PATH = "/" + settings.ADMIN_URL.lstrip("/")


def _user(email, role="jobseeker", staff=False, superuser=False):
    u = User.objects.create_user(email=email, password=None, role=role)
    u.is_staff = staff
    u.is_superuser = superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    return u


def test_every_bundle_uses_known_permissions():
    for role, (_level, _label, perms) in rbac.ROLE_BUNDLES.items():
        assert set(perms) <= set(rbac.PERMISSIONS), role


def test_only_super_admin_manages_roles_and_ai():
    holders = {r for r, (_l, _n, p) in rbac.ROLE_BUNDLES.items() if "roles.manage" in p}
    assert holders == {"super_admin"}
    assert "ai.manage" not in rbac.ROLE_BUNDLES["admin"][2]


def test_unknown_permission_code_is_an_error():
    with pytest.raises(KeyError):
        rbac.HasAdminPermission("no.such")


@pytest.mark.django_db
def test_role_admin_holds_level2_bundle_without_rows():
    u = _user("a01-admin@example.test", role="admin")
    assert rbac.user_roles(u) == {"admin"}
    assert rbac.has_admin_permission(u, "jobs.import")
    assert not rbac.has_admin_permission(u, "roles.manage")


@pytest.mark.django_db
def test_superuser_holds_super_admin():
    u = _user("a01-root@example.test", superuser=True)
    assert "super_admin" in rbac.user_roles(u)
    assert rbac.has_admin_permission(u, "roles.manage")


@pytest.mark.django_db
def test_assignment_gives_only_that_bundle():
    u = _user("a01-mod@example.test")
    AdminRoleAssignment.objects.create(user=u, role="job_moderator")
    assert rbac.has_admin_permission(u, "jobs.moderate")
    assert not rbac.has_admin_permission(u, "finance.refund")
    assert not rbac.has_admin_permission(u, "django_admin.access")


@pytest.mark.django_db
def test_unknown_role_string_in_a_row_gives_nothing():
    u = _user("a01-bogus@example.test", staff=True)
    AdminRoleAssignment.objects.create(user=u, role="root")
    assert rbac.user_roles(u) == set()
    assert rbac.user_permissions(u) == set()


@pytest.mark.django_db
def test_inactive_user_holds_nothing():
    u = _user("a01-off@example.test", role="admin")
    u.is_active = False
    u.save(update_fields=["is_active"])
    assert rbac.user_permissions(u) == set()


@pytest.mark.django_db
def test_staff_without_role_is_sent_to_the_admin_login(client):
    u = _user("a01-staff@example.test", staff=True)
    client.force_login(u)
    resp = client.get(ADMIN_PATH)
    assert resp.status_code == 302
    assert "login" in resp["Location"]


@pytest.mark.django_db
def test_admin_role_staff_passes_the_django_admin_gate(rf):
    # The gate itself; the admin page render needs collected static files,
    # which the test settings do not build.
    u = _user("a01-staffadmin@example.test", role="admin", staff=True)
    request = rf.get(ADMIN_PATH)
    request.user = u
    assert rbac.admin_site_has_permission(request) is True


@pytest.mark.django_db
def test_admin_role_without_is_staff_cannot_open_django_admin(rf):
    u = _user("a01-nostaff@example.test", role="admin", staff=False)
    request = rf.get(ADMIN_PATH)
    request.user = u
    assert rbac.admin_site_has_permission(request) is False


@pytest.mark.django_db
def test_template_download_needs_the_import_permission():
    url = "/api/v1/admin-api/jobs/template/"
    staff_only = APIClient()
    staff_only.force_authenticate(_user("a01-t1@example.test", staff=True))
    assert staff_only.get(url).status_code == 403
    moderator = _user("a01-t2@example.test")
    AdminRoleAssignment.objects.create(user=moderator, role="job_moderator")
    ok = APIClient()
    ok.force_authenticate(moderator)
    assert ok.get(url).status_code == 200
