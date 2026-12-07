"""P01: audit log CSV export (capped, audited, step-up) and the viewer filters."""
import csv
import io

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.audit import AuditWriteFailed, record
from apps.core.models import AdminRoleAssignment, AuditEvent

User = get_user_model()
pytestmark = pytest.mark.django_db
EXPORT = "/api/v1/admin-api/audit/export/"
LIST = "/api/v1/admin-api/audit/"


def _boss(email):
    u = User.objects.create_user(email=email, password=None, is_superuser=True)
    c = APIClient()
    c.force_authenticate(u)
    return u, c


def _rows(resp):
    return list(csv.reader(io.StringIO(resp.content.decode("utf-8"))))


def test_export_returns_filtered_csv_and_is_itself_audited():
    boss, c = _boss("audit-exp@example.test")
    record(action="job.update", target="job:7", result="allowed", reason="x")
    record(action="job.update", target="job:8", result="allowed")
    r = c.get(EXPORT + "?target=job:7")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    assert "attachment" in r["Content-Disposition"] and r["X-Export-Truncated"] == "false"
    rows = _rows(r)
    assert rows[0] == ["id", "created_at", "actor_email", "action", "target", "method", "path", "status_code",
                       "result", "ip", "reason"]
    assert [x[4] for x in rows[1:]] == ["job:7"]
    ev = AuditEvent.objects.get(action="audit.export")
    assert ev.actor_email == boss.email and ev.result == "allowed"
    assert ev.after["filters"] == {"target": "job:7"} and ev.after["rows"] == 1 and ev.after["truncated"] is False


def test_export_is_capped_and_says_so(monkeypatch):
    from apps.core import audit_export

    monkeypatch.setattr(audit_export, "EXPORT_MAX_ROWS", 3)
    _boss_user, c = _boss("audit-cap@example.test")
    for i in range(5):
        record(action=f"a.{i}", target="t", result="allowed")
    r = c.get(EXPORT + "?action=a.")
    assert len(_rows(r)) == 4 and r["X-Export-Truncated"] == "true"
    assert AuditEvent.objects.get(action="audit.export").after["truncated"] is True


def test_export_neutralises_spreadsheet_formulas():
    _boss_user, c = _boss("audit-f@example.test")
    record(action="=HYPERLINK(x)", target="t", result="allowed")
    assert _rows(c.get(EXPORT + "?action=HYPER"))[1][3].startswith("'=")


def test_export_needs_audit_view_and_bad_dates_are_400_without_an_audit_row():
    mod = User.objects.create_user(email="audit-mod@example.test", password=None)
    AdminRoleAssignment.objects.create(user=mod, role="job_moderator")
    c = APIClient()
    c.force_authenticate(mod)
    assert c.get(EXPORT).status_code == 403
    _boss_user, bc = _boss("audit-bd@example.test")
    assert bc.get(EXPORT + "?from=yesterday").status_code == 400
    assert not AuditEvent.objects.filter(action="audit.export").exists()


def test_no_file_is_sent_when_the_export_cannot_be_audited(monkeypatch):
    from apps.core import audit_export

    def boom(**kwargs):
        raise AuditWriteFailed

    monkeypatch.setattr(audit_export, "record_strict", boom)
    _boss_user, c = _boss("audit-down@example.test")
    r = c.get(EXPORT)
    assert r.status_code == 503 and b"id,created_at" not in r.content


def test_viewer_filters_by_actor_action_target_date_and_result_and_pages_on_the_server():
    _boss_user, c = _boss("audit-view@example.test")
    for i in range(30):
        record(action="job.update", target=f"job:{i}", result="allowed" if i % 2 else "error")
    d = c.get(LIST + "?action=job.update&page_size=10&page=2").json()["data"]
    assert d["count"] == 30 and d["total_pages"] == 3 and len(d["results"]) == 10
    assert c.get(LIST + "?result=error&action=job.update").json()["data"]["count"] == 15
    assert c.get(LIST + "?target=job:3").json()["data"]["count"] == 1
    assert c.get(LIST + "?actor=nobody").json()["data"]["count"] == 0
    assert c.get(LIST + "?from=2999-01-01").json()["data"]["count"] == 0
