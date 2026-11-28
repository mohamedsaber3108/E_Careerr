"""CAR-ADM-03 (A-02 step 1): audit rows for admin writes and denied attempts; insert-only."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.audit import record
from apps.core.models import AuditEvent

User = get_user_model()


def _user(email, role="jobseeker", staff=False):
    u = User.objects.create_user(email=email, password=None, role=role)
    u.is_staff = staff
    u.save(update_fields=["is_staff"])
    return u


def _client(user=None):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    return c


@pytest.mark.django_db
def test_admin_write_makes_one_row():
    admin = _user("adm03-a@example.test", role="admin")
    _client(admin).post("/api/v1/admin-api/feature-flags/", {"key": "adm03_flag", "label": "x"}, format="json")
    row = AuditEvent.objects.get(path="/api/v1/admin-api/feature-flags/")
    assert row.actor == admin and row.actor_email == "adm03-a@example.test"
    assert row.method == "POST" and row.result in ("allowed", "error")


@pytest.mark.django_db
def test_denied_attempt_is_logged():
    seeker = _user("adm03-s@example.test")
    resp = _client(seeker).get("/api/v1/admin-api/feature-flags/")
    assert resp.status_code == 403
    row = AuditEvent.objects.get(result="denied")
    assert row.actor == seeker and row.status_code == 403


@pytest.mark.django_db
def test_anonymous_denied_attempt_is_logged_without_actor():
    resp = _client().get("/api/v1/admin-api/feature-flags/")
    assert resp.status_code in (401, 403)
    row = AuditEvent.objects.get(result="denied")
    assert row.actor is None and row.actor_email == ""


@pytest.mark.django_db
def test_admin_read_is_not_logged_and_public_routes_are_ignored():
    admin = _user("adm03-r@example.test", role="admin")
    _client(admin).get("/api/v1/admin-api/feature-flags/")
    _client(admin).get("/health/")
    assert AuditEvent.objects.count() == 0


@pytest.mark.django_db
def test_rows_are_insert_only():
    row = record(action="test", result="allowed")
    row.reason = "changed"
    with pytest.raises(PermissionError):
        row.save()
    with pytest.raises(PermissionError):
        row.delete()
    with pytest.raises(PermissionError):
        AuditEvent.objects.all().update(reason="x")
    with pytest.raises(PermissionError):
        AuditEvent.objects.all().delete()
    assert AuditEvent.objects.get(pk=row.pk).reason == ""


@pytest.mark.django_db
def test_viewer_needs_audit_view():
    record(action="seed", result="allowed")
    moderator = _user("adm03-m@example.test")
    from apps.core.models import AdminRoleAssignment
    AdminRoleAssignment.objects.create(user=moderator, role="job_moderator")
    assert _client(moderator).get("/api/v1/admin-api/audit/").status_code == 403
    admin = _user("adm03-v@example.test", role="admin")
    assert rbac.has_admin_permission(admin, "audit.view")
    resp = _client(admin).get("/api/v1/admin-api/audit/")
    assert resp.status_code == 200
    assert any(r["action"] == "seed" for r in resp.json()["data"]["results"])
