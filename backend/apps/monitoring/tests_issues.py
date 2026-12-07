from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.monitoring import test_history
from apps.monitoring.models import Incident, Issue, TestFlake, TestRun

User = get_user_model()
pytestmark = pytest.mark.django_db
ISSUES = "/api/v1/admin-api/issues/"
REPORT = "/api/v1/monitoring/report-problem/"
SHA = "a" * 40


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key="issue_center", defaults={"label": "i", "is_enabled": on})
    cache.clear()


def _admin(email="is-admin@example.test"):
    u = User.objects.create_user(email=email, password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _user(email="is-user@example.test"):
    u = User.objects.create_user(email=email, password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def junit(cases):
    """cases: list of (classname, name, outcome) with outcome pass|fail|error|skip."""
    out = ['<?xml version="1.0"?><testsuites><testsuite name="s">']
    for cls, name, outcome in cases:
        out.append(f'<testcase classname="{cls}" name="{name}" time="0.5">')
        if outcome == "fail":
            out.append('<failure message="boom">trace</failure>')
        elif outcome == "error":
            out.append('<error message="err">trace</error>')
        elif outcome == "skip":
            out.append("<skipped/>")
        out.append("</testcase>")
    out.append("</testsuite></testsuites>")
    return "".join(out).encode()


# ── issues API ──────────────────────────────────────────────────────────

def test_off_by_default_and_plain_user_refused():
    c, _ = _admin()
    assert c.get(ISSUES).status_code == 403
    _flag()
    plain, _ = _user()
    assert plain.get(ISSUES).status_code == 403
    assert APIClient().get(ISSUES).status_code in (401, 403)


def test_create_triage_assign_link_incident_all_audited():
    _flag()
    c, admin = _admin()
    r = c.post(ISSUES, {"title": "Search is slow", "severity": "high", "notes_en": "n", "notes_ar": "ملاحظة"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["source"] == "admin"
    iid = r.json()["data"]["id"]
    inc = Incident.objects.create(title="x", severity="high")
    d = c.patch(f"{ISSUES}{iid}/", {"status": "triaged", "assignee_id": admin.pk, "incident_id": inc.pk,
                                   "notes_ar": "تم الفرز"}, format="json").json()["data"]
    assert (d["status"], d["assignee"], d["incident_id"], d["notes_ar"]) == ("triaged", admin.email, inc.pk, "تم الفرز")
    assert c.patch(f"{ISSUES}{iid}/", {"status": "nope"}, format="json").status_code == 400
    outsider = User.objects.create_user(email="out@example.test", password=None, role="jobseeker")
    assert c.patch(f"{ISSUES}{iid}/", {"assignee_id": outsider.pk}, format="json").status_code == 400
    assert c.patch(f"{ISSUES}{iid}/", {"incident_id": 9999}, format="json").status_code == 400
    for bad in ("abc", "1; x", [1], {"a": 1}, True, 1.5):  # not an int: 400, never a 500
        assert c.patch(f"{ISSUES}{iid}/", {"incident_id": bad}, format="json").status_code == 400, bad
    assert set(AuditEvent.objects.filter(action__startswith="issue.").values_list("action", flat=True)) == {
        "issue.create", "issue.update"}
    assert c.get(f"{ISSUES}?status=triaged").json()["data"]["issues"][0]["id"] == iid
    assert c.get(f"{ISSUES}?status=open").json()["data"]["issues"] == []


# ── user report ─────────────────────────────────────────────────────────

def test_report_problem_needs_login_switch_and_text():
    c, _ = _user()
    assert c.post(REPORT, {"text": "x"}, format="json").status_code == 403  # switch off
    _flag()
    assert APIClient().post(REPORT, {"text": "x"}, format="json").status_code in (401, 403)
    assert c.post(REPORT, {"text": "  "}, format="json").status_code == 400
    assert c.post(REPORT, {"text": "x" * 1001}, format="json").status_code == 400


def test_report_stores_only_user_id_path_and_text_and_is_rate_limited():
    _flag()
    c, u = _user()
    r = c.post(REPORT, {"page_url": "https://app.example.test/app/jobs?token=SECRET&email=a@b.c#frag",
                        "text": "The button does nothing"}, format="json")
    assert r.status_code == 201
    i = Issue.objects.get()
    assert (i.source, i.reporter_id, i.page_url, i.report_text) == ("user-report", u.pk, "/app/jobs",
                                                                     "The button does nothing")
    assert "SECRET" not in repr(i.__dict__) and u.email not in repr(i.__dict__)
    for _ in range(4):
        assert c.post(REPORT, {"text": "again"}, format="json").status_code == 201
    assert c.post(REPORT, {"text": "again"}, format="json").status_code == 429
    other, _ = _user("other@example.test")
    assert other.post(REPORT, {"text": "mine"}, format="json").status_code == 201


# ── test history ────────────────────────────────────────────────────────

def test_import_stores_summary_and_failures():
    run = test_history.import_report(junit([("a.T", "ok", "pass"), ("a.T", "bad", "fail"),
                                            ("a.T", "err", "error"), ("a.T", "sk", "skip")]), SHA, "backend")
    assert (run.passed, run.failed, run.skipped, run.duration_seconds) == (1, 2, 1, 2.0)
    assert {(f.test_id, f.kind, f.message) for f in run.failures.all()} == {
        ("a.T::bad", "failure", "boom"), ("a.T::err", "error", "err")}


def test_flaky_failed_then_passed_on_same_sha_only():
    test_history.import_report(junit([("a", "t1", "fail"), ("a", "t2", "fail"), ("a", "t3", "pass")]), SHA)
    second = test_history.import_report(junit([("a", "t1", "pass"), ("a", "t2", "fail"), ("a", "t3", "fail")]), SHA)
    assert list(TestFlake.objects.values_list("test_id", flat=True)) == ["a::t1"]
    other_sha = test_history.import_report(junit([("a", "t2", "pass")]), "b" * 40)
    assert TestFlake.objects.count() == 1 and other_sha.failed == 0 and second.failed == 2
    test_history.import_report(junit([("a", "t1", "pass")]), SHA)  # idempotent for the same test
    assert TestFlake.objects.count() == 1


def test_bad_reports_are_refused():
    for data in (b"not xml", b'<!DOCTYPE x [<!ENTITY a "b">]><testsuite/>', b"<root/>"):
        with pytest.raises(test_history.ReportError):
            test_history.import_report(data, SHA)
    with pytest.raises(test_history.ReportError):
        test_history.import_report(junit([("a", "t", "pass")]), "not-a-sha")
    assert TestRun.objects.count() == 0


def test_doctype_is_refused_anywhere_in_the_file_and_in_utf16():
    body = junit([("a", "t", "pass")])
    late = b"<?xml version='1.0'?>" + b" " * 6000 + b'<!DOCTYPE x [<!ENTITY a "b">]>' + body
    utf16 = '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE x><testsuite/>'.encode("utf-16")
    for data in (late, utf16, b"<!doctype x>" + body):
        with pytest.raises(test_history.ReportError, match="not allowed"):
            test_history.import_report(data, SHA)
    assert TestRun.objects.count() == 0


def test_any_parser_error_becomes_a_report_error():
    with mock.patch("apps.monitoring.test_history.ET.fromstring", side_effect=RuntimeError("boom")):
        with pytest.raises(test_history.ReportError, match="RuntimeError"):
            test_history.import_report(junit([("a", "t", "pass")]), SHA)


def test_management_command_and_history_api(tmp_path):
    f = tmp_path / "junit.xml"
    f.write_bytes(junit([("a", "t1", "fail")]))
    call_command("import_test_report", str(f), "--sha", SHA, "--label", "ci")
    f.write_bytes(junit([("a", "t1", "pass")]))
    call_command("import_test_report", str(f), "--sha", SHA)
    with pytest.raises(CommandError):
        call_command("import_test_report", str(tmp_path / "missing.xml"), "--sha", SHA)
    _flag()
    c, _ = _admin()
    d = c.get("/api/v1/admin-api/test-runs/").json()["data"]
    assert [r["failed"] for r in d["runs"]] == [0, 1]
    assert d["flaky"] == [{"test_id": "a::t1", "commits": 1, "last_seen": d["flaky"][0]["last_seen"]}]
    assert d["latest_failures"] == []
