"""Spec 01 task 1.3: custom roles, expiry, clone, preview, reverse lookup."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.models import AdminRoleAssignment, AuditEvent, CustomRole

User = get_user_model()
BASE = "/api/v1/admin-api/roles/"


def _u(email, role="jobseeker", superuser=False):
    u = User.objects.create_user(email=email, password=None, role=role)
    if superuser:
        u.is_superuser = True
        u.save(update_fields=["is_superuser"])
    return u


@pytest.fixture
def root():
    c = APIClient()
    u = _u("root-cr@example.test", superuser=True)
    c.force_authenticate(u)
    return c, u


@pytest.mark.django_db
def test_create_clone_update_preview(root):
    c, _ = root
    r = c.post(BASE + "custom/", {"name": "Reviewer", "permissions": ["jobs.moderate", "reports.view"],
                                  "reason": "new team"}, format="json")
    assert r.status_code == 201, r.content
    rid = r.json()["data"]["id"]
    assert AuditEvent.objects.filter(action="roles.custom.create").exists()

    r = c.patch(f"{BASE}custom/{rid}/", {"permissions": ["jobs.moderate"], "reason": "less"}, format="json")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["version"] == 2 and d["permissions"] == ["jobs.moderate"]
    assert CustomRole.objects.get(pk=rid).history[0]["permissions"] == ["jobs.moderate", "reports.view"]

    r = c.post(f"{BASE}custom/{rid}/clone/", {"name": "Reviewer 2", "reason": "copy"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["cloned_from"] == rid

    r = c.get(f"{BASE}custom/{rid}/preview/")
    assert r.status_code == 200
    assert r.json()["data"]["can_do"][0]["code"] == "jobs.moderate"


@pytest.mark.django_db
def test_unknown_permission_and_missing_reason_refused(root):
    c, _ = root
    assert c.post(BASE + "custom/", {"name": "X", "permissions": ["nope.nope"], "reason": "r"},
                  format="json").status_code == 400
    assert c.post(BASE + "custom/", {"name": "X", "permissions": ["jobs.moderate"]},
                  format="json").status_code == 400


@pytest.mark.django_db
def test_cannot_give_a_permission_you_do_not_hold():
    # A staff user with roles.manage via a custom role but without finance.refund
    boss = _u("boss-cr@example.test")
    role = CustomRole.objects.create(name="RM", permissions=["roles.manage", "roles.view", "jobs.moderate"])
    AdminRoleAssignment.objects.create(user=boss, role=f"custom:{role.pk}")
    c = APIClient()
    c.force_authenticate(boss)
    r = c.post(BASE + "custom/", {"name": "Too much", "permissions": ["finance.refund"], "reason": "x"},
               format="json")
    assert r.status_code == 400
    assert "do not hold" in r.json()["message"]


@pytest.mark.django_db
def test_custom_role_grants_only_its_permissions_and_expiry_ends_it(root):
    c, _ = root
    staff = _u("staff-cr@example.test")
    role = CustomRole.objects.create(name="Flags only", permissions=["system.flags"])
    r = c.post(BASE + "assignments/", {"user_id": staff.pk, "role": f"custom:{role.pk}", "reason": "t",
                                       "expires_at": (timezone.now() + timedelta(days=1)).isoformat()},
               format="json")
    assert r.status_code == 201, r.content
    assert rbac.has_admin_permission(staff, "system.flags")
    assert not rbac.has_admin_permission(staff, "jobs.moderate")

    AdminRoleAssignment.objects.filter(user=staff).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert not rbac.has_admin_permission(staff, "system.flags")


@pytest.mark.django_db
def test_inactive_custom_role_gives_nothing():
    staff = _u("staff-off@example.test")
    role = CustomRole.objects.create(name="Off", permissions=["system.flags"], active=False)
    AdminRoleAssignment.objects.create(user=staff, role=f"custom:{role.pk}")
    assert not rbac.has_admin_permission(staff, "system.flags")


@pytest.mark.django_db
def test_past_expiry_is_refused_on_grant(root):
    c, _ = root
    staff = _u("staff-past@example.test")
    r = c.post(BASE + "assignments/", {"user_id": staff.pk, "role": "analyst", "reason": "t",
                                       "expires_at": (timezone.now() - timedelta(days=1)).isoformat()},
               format="json")
    assert r.status_code == 400


@pytest.mark.django_db
def test_reverse_lookup_who_has_permission(root):
    c, _ = root
    staff = _u("holder@example.test")
    AdminRoleAssignment.objects.create(user=staff, role="finance_operator")
    r = c.get(f"{BASE}permissions/finance.refund/holders/")
    assert r.status_code == 200
    emails = {h["user_email"] for h in r.json()["data"]["holders"]}
    assert "holder@example.test" in emails and "root-cr@example.test" in emails
    assert c.get(f"{BASE}permissions/zzz/holders/").status_code == 404


@pytest.mark.django_db
def test_non_manager_cannot_write():
    c = APIClient()
    c.force_authenticate(_u("nobody-cr@example.test", role="admin"))  # level 2 has no roles.manage
    assert c.post(BASE + "custom/", {"name": "X", "permissions": ["jobs.moderate"], "reason": "r"},
                  format="json").status_code == 403


@pytest.mark.django_db
def test_seed_templates_is_idempotent_and_keeps_edits():
    call_command("seed_role_templates")
    n = CustomRole.objects.filter(is_template=True).count()
    assert n >= 8
    row = CustomRole.objects.get(name="Analyst")
    row.permissions = ["reports.view", "system.health"]
    row.save()
    call_command("seed_role_templates")
    assert CustomRole.objects.filter(is_template=True).count() == n
    assert CustomRole.objects.get(name="Analyst").permissions == ["reports.view", "system.health"]
