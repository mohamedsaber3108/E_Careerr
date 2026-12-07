"""P01: per-user explicit permission denies (override role grants; API rules; audit)."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag, StaffPermissionDeny

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/roles/denies/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def flag_on():
    FeatureFlag.objects.update_or_create(key="staff_permission_denies", defaults={"label": "x", "is_enabled": True})


@pytest.fixture
def boss():
    return User.objects.create_user(email="deny-boss@example.test", password=None, is_superuser=True)


@pytest.fixture
def other_boss():
    return User.objects.create_user(email="deny-boss2@example.test", password=None, is_superuser=True)


@pytest.fixture
def mod():
    u = User.objects.create_user(email="deny-mod@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="job_moderator")
    return u


def test_deny_removes_a_role_granted_permission(mod):
    assert rbac.has_admin_permission(mod, "jobs.moderate")
    StaffPermissionDeny.objects.create(user=mod, permission="jobs.moderate", reason="under review")
    assert not rbac.has_admin_permission(mod, "jobs.moderate")
    assert rbac.has_admin_permission(mod, "jobs.import")  # other grants stay


def test_expired_deny_does_not_apply(mod):
    StaffPermissionDeny.objects.create(user=mod, permission="jobs.moderate", reason="x y z",
                                       expires_at=timezone.now() - timedelta(minutes=1))
    assert rbac.has_admin_permission(mod, "jobs.moderate")


def test_deny_beats_a_custom_role_and_admin_role(boss):
    StaffPermissionDeny.objects.create(user=boss, permission="pricing.manage", reason="separation of duties")
    assert not rbac.has_admin_permission(boss, "pricing.manage")
    assert rbac.has_admin_permission(boss, "roles.manage")


def test_denied_user_is_refused_by_permission_classes_and_isadminrole_views(mod):
    c = _client(mod)
    assert c.get("/api/v1/admin-api/roles/custom/").status_code == 403  # mod has no roles.view anyway
    verification = "/api/v1/admin-api/verification/00000000-0000-0000-0000-000000000000/"
    assert c.get(verification).status_code != 403  # VerificationResultView maps to jobs.moderate
    StaffPermissionDeny.objects.create(user=mod, permission="jobs.moderate", reason="under review")
    assert c.get(verification).status_code == 403


def test_holders_list_drops_denied_users(flag_on, boss, mod):
    StaffPermissionDeny.objects.create(user=mod, permission="jobs.moderate", reason="under review")
    r = _client(boss).get("/api/v1/admin-api/roles/permissions/jobs.moderate/holders/")
    assert mod.pk not in [h["user_id"] for h in r.json()["data"]["holders"]]


def test_api_flag_off_refuses(boss):
    assert _client(boss).get(BASE).status_code == 403


def test_create_list_and_remove_are_audited(flag_on, boss, mod):
    c = _client(boss)
    r = c.post(BASE, {"user_id": mod.pk, "permission": "jobs.moderate", "reason": "access review"}, format="json")
    assert r.status_code == 201, r.content
    assert not rbac.has_admin_permission(mod, "jobs.moderate")
    assert [d["permission"] for d in c.get(BASE + f"?user_id={mod.pk}").json()["data"]["results"]] == ["jobs.moderate"]
    did = r.json()["data"]["id"]
    assert c.delete(f"{BASE}{did}/", {"reason": "review done"}, format="json").status_code == 200
    assert rbac.has_admin_permission(mod, "jobs.moderate")
    actions = sorted(AuditEvent.objects.filter(action__startswith="roles.deny.").values_list("action", flat=True))
    assert actions == ["roles.deny.remove", "roles.deny.set"]


def test_setting_again_updates_instead_of_duplicating(flag_on, boss, mod):
    c = _client(boss)
    body = {"user_id": mod.pk, "permission": "jobs.import", "reason": "first"}
    assert c.post(BASE, body, format="json").status_code == 201
    assert c.post(BASE, {**body, "reason": "second"}, format="json").status_code == 200
    assert StaffPermissionDeny.objects.filter(user=mod).count() == 1


@pytest.mark.parametrize("body", [
    {"user_id": 1, "permission": "nope.nope", "reason": "abc"},
    {"permission": "jobs.moderate", "reason": "abc"},
    {"user_id": 1, "permission": "jobs.moderate", "reason": ""},
    {"user_id": 1, "permission": "jobs.moderate", "reason": "abc", "expires_at": "2020-01-01T00:00:00+00:00"},
    {"user_id": 1, "permission": "jobs.moderate", "reason": "abc", "expires_at": "2099-01-01T00:00:00"},
])
def test_bad_input_refused(flag_on, boss, body):
    assert _client(boss).post(BASE, body, format="json").status_code == 400


def test_cannot_deny_the_last_roles_manage_holder(flag_on, boss):
    r = _client(boss).post(BASE, {"user_id": boss.pk, "permission": "roles.manage", "reason": "oops"}, format="json")
    assert r.status_code == 409 and r.json()["errors"]["code"] == "last_role_manager"
    assert StaffPermissionDeny.objects.count() == 0


def test_can_deny_roles_manage_when_another_holder_exists(flag_on, boss, other_boss):
    r = _client(boss).post(BASE, {"user_id": boss.pk, "permission": "roles.manage", "reason": "handover"}, format="json")
    assert r.status_code == 201
    # the other holder cannot now deny themselves: they would be the last one left
    r2 = _client(other_boss).post(BASE, {"user_id": other_boss.pk, "permission": "roles.manage", "reason": "again"},
                                  format="json")
    assert r2.status_code == 409


def test_non_manager_cannot_write_and_candidate_is_refused(flag_on, mod, boss):
    assert _client(mod).post(BASE, {"user_id": boss.pk, "permission": "jobs.import", "reason": "abc"},
                             format="json").status_code == 403
    cand = User.objects.create_user(email="deny-c@example.test", password=None, role="jobseeker")
    assert _client(cand).get(BASE).status_code == 403
    assert _client(cand).delete(f"{BASE}1/").status_code == 403


def test_last_holder_check_locks_rows_and_scans_only_admin_role_users(flag_on, boss):
    from unittest import mock

    from django.db.models import QuerySet

    for i in range(3):
        User.objects.create_user(email=f"seeker-{i}@example.test", password=None)
    other = User.objects.create_user(email="deny-boss3@example.test", password=None, is_superuser=True)
    seen = []
    real = rbac.user_roles

    def spy(user):
        seen.append(user.pk)
        return real(user)

    with mock.patch.object(QuerySet, "select_for_update", autospec=True, side_effect=QuerySet.select_for_update) as lock, \
            mock.patch.object(rbac, "user_roles", side_effect=spy):
        r = _client(boss).post(BASE, {"user_id": other.pk, "permission": "roles.manage", "reason": "scan"}, format="json")
    assert r.status_code == 201
    assert lock.called
    assert set(seen) == {boss.pk}  # job seekers are never scanned
