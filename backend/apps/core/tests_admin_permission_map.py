"""Spec 01 task 1.2: IsAdminRole endpoints are decided by the permission catalogue."""
import pytest
from django.contrib.auth import get_user_model
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.models import AdminRoleAssignment
from apps.core.permissions import IsAdminRole

User = get_user_model()


def _walk(patterns):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns)
        elif isinstance(p, URLPattern):
            yield p


def _is_admin_role_views():
    seen = {}
    for p in _walk(get_resolver().url_patterns):
        cb = p.callback
        cls = getattr(cb, "cls", None)
        if cls is None:
            continue
        if IsAdminRole in (getattr(cls, "permission_classes", None) or []):
            seen[f"{cls.__module__}.{cls.__name__}"] = cls
    return seen


def test_catalogue_codes_in_tables_exist():
    for code in list(rbac.VIEW_PERMISSIONS.values()) + list(rbac.MODULE_PERMISSIONS.values()):
        assert code in rbac.PERMISSIONS, code


def test_every_mapped_code_is_in_the_level2_bundle():
    level2 = set(rbac.ROLE_BUNDLES["admin"][2])
    for code in set(rbac.VIEW_PERMISSIONS.values()) | set(rbac.MODULE_PERMISSIONS.values()):
        assert code in level2, f"{code} would lock out role=admin users"


def test_no_admin_role_view_is_unmapped():
    missing = []
    for key, cls in _is_admin_role_views().items():
        if key not in rbac.VIEW_PERMISSIONS and cls.__module__ not in rbac.MODULE_PERMISSIONS:
            missing.append(key)
    assert not missing, f"IsAdminRole views without a permission entry: {missing}"


def _user(email, role="jobseeker"):
    return User.objects.create_user(email=email, password=None, role=role)


@pytest.mark.django_db
def test_role_admin_still_reaches_finance_and_flags():
    admin = _user("map-admin@example.test", role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    assert c.get("/api/v1/admin-api/feature-flags/").status_code == 200
    assert c.get("/api/v1/payments/admin/overview/").status_code == 200


@pytest.mark.django_db
def test_staff_with_narrow_role_reaches_only_its_screens():
    staff = _user("map-fin@example.test", role="jobseeker")
    AdminRoleAssignment.objects.create(user=staff, role="finance_operator")
    c = APIClient()
    c.force_authenticate(staff)
    assert c.get("/api/v1/payments/admin/overview/").status_code == 200
    assert c.get("/api/v1/admin-api/feature-flags/").status_code == 403
    assert c.get("/api/v1/admin-api/users/").status_code == 403


@pytest.mark.django_db
def test_plain_user_and_anonymous_are_refused():
    c = APIClient()
    assert c.get("/api/v1/admin-api/feature-flags/").status_code in (401, 403)
    c.force_authenticate(_user("map-plain@example.test"))
    assert c.get("/api/v1/admin-api/feature-flags/").status_code == 403
