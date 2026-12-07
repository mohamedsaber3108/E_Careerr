"""P01: admin audit completeness.

1. Every write route (POST, PUT, PATCH, DELETE) under /api/v1/admin-api/ and /api/v1/payments/admin/, taken from the
   URL resolver the same way test_route_permissions does, leaves an audit row with actor, action, target and result,
   or is on ALLOWLIST with a reason.
2. A refused request (RBAC, MFA, step-up) leaves exactly one `denied` row and never stores the request body.
3. The log is append-only and its viewer and export are staff-only and audited.
"""
import json

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core import admin_urls
from apps.core.models import AuditEvent
from apps.core.tests.test_route_permissions import _fill
from apps.payments import urls as payment_urls

User = get_user_model()
WRITE = ("POST", "PUT", "PATCH", "DELETE")

# Routes that may leave no audit row, and why. Everything else must audit.
ALLOWLIST: dict[str, str] = {
    # (empty on purpose: the request middleware audits every write, answered or refused, so nothing needs an exemption)
}


def _routes():
    out = []
    for p in admin_urls.urlpatterns:
        out.append(("/api/v1/admin-api/" + _fill(str(p.pattern)), p))
    for p in payment_urls.urlpatterns:
        if str(p.pattern).startswith("admin/"):
            out.append(("/api/v1/payments/" + _fill(str(p.pattern)), p))
    rows = []
    for url, p in out:
        cls = getattr(p.callback, "cls", None)
        if cls is None:
            continue
        for m in cls().allowed_methods:
            if m in WRITE:
                rows.append((m, url))
    return sorted(set(rows))


WRITE_ROUTES = _routes()


def test_the_walker_finds_the_write_routes():
    assert len(WRITE_ROUTES) > 100
    assert any(u.startswith("/api/v1/payments/admin/") for _m, u in WRITE_ROUTES)
    assert any(u.startswith("/api/v1/admin-api/") for _m, u in WRITE_ROUTES)


@pytest.fixture(scope="module")
def _boss_email():
    return "audit-walk@example.test"


@pytest.mark.django_db
def test_every_admin_write_route_leaves_an_audit_row_with_actor_action_target_and_result(settings):
    settings.EXPORT_ROOT = "/tmp/usam-audit-walk-exports"  # a write route may reach the export folder
    boss = User.objects.create_user(email="audit-walk@example.test", password=None, is_superuser=True, role="admin")
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(boss)
    missing = []
    for method, url in WRITE_ROUTES:
        if f"{method} {url}" in ALLOWLIST:
            continue
        before = AuditEvent.objects.count()
        getattr(c, method.lower())(url, data=json.dumps({}), content_type="application/json")
        rows = list(AuditEvent.objects.order_by("id")[before:])
        ok = any(r.actor_email == boss.email and r.action and r.target and r.result in ("allowed", "denied", "error")
                 for r in rows)
        if not ok:
            missing.append(f"{method} {url} -> {[(r.action, r.target, r.result) for r in rows]}")
    assert not missing, "write routes without a complete audit row:\n" + "\n".join(missing[:25])


@pytest.mark.django_db
def test_allowlist_entries_carry_a_reason():
    assert all(isinstance(v, str) and len(v) > 10 for v in ALLOWLIST.values())


@pytest.mark.django_db
def test_a_refused_request_is_audited_once_as_denied_without_the_body():
    cand = User.objects.create_user(email="audit-cand@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(cand)
    secret = {"reason": "super secret text", "password": "hunter2hunter2"}
    r = c.post("/api/v1/admin-api/users/1/suspend/", data=json.dumps(secret), content_type="application/json")
    assert r.status_code == 403
    rows = list(AuditEvent.objects.filter(result="denied"))
    assert len(rows) == 1
    row = rows[0]
    assert row.actor_email == cand.email and row.status_code == 403 and row.target
    blob = json.dumps([row.action, row.target, row.path, row.reason, row.before, row.after])
    assert "hunter2" not in blob and "super secret" not in blob
    assert row.before is None and row.after is None


@pytest.mark.django_db
def test_a_missing_step_up_is_audited_once_as_denied(settings):
    from apps.core.models import AdminRoleAssignment  # noqa: F401
    from apps.accounts import mfa

    boss = User.objects.create_user(email="audit-stepup@example.test", password=None, is_superuser=True)
    c = APIClient()
    c.force_authenticate(boss)
    from unittest import mock

    with mock.patch.object(mfa, "mfa_required_setting", return_value=True), \
            mock.patch.object(mfa, "mfa_block_reason", return_value=None), \
            mock.patch.object(mfa, "get_device", return_value=None):
        r = c.post("/api/v1/admin-api/roles/custom/", data=json.dumps({"name": "x"}), content_type="application/json")
    assert r.status_code == 403
    assert AuditEvent.objects.filter(result="denied").count() == 1


@pytest.mark.django_db
def test_an_anonymous_request_is_audited_once_as_denied():
    r = APIClient().post("/api/v1/admin-api/users/1/suspend/", data="{}", content_type="application/json")
    assert r.status_code in (401, 403)
    assert AuditEvent.objects.filter(result="denied").count() == 1


@pytest.mark.django_db
def test_a_refused_payments_admin_write_is_audited_too():
    cand = User.objects.create_user(email="audit-cand2@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(cand)
    url = next(u for m, u in WRITE_ROUTES if u.startswith("/api/v1/payments/admin/"))
    r = c.post(url, data="{}", content_type="application/json")
    assert r.status_code in (401, 403, 405)
    if r.status_code != 405:
        assert AuditEvent.objects.filter(result="denied", actor_email=cand.email).count() == 1


@pytest.mark.django_db
def test_the_log_is_append_only():
    ev = AuditEvent.objects.create(action="x", result="allowed")
    with pytest.raises(PermissionError):
        ev.action = "y"
        ev.save()
    with pytest.raises(PermissionError):
        ev.delete()
    with pytest.raises(PermissionError):
        AuditEvent.objects.filter(pk=ev.pk).update(action="z")
    with pytest.raises(PermissionError):
        AuditEvent.objects.filter(pk=ev.pk).delete()
    assert AuditEvent.objects.get(pk=ev.pk).action == "x"


@pytest.mark.django_db
def test_no_route_can_change_or_remove_audit_rows():
    boss = User.objects.create_user(email="audit-ro@example.test", password=None, is_superuser=True)
    c = APIClient()
    c.force_authenticate(boss)
    for url in ("/api/v1/admin-api/audit/", "/api/v1/admin-api/audit/1/", "/api/v1/admin-api/audit/export/"):
        for m in ("post", "put", "patch", "delete"):
            r = getattr(c, m)(url, data="{}", content_type="application/json")
            assert r.status_code in (404, 405), (m, url, r.status_code)


@pytest.mark.django_db
def test_the_denied_marker_is_set_only_after_the_row_was_written():
    from types import SimpleNamespace
    from unittest import mock

    from apps.core import audit

    req = SimpleNamespace(user=None, method="POST", path="/api/v1/admin-api/x/", META={})
    with mock.patch.object(AuditEvent.objects, "create", side_effect=RuntimeError("db down")):
        assert audit.record(request=req, action="x.deny", result="denied") is None
    assert not getattr(req, "_audit_denied_written", False)  # the middleware will still write the denied row
    assert audit.record(request=req, action="x.deny", result="denied") is not None
    assert req._audit_denied_written is True
