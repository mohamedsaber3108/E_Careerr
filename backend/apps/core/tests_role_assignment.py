"""CAR-ADM-02 step 2 / O19-11.2: role assignment API, self-escalation block, audit rows."""
import threading
import unittest

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.models import AdminRoleAssignment, AuditEvent

User = get_user_model()
pytestmark = pytest.mark.django_db

LIST = "/api/v1/admin-api/roles/"
ASSIGN = "/api/v1/admin-api/roles/assignments/"


def _user(email, role="jobseeker", superuser=False, active=True):
    u = User.objects.create_user(email=email, password=None, role=role)
    u.is_superuser = superuser
    u.is_staff = superuser
    u.is_active = active
    u.save(update_fields=["is_superuser", "is_staff", "is_active"])
    return u


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def boss():
    return _user("adm02-boss@example.test", superuser=True)


@pytest.fixture
def target():
    return _user("adm02-target@example.test")


def test_super_admin_grants_and_audit_row(boss, target):
    resp = _client(boss).post(ASSIGN, {"user_id": target.pk, "role": "job_moderator", "reason": "queue cover"}, format="json")
    assert resp.status_code == 201, resp.content
    assert resp.json()["data"]["granted_by_email"] == boss.email
    assert rbac.has_admin_permission(target, "jobs.moderate")
    row = AuditEvent.objects.get(action="roles.grant", result="allowed")
    assert row.actor == boss and row.target == f"user:{target.pk} role:job_moderator"
    assert row.before == {"roles": []} and row.after == {"roles": ["job_moderator"]}


def test_level2_admin_cannot_grant(target):
    admin = _user("adm02-admin@example.test", role="admin")
    resp = _client(admin).post(ASSIGN, {"user_id": target.pk, "role": "analyst", "reason": "x"}, format="json")
    assert resp.status_code == 403
    assert not AdminRoleAssignment.objects.exists()


def test_self_grant_blocked_even_for_super_admin(boss):
    resp = _client(boss).post(ASSIGN, {"user_id": boss.pk, "role": "analyst", "reason": "me"}, format="json")
    assert resp.status_code == 403
    assert resp.json()["errors"]["code"] == "self_escalation_blocked"
    assert not AdminRoleAssignment.objects.exists()
    assert AuditEvent.objects.filter(action="roles.grant", result="denied", reason="self_escalation_blocked").exists()


@pytest.mark.parametrize("role,code", [("super_admin", "role_not_grantable"), ("admin", "role_not_grantable"), ("owner", "unknown_role")])
def test_implicit_or_unknown_roles_refused(boss, target, role, code):
    resp = _client(boss).post(ASSIGN, {"user_id": target.pk, "role": role, "reason": "x"}, format="json")
    assert resp.status_code == 400
    assert resp.json()["errors"]["code"] == code
    assert not AdminRoleAssignment.objects.exists()


def test_reason_required_and_inactive_user_refused(boss, target):
    assert _client(boss).post(ASSIGN, {"user_id": target.pk, "role": "analyst", "reason": " "}, format="json").status_code == 400
    gone = _user("adm02-gone@example.test", active=False)
    resp = _client(boss).post(ASSIGN, {"user_id": gone.pk, "role": "analyst", "reason": "x"}, format="json")
    assert resp.status_code == 400 and resp.json()["errors"]["code"] == "bad_user"
    assert _client(boss).post(ASSIGN, {"user_id": "abc", "role": "analyst", "reason": "x"}, format="json").status_code == 400


def test_duplicate_is_409(boss, target):
    body = {"user_id": target.pk, "role": "analyst", "reason": "x"}
    assert _client(boss).post(ASSIGN, body, format="json").status_code == 201
    assert _client(boss).post(ASSIGN, body, format="json").status_code == 409
    assert AdminRoleAssignment.objects.filter(user=target).count() == 1


def test_revoke_with_reason_and_audit(boss, target):
    a = AdminRoleAssignment.objects.create(user=target, role="analyst", granted_by=boss)
    assert _client(boss).delete(f"{ASSIGN}{a.pk}/", {}, format="json").status_code == 400
    resp = _client(boss).delete(f"{ASSIGN}{a.pk}/", {"reason": "left team"}, format="json")
    assert resp.status_code == 200
    assert not AdminRoleAssignment.objects.filter(pk=a.pk).exists()
    row = AuditEvent.objects.get(action="roles.revoke", result="allowed")
    assert row.before == {"roles": ["analyst"]} and row.after == {"roles": []}


def test_self_revoke_blocked(target):
    other_boss = _user("adm02-boss2@example.test", superuser=True)
    a = AdminRoleAssignment.objects.create(user=other_boss, role="analyst")
    resp = _client(other_boss).delete(f"{ASSIGN}{a.pk}/", {"reason": "x"}, format="json")
    assert resp.status_code == 403
    assert AdminRoleAssignment.objects.filter(pk=a.pk).exists()


