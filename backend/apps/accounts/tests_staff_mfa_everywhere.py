"""P01 (AUDIT 12.1 for staff): with the staff MFA rule on, every staff role is refused on every admin API route until
an authenticator is enrolled. Only the enrolment routes (under /auth/mfa/, not admin-api) stay open."""
import json

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient

from apps.core import admin_urls, rbac
from apps.core.models import AdminRoleAssignment, CustomRole
from apps.core.tests.test_route_permissions import _fill
from apps.payments import urls as payment_urls

User = get_user_model()
pytestmark = pytest.mark.django_db

# Admin routes that are intentionally reachable before MFA is set up. None: enrolment lives under /auth/mfa/.
OPEN_BEFORE_MFA: set[str] = set()


def _routes():
    out = []
    for p in admin_urls.urlpatterns:
        out.append("/api/v1/admin-api/" + _fill(str(p.pattern)))
    for p in payment_urls.urlpatterns:
        if str(p.pattern).startswith("admin/"):
            out.append("/api/v1/payments/" + _fill(str(p.pattern)))
    return sorted(set(out))


ROUTES = _routes()
ROLES = [r for r in rbac.ROLE_BUNDLES if r not in ("super_admin", "admin")]


def _staff(role: str):
    if role == "super_admin":
        return User.objects.create_user(email="mfa-super@example.test", password=None, is_superuser=True)
    if role == "admin":
        return User.objects.create_user(email="mfa-admin@example.test", password=None, role="admin")
    u = User.objects.create_user(email=f"mfa-{role}@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role=role)
    return u


def _code(resp) -> str:
    try:
        body = resp.json()
    except Exception:
        return ""
    return json.dumps(body)


@override_settings(ADMIN_MFA_REQUIRED=True)
@pytest.mark.parametrize("role", ["super_admin", "admin", *ROLES])
def test_a_staff_role_without_a_device_is_refused_on_every_admin_route(role, monkeypatch):
    from apps.core import flags

    # Switch every feature on so the answer comes from the staff rules, not from a switched-off feature.
    monkeypatch.setattr(flags, "is_enabled", lambda *a, **k: True)
    user = _staff(role)
    assert rbac.user_roles(user), role
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(user)  # a signed-in session with no mfa claim and no enrolled device
    leaks = []
    for url in ROUTES:
        if url in OPEN_BEFORE_MFA:
            continue
        for method in ("get", "post"):
            r = getattr(c, method)(url, data="{}", content_type="application/json") if method == "post" else c.get(url)
            if r.status_code == 405:
                continue
            if not (r.status_code == 403 and "mfa_enroll_required" in _code(r)):
                leaks.append((method.upper(), url, r.status_code))
    assert not leaks, f"{role} got through without MFA: {leaks[:8]}"


@override_settings(ADMIN_MFA_REQUIRED=True)
def test_a_custom_role_is_refused_without_a_device_too():
    role = CustomRole.objects.create(name="Reader", permissions=["users.view", "audit.view"])
    u = User.objects.create_user(email="mfa-custom@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role=f"custom:{role.pk}")
    c = APIClient()
    c.force_authenticate(u)
    r = c.get("/api/v1/admin-api/audit/")
    assert r.status_code == 403 and "mfa_enroll_required" in _code(r)


@override_settings(ADMIN_MFA_REQUIRED=True)
def test_a_device_without_an_mfa_session_is_asked_for_a_code_and_enrolment_stays_reachable():
    from apps.accounts.models_mfa import StaffMFA

    u = _staff("super_admin")
    from django.utils import timezone

    StaffMFA.objects.create(user=u, secret="x" * 32, confirmed_at=timezone.now())
    c = APIClient()
    c.force_authenticate(u)
    r = c.get("/api/v1/admin-api/audit/")
    assert r.status_code == 403 and "mfa_required" in _code(r)
    # the enrolment and sign-in routes are not admin-api routes, so they are never gated by this rule
    assert not any(u.startswith("/api/v1/auth/mfa/") for u in ROUTES)
    assert c.get("/api/v1/auth/mfa/status/").status_code in (200, 404, 405)


def test_production_turns_the_rule_on_by_default():
    import pathlib

    text = (pathlib.Path(__file__).resolve().parents[2] / "config/settings/production.py").read_text()
    assert 'ADMIN_MFA_REQUIRED = config("ADMIN_MFA_REQUIRED", default=True' in text
