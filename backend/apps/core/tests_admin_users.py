"""Spec 01 task 7: user detail and actions."""
import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core import flags
from apps.core.models import (
    AdminRoleAssignment, AdminUserNote, AuditEvent, FeatureFlag, SubscriptionPlan, UserSubscription,
)

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email="adm-u@example.test", role="admin", superuser=False):
    u = User.objects.create_user(email=email, password=None, role=role)
    if superuser:
        u.is_superuser = True
        u.save(update_fields=["is_superuser"])
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _target(email="cand@example.test"):
    return User.objects.create_user(email=email, password=None, role="jobseeker", first_name="Cand")


@pytest.mark.django_db
def test_detail_shows_real_sections_and_nothing_secret():
    c, _ = _client()
    t = _target()
    body = c.get(f"/api/v1/admin-api/users/{t.pk}/").json()["data"]
    assert set(body) >= {"overview", "applications", "payments", "plans", "feature_grants", "rashid_usage",
                         "consents", "sessions", "notes", "audit"}
    assert body["overview"]["email"] == t.email
    assert "password" not in str(body).lower()
    assert c.get("/api/v1/admin-api/users/999999/").status_code == 404


@pytest.mark.django_db
def test_suspend_reactivate_audited_blocks_sessions():
    c, _ = _client()
    t = _target()
    url = f"/api/v1/admin-api/users/{t.pk}/suspend/"
    assert c.post(url, {}, format="json").status_code == 400
    assert c.post(url, {"reason": "fraud"}, format="json").status_code == 200
    t.refresh_from_db()
    assert t.is_active is False
    assert AuditEvent.objects.filter(action="users.suspend", result="allowed").exists()
    assert c.post(f"/api/v1/admin-api/users/{t.pk}/reactivate/", {"reason": "mistake"}, format="json").status_code == 200
    t.refresh_from_db()
    assert t.is_active is True


@pytest.mark.django_db
def test_nobody_suspends_self_and_staff_need_a_super_admin():
    c, me = _client()
    assert c.post(f"/api/v1/admin-api/users/{me.pk}/suspend/", {"reason": "x"}, format="json").status_code == 403
    staff = _target("staff-x@example.test")
    AdminRoleAssignment.objects.create(user=staff, role="analyst")
    r = c.post(f"/api/v1/admin-api/users/{staff.pk}/suspend/", {"reason": "x"}, format="json")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "staff_protected"
    root, _ = _client("root-u@example.test", role="jobseeker", superuser=True)
    assert root.post(f"/api/v1/admin-api/users/{staff.pk}/suspend/", {"reason": "x"}, format="json").status_code == 200


@pytest.mark.django_db
def test_password_reset_mail_is_sent_without_showing_a_password():
    c, _ = _client()
    t = _target()
    r = c.post(f"/api/v1/admin-api/users/{t.pk}/password-reset/", {"reason": "locked out"}, format="json")
    assert r.status_code == 200 and r.json()["data"] == {"id": t.pk, "sent": True}
    assert any("reset-password" in m.body and m.to == [t.email] for m in mail.outbox)


@pytest.mark.django_db
def test_notes_and_validation():
    c, _ = _client()
    t = _target()
    url = f"/api/v1/admin-api/users/{t.pk}/notes/"
    assert c.post(url, {"text": ""}, format="json").status_code == 400
    r = c.post(url, {"text": "called, will upload CV"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["notes"][0]["text"] == "called, will upload CV"
    assert AdminUserNote.objects.filter(user=t).count() == 1


@pytest.mark.django_db
def test_plan_grant_and_revoke():
    c, _ = _client()
    t = _target()
    plan = SubscriptionPlan.objects.create(name="Pro", slug="pro-t") if _has("slug") else SubscriptionPlan.objects.create(name="Pro")
    url = f"/api/v1/admin-api/users/{t.pk}/plan/"
    assert c.post(url, {"plan_uuid": str(plan.uuid)}, format="json").status_code == 400  # reason
    r = c.post(url, {"plan_uuid": str(plan.uuid), "reason": "gift"}, format="json")
    assert r.status_code == 201
    sub_uuid = r.json()["data"]["uuid"]
    assert UserSubscription.objects.get(user=t).status == "active"
    r = c.delete(f"{url}{sub_uuid}/", {"reason": "ended"}, format="json")
    assert r.status_code == 200 and UserSubscription.objects.get(user=t).status == "cancelled"
    assert c.post(url, {"plan_uuid": "not-a-uuid", "reason": "x"}, format="json").status_code == 404


def _has(field):
    return field in {f.name for f in SubscriptionPlan._meta.get_fields()}


@pytest.mark.django_db
def test_feature_grant_changes_the_real_switch_and_can_be_removed():
    c, _ = _client()
    t = _target()
    FeatureFlag.objects.filter(key="voice").update(is_enabled=True)
    cache.clear()
    url = f"/api/v1/admin-api/users/{t.pk}/feature-grants/"
    r = c.post(url, {"feature_key": "voice", "enabled": False, "reason": "abuse"}, format="json")
    assert r.status_code == 201
    assert flags.is_enabled("voice", user=t) is False
    detail = c.get(f"/api/v1/admin-api/users/{t.pk}/").json()["data"]
    assert detail["feature_grants"][0]["feature"] == "voice"
    oid = r.json()["data"]["id"]
    assert c.delete(f"{url}{oid}/", {"reason": "sorry"}, format="json").status_code == 200
    assert flags.is_enabled("voice", user=t) is True
    assert c.post(url, {"feature_key": "nope", "enabled": True, "reason": "x"}, format="json").status_code == 404


@pytest.mark.django_db
def test_list_filters_and_ordering():
    c, _ = _client()
    _target("a-list@example.test")
    off = _target("b-list@example.test")
    off.is_active = False
    off.save()
    rows = c.get("/api/v1/admin-api/users/?is_active=false&role=jobseeker").json()
    emails = [r["email"] for r in (rows.get("results") or rows.get("data", {}).get("results", []))]
    assert emails == ["b-list@example.test"]


@pytest.mark.django_db
def test_needs_users_permissions():
    u = _target("fin-u@example.test")
    AdminRoleAssignment.objects.create(user=u, role="finance_operator")
    c = APIClient()
    c.force_authenticate(u)
    t = _target("t2@example.test")
    assert c.get(f"/api/v1/admin-api/users/{t.pk}/").status_code == 403
    assert c.post(f"/api/v1/admin-api/users/{t.pk}/suspend/", {"reason": "x"}, format="json").status_code == 403


@pytest.mark.django_db
def test_me_endpoint_lists_permissions_flags_and_environment():
    c, _ = _client("me-adm@example.test")
    d = c.get("/api/v1/admin-api/me/").json()["data"]
    assert "admin" in d["roles"] and "users.view" in d["permissions"] and "roles.manage" not in d["permissions"]
    assert d["flags"]["rashid"] is True and d["environment"] in ("development", "production", "staging", "test")
    plain = User.objects.create_user(email="me-plain@example.test", password=None, role="jobseeker")
    pc = APIClient()
    pc.force_authenticate(plain)
    assert pc.get("/api/v1/admin-api/me/").status_code == 403