def test_revoke_missing_is_404(boss):
    assert _client(boss).delete(f"{ASSIGN}999999/", {"reason": "x"}, format="json").status_code == 404


def test_list_needs_roles_view(boss, target):
    AdminRoleAssignment.objects.create(user=target, role="analyst", granted_by=boss)
    admin = _user("adm02-viewer@example.test", role="admin")
    data = _client(admin).get(LIST).json()["data"]
    assert data["can_manage"] is False
    assert any(r["key"] == "analyst" and r["grantable"] for r in data["roles"])
    assert not any(r["key"] == "super_admin" and r["grantable"] for r in data["roles"])
    assert [a["user_email"] for a in data["assignments"]] == [target.email]
    assert {"user_email": boss.email, "role": "super_admin"}.items() <= next(
        i for i in data["implicit"] if i["role"] == "super_admin"
    ).items()
    assert _client(boss).get(LIST).json()["data"]["can_manage"] is True
    assert _client(target).get(LIST).status_code == 403


def _audit_down(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("audit table down")
    monkeypatch.setattr(AuditEvent.objects, "create", boom)


def test_grant_rolls_back_when_audit_cannot_be_written(boss, target, monkeypatch):
    _audit_down(monkeypatch)
    resp = _client(boss).post(ASSIGN, {"user_id": target.pk, "role": "analyst", "reason": "x"}, format="json")
    assert resp.status_code == 503
    assert resp.json()["errors"]["code"] == "audit_unavailable"
    assert not AdminRoleAssignment.objects.exists()
    assert not rbac.has_admin_permission(target, "reports.view")


def test_revoke_rolls_back_when_audit_cannot_be_written(boss, target, monkeypatch):
    a = AdminRoleAssignment.objects.create(user=target, role="analyst", granted_by=boss)
    _audit_down(monkeypatch)
    resp = _client(boss).delete(f"{ASSIGN}{a.pk}/", {"reason": "x"}, format="json")
    assert resp.status_code == 503
    assert AdminRoleAssignment.objects.filter(pk=a.pk).exists()


def test_level2_admin_cannot_revoke(boss, target):
    a = AdminRoleAssignment.objects.create(user=target, role="analyst", granted_by=boss)
    admin = _user("adm02-l2r@example.test", role="admin")
    assert _client(admin).delete(f"{ASSIGN}{a.pk}/", {"reason": "x"}, format="json").status_code == 403
    assert AdminRoleAssignment.objects.filter(pk=a.pk).exists()


def test_anonymous_refused(target):
    assert APIClient().get(LIST).status_code in (401, 403)
    resp = APIClient().post(ASSIGN, {"user_id": target.pk, "role": "analyst", "reason": "x"}, format="json")
    assert resp.status_code in (401, 403)
    assert not AdminRoleAssignment.objects.exists()


def test_non_object_body_is_400_not_500(boss):
    resp = _client(boss).post(ASSIGN, [1, 2], format="json")
    assert resp.status_code == 400


@unittest.skipIf(connection.vendor == "sqlite", "needs a database with row locks and real concurrent connections")
class ParallelRoleChangeTests(TransactionTestCase):
    """Two requests at once: the database decides, exactly one wins."""

    def setUp(self):
        self.boss = _user("adm02-par-boss@example.test", superuser=True)
        self.boss2 = _user("adm02-par-boss2@example.test", superuser=True)
        self.target = _user("adm02-par-target@example.test")

    def _race(self, make_call):
        barrier = threading.Barrier(2)
        results = []

        def run(actor):
            try:
                client = _client(actor)
                barrier.wait(timeout=10)
                results.append(make_call(client).status_code)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run, args=(a,)) for a in (self.boss, self.boss2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        return sorted(results)

    def test_parallel_grant_one_201_one_409_one_row(self):
        body = {"user_id": self.target.pk, "role": "analyst", "reason": "race"}
        codes = self._race(lambda c: c.post(ASSIGN, body, format="json"))
        assert codes == [201, 409]
        assert AdminRoleAssignment.objects.filter(user=self.target, role="analyst").count() == 1
        assert AuditEvent.objects.filter(action="roles.grant", result="allowed").count() == 1

    def test_parallel_revoke_one_200_one_404_one_audit_row(self):
        a = AdminRoleAssignment.objects.create(user=self.target, role="analyst", granted_by=self.boss)
        codes = self._race(lambda c: c.delete(f"{ASSIGN}{a.pk}/", {"reason": "race"}, format="json"))
        assert codes == [200, 404]
        assert not AdminRoleAssignment.objects.filter(pk=a.pk).exists()
        assert AuditEvent.objects.filter(action="roles.revoke", result="allowed").count() == 1


def test_no_grantable_role_can_manage_roles():
    from apps.core.role_views import GRANTABLE_ROLES
    for key in GRANTABLE_ROLES:
        assert "roles.manage" not in rbac.ROLE_BUNDLES[key][2], key
