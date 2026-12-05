"""Spec 01 task 4: admin API for feature overrides."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core import flags
from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag, FeatureOverride

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _admin():
    u = User.objects.create_user(email="ov-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c


def _url(flag, extra=""):
    return f"/api/v1/admin-api/feature-flags/{flag.uuid}/overrides/{extra}"


@pytest.mark.django_db
def test_create_list_remove_with_audit_and_effect():
    c = _admin()
    flag = FeatureFlag.objects.get(key="rashid")
    target = User.objects.create_user(email="ov-target@example.test", password=None, role="jobseeker")
    body = {"scope_type": "user", "scope_id": str(target.pk), "enabled": False, "reason": "abuse"}
    r = c.post(_url(flag), body, format="json")
    assert r.status_code == 201, r.content
    assert flags.is_enabled("rashid", user=target) is False
    assert AuditEvent.objects.filter(action="flags.override.set", result="allowed").exists()

    r = c.get(_url(flag))
    assert r.status_code == 200 and len(r.json()["data"]["overrides"]) == 1

    oid = r.json()["data"]["overrides"][0]["id"]
    assert c.delete(_url(flag, f"{oid}/"), {}, format="json").status_code == 400  # reason needed
    assert c.delete(_url(flag, f"{oid}/"), {"reason": "ok again"}, format="json").status_code == 200
    assert flags.is_enabled("rashid", user=target) is True
    assert AuditEvent.objects.filter(action="flags.override.remove").exists()


@pytest.mark.django_db
def test_second_post_updates_the_same_row():
    c = _admin()
    flag = FeatureFlag.objects.get(key="voice")
    body = {"scope_type": "audience", "scope_id": "candidate", "enabled": False, "reason": "r"}
    assert c.post(_url(flag), body, format="json").status_code == 201
    body["enabled"] = True
    assert c.post(_url(flag), body, format="json").status_code == 201
    assert FeatureOverride.objects.filter(flag=flag).count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("patch,field", [
    ({"scope_type": "galaxy"}, "scope_type"),
    ({"scope_id": ""}, "scope_id"),
    ({"scope_type": "audience", "scope_id": "martians"}, "scope_id"),
    ({"enabled": "yes"}, "enabled"),
    ({"reason": ""}, "reason"),
    ({"expires_at": "tomorrow-ish"}, "expires_at"),
])
def test_validation(patch, field):
    c = _admin()
    flag = FeatureFlag.objects.get(key="voice")
    body = {"scope_type": "user", "scope_id": "1", "enabled": False, "reason": "r", **patch}
    r = c.post(_url(flag), body, format="json")
    assert r.status_code == 400 and r.json()["errors"]["field"] == field


@pytest.mark.django_db
def test_needs_system_flags_permission():
    flag = FeatureFlag.objects.get(key="voice")
    staff = User.objects.create_user(email="ov-analyst@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=staff, role="analyst")
    c = APIClient()
    c.force_authenticate(staff)
    assert c.get(_url(flag)).status_code == 403
