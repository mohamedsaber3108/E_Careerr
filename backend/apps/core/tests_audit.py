"""CAR-ADM-03 (A-02 step 1): audit rows for admin writes and denied attempts; insert-only."""
import uuid
from datetime import datetime, timezone as dt_timezone
from unittest import mock

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import Client, RequestFactory
from rest_framework.test import APIClient

from apps.core import rbac
from apps.core.audit import ADMIN_MASK, AuditMiddleware, record
from apps.core.models import AuditEvent

User = get_user_model()
ADMIN_LOGIN = "/" + settings.ADMIN_URL.strip("/") + "/login/"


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
def test_admin_delete_makes_one_row_with_error_result():
    admin = _user("adm03-d@example.test", role="admin")
    url = f"/api/v1/admin-api/feature-flags/{uuid.uuid4()}/"
    resp = _client(admin).delete(url)
    assert resp.status_code in (404, 405)
    assert AuditEvent.objects.count() == 1
    row = AuditEvent.objects.get()
    assert row.method == "DELETE" and row.result == "error" and row.status_code == resp.status_code


@pytest.mark.django_db
def test_denied_attempt_is_logged():
    seeker = _user("adm03-s@example.test")
    resp = _client(seeker).get("/api/v1/admin-api/feature-flags/")
    assert resp.status_code == 403
    row = AuditEvent.objects.get(result="denied")
    assert row.actor == seeker and row.status_code == 403


@pytest.mark.django_db
def test_denied_write_makes_exactly_one_row():
    seeker = _user("adm03-w@example.test")
    resp = _client(seeker).post("/api/v1/admin-api/feature-flags/", {"key": "x"}, format="json")
    assert resp.status_code == 403
    assert AuditEvent.objects.count() == 1
    assert AuditEvent.objects.get().result == "denied"


@pytest.mark.django_db
def test_anonymous_denied_attempt_is_logged_without_actor():
    resp = _client().get("/api/v1/admin-api/feature-flags/")
    assert resp.status_code in (401, 403)
    row = AuditEvent.objects.get(result="denied")
    assert row.actor is None and row.actor_email == ""
    assert row.status_code == resp.status_code


@pytest.mark.django_db
def test_csrf_failure_on_django_admin_is_logged_and_prefix_is_masked():
    resp = Client(enforce_csrf_checks=True).post(ADMIN_LOGIN, {"username": "x", "password": "y"})
    assert resp.status_code == 403
    row = AuditEvent.objects.get(result="denied")
    assert row.status_code == 403
    assert row.path == ADMIN_MASK + "login/"
    assert ADMIN_LOGIN not in row.action


@pytest.mark.django_db
def test_failed_admin_login_is_logged_as_denied():
    # Django admin re-renders its login form with 200 on bad credentials. That page
    # needs collected static files, so drive the middleware directly here.
    request = RequestFactory().post(ADMIN_LOGIN, {"username": "nobody@example.test", "password": "wrong"})
    request.user = AnonymousUser()
    resp = AuditMiddleware(lambda r: HttpResponse(status=200))(request)
    assert resp.status_code == 200
    row = AuditEvent.objects.get(result="denied")
    assert row.action.startswith("failed login") and row.path == ADMIN_MASK + "login/"


@pytest.mark.django_db
def test_failed_log_write_does_not_break_the_request(monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(AuditEvent.objects, "create", boom)
    seeker = _user("adm03-f@example.test")
    resp = _client(seeker).get("/api/v1/admin-api/feature-flags/")
    assert resp.status_code == 403
    assert User.objects.filter(email="adm03-f@example.test").exists()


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


def _at(year, month, day, action):
    moment = datetime(year, month, day, 12, 0, tzinfo=dt_timezone.utc)
    with mock.patch("django.utils.timezone.now", return_value=moment):
        return record(action=action, result="allowed")


def _actions(client, query):
    resp = client.get("/api/v1/admin-api/audit/" + query)
    assert resp.status_code == 200, resp.content
    return {r["action"] for r in resp.json()["data"]["results"]}


@pytest.mark.django_db
def test_date_filter_is_inclusive_on_both_ends():
    _at(2026, 11, 1, "old")
    _at(2026, 11, 15, "mid")
    _at(2026, 11, 30, "new")
    admin = _client(_user("adm03-df@example.test", role="admin"))
    assert _actions(admin, "?from=2026-11-15&to=2026-11-15") == {"mid"}
    assert _actions(admin, "?from=2026-11-15") == {"mid", "new"}
    assert _actions(admin, "?to=2026-11-15") == {"old", "mid"}
    assert _actions(admin, "?from=2026-11-15T12:00:00Z&to=2026-11-30T12:00:00Z") == {"mid", "new"}


@pytest.mark.django_db
def test_date_filter_rejects_bad_input():
    admin = _client(_user("adm03-dx@example.test", role="admin"))
    assert admin.get("/api/v1/admin-api/audit/?from=yesterday").status_code == 400
    assert admin.get("/api/v1/admin-api/audit/?to=2026-02-30").status_code == 400
    assert admin.get("/api/v1/admin-api/audit/?from=2026-11-20&to=2026-11-10").status_code == 400


@pytest.mark.django_db
def test_target_filter_matches_one_token_exactly():
    record(action="a.one", target="company:5", result="allowed")
    record(action="a.two", target="employer_profile:3 company:5", result="allowed")
    record(action="a.three", target="company:55", result="allowed")
    record(action="a.four", target="job:5", result="allowed")
    admin = _client(_user("adm03-tg@example.test", role="admin"))
    assert _actions(admin, "?target=company:5") == {"a.one", "a.two"}
    assert _actions(admin, "?target=job:5") == {"a.four"}
