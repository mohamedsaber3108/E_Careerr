"""Spec 01 tasks 2.3, 6 and 8: approvals, notifications, controlled exports."""
import csv
import io
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import approvals, exports, rbac
from apps.core.admin_notifications import raise_notification
from apps.core.models import (
    AdminNotification, AdminRoleAssignment, ApprovalRequest, AuditEvent, ExportJob,
)

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear(tmp_path, settings):
    cache.clear()
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.EXPORT_ROOT = str(tmp_path / "private_exports")


def _admin(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


# ── notifications ──────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_dedupe_counts_and_severity_escalates():
    a = raise_notification(category="scraping", severity="warning", title="X failed", dedupe_key="k1")
    b = raise_notification(category="scraping", severity="critical", title="X failed", dedupe_key="k1")
    assert a.pk == b.pk and b.count == 2 and b.severity == "critical"
    assert AdminNotification.objects.count() == 1


@pytest.mark.django_db
def test_resolved_then_repeat_opens_a_new_row():
    a = raise_notification(category="payments", severity="high", title="Webhook", dedupe_key="k2")
    AdminNotification.objects.filter(pk=a.pk).update(status="resolved")
    b = raise_notification(category="payments", severity="high", title="Webhook", dedupe_key="k2")
    assert b.pk != a.pk


@pytest.mark.django_db
def test_bad_input_never_raises():
    assert raise_notification(category="nope", severity="high", title="t", dedupe_key="k") is None
    assert raise_notification(category="users", severity="loud", title="t", dedupe_key="k") is None


@pytest.mark.django_db
def test_notification_workflow_and_audit():
    c, u = _admin("n-admin@example.test")
    n = raise_notification(category="health", severity="high", title="Disk", dedupe_key="disk")
    url = f"/api/v1/admin-api/notifications/{n.pk}/action/"
    assert c.post(url, {"action": "ack"}, format="json").json()["data"]["status"] == "acknowledged"
    assert c.post(url, {"action": "assign", "user_id": u.pk}, format="json").json()["data"]["assignee"] == u.email
    assert c.post(url, {"action": "assign", "user_id": 99999}, format="json").status_code == 400
    r = c.post(url, {"action": "snooze", "hours": 2}, format="json")
    assert r.json()["data"]["status"] == "snoozed"
    assert c.post(url, {"action": "snooze", "hours": 0}, format="json").status_code == 400
    assert c.post(url, {"action": "resolve"}, format="json").status_code == 400  # note required
    r = c.post(url, {"action": "resolve", "note": "disk cleaned"}, format="json")
    assert r.json()["data"]["status"] == "resolved" and r.json()["data"]["notes"][0]["text"] == "disk cleaned"
    assert AuditEvent.objects.filter(action="notifications.resolve").exists()
    assert c.post(url, {"action": "zzz"}, format="json").status_code == 400


@pytest.mark.django_db
def test_snooze_wakes_up_and_lists_sort_by_severity():
    c, _ = _admin("n2-admin@example.test")
    a = raise_notification(category="health", severity="info", title="low", dedupe_key="a")
    raise_notification(category="security", severity="critical", title="big", dedupe_key="b")
    AdminNotification.objects.filter(pk=a.pk).update(status="snoozed", snoozed_until=timezone.now() - timedelta(minutes=1))
    rows = c.get("/api/v1/admin-api/notifications/").json()["data"]["results"]
    assert [r["severity"] for r in rows] == ["critical", "info"]
    assert rows[1]["status"] == "open"
    s = c.get("/api/v1/admin-api/notifications/summary/").json()["data"]
    assert s["open"] == 2 and s["by_severity"]["critical"] == 1


@pytest.mark.django_db
def test_notifications_need_system_health():
    u = User.objects.create_user(email="n-fin@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=u, role="support_agent")
    c = APIClient()
    c.force_authenticate(u)
    assert c.get("/api/v1/admin-api/notifications/").status_code == 403


# ── approvals ──────────────────────────────────────────────────────────────

def _register_probe(ran):
    approvals.register(approvals.ApprovalAction(
        key="probe", request_permission="exports.run", approve_permission="exports.run",
        execute=lambda req: ran.append(req.pk) or {"ok": True}))


@pytest.mark.django_db
def test_requester_cannot_approve_own_request_but_another_can():
    ran = []
    _register_probe(ran)
    _, alice = _admin("alice@example.test")
    cb, bob = _admin("bob@example.test")
    req = approvals.create_request(user=alice, action="probe", payload={"a": 1}, summary="do it")
    ca = APIClient()
    ca.force_authenticate(alice)
    url = f"/api/v1/admin-api/approvals/{req.pk}/decide/"
    r = ca.post(url, {"approve": True}, format="json")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "self_approval_blocked"
    assert ran == []
    r = cb.post(url, {"approve": True, "note": "ok"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["status"] == "executed"
    assert ran == [req.pk]
    assert cb.post(url, {"approve": True}, format="json").status_code == 409  # already decided
    assert AuditEvent.objects.filter(action="approvals.approve", result="allowed").exists()


@pytest.mark.django_db
def test_reject_does_not_execute_and_expired_cannot_be_approved():
    ran = []
    _register_probe(ran)
    _, alice = _admin("alice2@example.test")
    cb, _bob = _admin("bob2@example.test")
    r1 = approvals.create_request(user=alice, action="probe", payload={}, summary="one")
    r2 = approvals.create_request(user=alice, action="probe", payload={}, summary="two", ttl_hours=-1)
    assert cb.post(f"/api/v1/admin-api/approvals/{r1.pk}/decide/", {"approve": False, "note": "no"},
                   format="json").json()["data"]["status"] == "rejected"
    r = cb.post(f"/api/v1/admin-api/approvals/{r2.pk}/decide/", {"approve": True}, format="json")
    assert r.status_code == 409 and r.json()["errors"]["code"] == "expired"
    assert ran == []


@pytest.mark.django_db
def test_requester_losing_permission_before_approval_fails_the_request():
    ran = []
    _register_probe(ran)
    ua = User.objects.create_user(email="losing@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=ua, role="finance_operator")  # no exports.run? check below
    # give exports.run through a custom role, then remove it
    from apps.core.models import CustomRole

    role = CustomRole.objects.create(name="Exporter", permissions=["exports.run"])
    a = AdminRoleAssignment.objects.create(user=ua, role=f"custom:{role.pk}")
    req = approvals.create_request(user=ua, action="probe", payload={}, summary="x")
    a.delete()
    cb, _ = _admin("bob3@example.test")
    r = cb.post(f"/api/v1/admin-api/approvals/{req.pk}/decide/", {"approve": True}, format="json")
    assert r.json()["data"]["status"] == "failed"
    assert ran == []


@pytest.mark.django_db
def test_create_request_needs_the_request_permission_and_known_action():
    _register_probe([])
    plain = User.objects.create_user(email="plain-ap@example.test", password=None, role="jobseeker")
    with pytest.raises(approvals.ApprovalError):
        approvals.create_request(user=plain, action="probe", payload={}, summary="x")
    _, alice = _admin("alice4@example.test")
    with pytest.raises(approvals.ApprovalError):
        approvals.create_request(user=alice, action="no-such", payload={}, summary="x")


@pytest.mark.django_db
def test_approvals_queue_lists_and_mine():
    _register_probe([])
    ca, alice = _admin("alice5@example.test")
    cb, _ = _admin("bob5@example.test")
    approvals.create_request(user=alice, action="probe", payload={}, summary="queue me")
    assert len(cb.get("/api/v1/admin-api/approvals/?status=pending").json()["data"]["results"]) == 1
    assert len(ca.get("/api/v1/admin-api/approvals/mine/").json()["data"]["results"]) == 1
    # a notification was raised for the approver
    assert AdminNotification.objects.filter(category="approvals").exists()


# ── exports ────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_small_export_masks_emails_adds_watermark_and_is_downloadable_once_signed(django_capture_on_commit_callbacks):
    c, u = _admin("exp-admin@example.test")
    User.objects.create_user(email="secret.person@example.test", password=None, role="jobseeker")
    body = {"kind": "users", "params": {"role": "jobseeker"}}
    assert c.post("/api/v1/admin-api/exports/preview/", body, format="json").json()["data"]["rows"] == 1
    assert c.post("/api/v1/admin-api/exports/", body, format="json").status_code == 400  # reason
    with django_capture_on_commit_callbacks(execute=True):  # the build starts after the request commits
        r = c.post("/api/v1/admin-api/exports/", {**body, "reason": "audit"}, format="json")
    assert r.status_code == 201
    d = r.json()["data"]
    assert d["status"] == "queued"  # not built before the commit
    d = c.get("/api/v1/admin-api/exports/").json()["data"]["results"][0]
    assert d["status"] == "done" and d["row_count"] == 1  # eager celery in tests
    link = c.get(f"/api/v1/admin-api/exports/{d['id']}/link/").json()["data"]["token"]
    dl = c.get(f"/api/v1/admin-api/exports/{d['id']}/download/?token={link}")
    assert dl.status_code == 200
    text = b"".join(dl.streaming_content).decode()
    assert text.startswith("# Confidential. Exported by exp-admin@example.test")
    assert "s***@example.test" in text and "secret.person" not in text
    assert AuditEvent.objects.filter(action="exports.download").exists()
    assert c.get(f"/api/v1/admin-api/exports/{d['id']}/download/?token=bad").status_code == 404


@pytest.mark.django_db
def test_download_is_owner_only_and_expires(django_capture_on_commit_callbacks):
    c, u = _admin("exp-own@example.test")
    other, _ = _admin("exp-other@example.test")
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post("/api/v1/admin-api/exports/", {"kind": "users", "reason": "x"}, format="json")
    jid = r.json()["data"]["id"]
    assert other.get(f"/api/v1/admin-api/exports/{jid}/link/").status_code == 404
    ExportJob.objects.filter(pk=jid).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert c.get(f"/api/v1/admin-api/exports/{jid}/link/").status_code == 409


@pytest.mark.django_db
@override_settings(EXPORT_APPROVAL_THRESHOLD=1)
def test_large_export_waits_for_a_second_person(django_capture_on_commit_callbacks):
    ca, alice = _admin("big-a@example.test")
    cb, _bob = _admin("big-b@example.test")
    User.objects.create_user(email="x1@example.test", password=None, role="jobseeker")
    r = ca.post("/api/v1/admin-api/exports/", {"kind": "users", "reason": "quarterly"}, format="json")
    d = r.json()["data"]
    assert d["status"] == "awaiting_approval" and d["approval_id"]
    # not downloadable yet
    assert ca.get(f"/api/v1/admin-api/exports/{d['id']}/link/").status_code == 409
    # the requester cannot approve it
    url = f"/api/v1/admin-api/approvals/{d['approval_id']}/decide/"
    assert ca.post(url, {"approve": True}, format="json").status_code == 403
    with django_capture_on_commit_callbacks(execute=True):
        assert cb.post(url, {"approve": True}, format="json").json()["data"]["status"] == "executed"
    job = ExportJob.objects.get(pk=d["id"])
    assert job.status == "done" and job.row_count >= 2
    rows = list(csv.reader(io.StringIO(exports.read_export_bytes(job.file_path).decode("utf-8"), newline="")))
    assert rows[1][0] == "id"


@pytest.mark.django_db
def test_kind_permission_is_enforced():
    u = User.objects.create_user(email="exp-an@example.test", password=None, role="jobseeker")
    from apps.core.models import CustomRole

    role = CustomRole.objects.create(name="OnlyExport", permissions=["exports.run"])
    AdminRoleAssignment.objects.create(user=u, role=f"custom:{role.pk}")
    c = APIClient()
    c.force_authenticate(u)
    r = c.post("/api/v1/admin-api/exports/preview/", {"kind": "users"}, format="json")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "not_allowed"
    assert c.post("/api/v1/admin-api/exports/preview/", {"kind": "bogus"}, format="json").status_code == 400
