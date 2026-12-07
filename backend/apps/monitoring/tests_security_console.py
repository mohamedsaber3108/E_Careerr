import json
from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AdminNotification, AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.monitoring import health_extra, scan_import, security_summary as ss
from apps.monitoring.models import RestoreDrill, ScanFinding, ScanReport, SecuritySummaryRun

User = get_user_model()
pytestmark = pytest.mark.django_db
SUMM = "/api/v1/admin-api/security/summaries/"
DRILLS = "/api/v1/admin-api/drills/"
SCANS = "/api/v1/admin-api/scans/"


def _flag(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


def _client(role="admin", email="sc-admin@example.test"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _audit(action, n=1, **kw):
    for _ in range(n):
        AuditEvent.objects.create(action=action, result=kw.pop("result", "allowed"), actor_email="a@x.test", **kw)


# ── summary history ─────────────────────────────────────────────────────

def test_summary_runs_are_recorded_and_listed_with_rule_counts():
    _flag("security_console")
    _audit("mfa.locked", 2, result="denied")
    _audit("roles.grant", 1)
    ss.run_summary()
    c, _ = _client()
    d = c.get(SUMM).json()["data"]["summaries"]
    assert len(d) == 1
    assert {r["rule"]: r["count"] for r in d[0]["rules"]} == {"mfa_lock": 2, "admin_role_change": 1}


def test_history_is_limited_to_30_newest_first():
    _flag("security_console")
    now = timezone.now()
    for i in range(35):
        SecuritySummaryRun.objects.create(created_at=now - timedelta(hours=i), window_start=now, window_end=now,
                                          findings=[{"rule": "mfa_lock", "severity": "high", "count": i, "lines": []}])
    rows = _client()[0].get(SUMM).json()["data"]["summaries"]
    assert len(rows) == 30 and rows[0]["rules"][0]["count"] == 0


def test_old_notifications_are_read_into_history_by_the_command_not_by_get():
    from django.core.management import call_command

    _flag("security_console")
    AdminNotification.objects.create(
        category="security", severity="high", title="Security summary", dedupe_key="security-summary:2026120100",
        entity_ref="security-summary",
        body="[high] mfa_lock (3)\n  - a@x.test: 3 lock(s)\n[warning] kill_switch (1)\n  - flags.override.set x by y: 1 change(s)")
    c = _client()[0]
    assert c.get(SUMM).json()["data"]["summaries"] == []  # a GET writes nothing
    assert SecuritySummaryRun.objects.count() == 0
    call_command("backfill_security_summaries")
    call_command("backfill_security_summaries")  # again: no duplicate
    d = c.get(SUMM).json()["data"]["summaries"]
    assert [(r["rule"], r["count"]) for r in d[0]["rules"]] == [("mfa_lock", 3), ("kill_switch", 1)]
    assert len(d) == 1


def test_drill_down_returns_only_rows_of_that_rule_inside_the_window():
    _flag("security_console")
    _audit("mfa.locked", 2, result="denied")
    _audit("users.note", 3)
    ss.run_summary()
    run = SecuritySummaryRun.objects.get()
    c, _ = _client()
    d = c.get(f"{SUMM}{run.pk}/rows/?rule=mfa_lock").json()["data"]
    assert d["kind"] == "audit" and len(d["rows"]) == 2 and {r["action"] for r in d["rows"]} == {"mfa.locked"}
    assert c.get(f"{SUMM}{run.pk}/rows/?rule=kill_switch").status_code == 400
    assert c.get(f"{SUMM}999/rows/?rule=mfa_lock").status_code == 404
    AuditEvent.objects.create(action="mfa.locked", result="denied", actor_email="z@x.test")  # after the window
    assert len(c.get(f"{SUMM}{run.pk}/rows/?rule=mfa_lock").json()["data"]["rows"]) == 2


def test_security_routes_need_audit_view_and_the_switch():
    c, _ = _client()
    assert c.get(SUMM).status_code == 403  # switch off
    _flag("security_console")
    plain, _ = _client("jobseeker", "sc-js@example.test")
    assert plain.get(SUMM).status_code == 403
    tech = User.objects.create_user(email="tech@example.test", password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=tech, role="tech_operator")  # has system.health, not audit.view
    t = APIClient()
    t.force_authenticate(tech)
    assert t.get(SUMM).status_code == 403


# ── scans ───────────────────────────────────────────────────────────────

PIP = {"dependencies": [{"name": "django", "version": "4.2.0", "vulns": [
    {"id": "PYSEC-1", "fix_versions": ["4.2.5"]}, {"id": "GHSA-x", "fix_versions": []}]},
    {"name": "ok", "version": "1", "vulns": []}]}
NPM = {"vulnerabilities": {"lodash": {"name": "lodash", "severity": "high", "range": "<4.17.21", "fixAvailable": True,
                                      "via": [{"title": "Prototype pollution", "url": "https://github.com/advisories/GHSA-aaaa"}]},
                           "left": {"severity": "low", "via": ["lodash"], "fixAvailable": False}}}
LEAKS = [{"RuleID": "aws-access-token", "File": "src/a.py", "StartLine": 12, "Secret": "AKIA-SECRET-VALUE",
          "Match": "key=AKIA-SECRET-VALUE", "Email": "dev@x.test", "Author": "Dev"}]


def test_import_pip_npm_and_gitleaks_summaries():
    p = scan_import.import_scan("pip-audit", json.dumps(PIP).encode())
    assert (p.total, p.high) == (2, 2)
    n = scan_import.import_scan("npm-audit", json.dumps(NPM).encode())
    assert (n.total, n.high, n.low) == (2, 1, 1)
    assert ScanFinding.objects.filter(report=n, identifier="GHSA-aaaa").exists()


def test_gitleaks_never_stores_secret_values():
    r = scan_import.import_scan("gitleaks", json.dumps(LEAKS).encode(), "ci")
    f = r.findings.get()
    assert (f.identifier, f.location) == ("aws-access-token", "src/a.py:12")
    stored = repr(list(ScanFinding.objects.values())) + repr(list(ScanReport.objects.values()))
    for banned in ("AKIA", "SECRET", "dev@x.test", "Dev"):
        assert banned not in stored


def test_bad_scan_files_are_refused(tmp_path):
    for kind, data in (("pip-audit", b"nope"), ("gitleaks", b"{}"), ("npm-audit", b"[]")):
        with pytest.raises(scan_import.ScanError):
            scan_import.import_scan(kind, data)
    f = tmp_path / "r.json"
    f.write_text(json.dumps(LEAKS))
    call_command("import_scan_report", str(f), "--kind", "gitleaks")
    with pytest.raises(CommandError):
        call_command("import_scan_report", str(tmp_path / "none.json"), "--kind", "gitleaks")
    assert ScanReport.objects.count() == 1


def test_scans_api_lists_reports_and_findings_behind_issue_center():
    c, _ = _client()
    assert c.get(SCANS).status_code == 403
    _flag("issue_center")
    scan_import.import_scan("pip-audit", json.dumps(PIP).encode())
    d = c.get(SCANS).json()["data"]
    assert d["reports"][0]["kind"] == "pip-audit" and len(d["findings"]) == 2


# ── restore drills ──────────────────────────────────────────────────────

def test_record_drill_audited_validated_and_listed():
    _flag("issue_center")
    c, _ = _client()
    ok = {"performed_on": date.today().isoformat(), "duration_minutes": 42, "result": "ok", "notes": "restored to staging"}
    r = c.post(DRILLS, ok, format="json")
    assert r.status_code == 201 and r.json()["data"]["recorded_by"] == "sc-admin@example.test"
    for bad in ({**ok, "performed_on": "x"}, {**ok, "performed_on": (date.today() + timedelta(days=2)).isoformat()},
                {**ok, "duration_minutes": 0}, {**ok, "duration_minutes": "5"}, {**ok, "result": "great"}):
        assert c.post(DRILLS, bad, format="json").status_code == 400
    assert AuditEvent.objects.filter(action="drill.record").count() == 1
    assert len(c.get(DRILLS).json()["data"]["drills"]) == 1


def test_health_shows_drill_age_and_state():
    assert health_extra.check_restore_drill()["status"] == "not_configured"
    today = date.today()
    RestoreDrill.objects.create(performed_on=today - timedelta(days=10), duration_minutes=30, result="ok")
    assert health_extra.check_restore_drill()["status"] == "healthy"
    assert "10 days ago" in health_extra.check_restore_drill()["message"]
    assert health_extra.check_restore_drill(today + timedelta(days=100))["status"] == "warning"
    assert health_extra.check_restore_drill(today + timedelta(days=300))["status"] == "error"
    RestoreDrill.objects.create(performed_on=today, duration_minutes=5, result="failed")
    assert health_extra.check_restore_drill()["status"] == "error"
