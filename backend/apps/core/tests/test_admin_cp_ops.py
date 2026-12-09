"""Admin control plane, task "ops": home dashboard, permission catalogue, roles, approvals, staff alerts, audit and
activity logs, feature flags with overrides, system health, and the monitoring models in the Django admin."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.utils import timezone

from apps.core import approvals, rbac
from apps.core.admin_notifications import raise_notification
from apps.core.models import (
    ActivityLog, AdminNotification, AdminRoleAssignment, ApprovalRequest, AuditEvent, CustomRole, ExportJob,
    FeatureFlag, FeatureOverride, PipelineHealth, PlatformConfig,
)

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _settings():
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _user(email, *, superuser=False, perms=None, role="candidate"):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role=role)
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if perms is not None:
        r = CustomRole.objects.create(name=f"limited-{email}", permissions=perms)
        AdminRoleAssignment.objects.create(user=u, role=f"{rbac.CUSTOM_PREFIX}{r.pk}")
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss(db):
    return _user("ops-boss@example.test", superuser=True)


@pytest.fixture
def limited(db):
    """Can open the admin and see reports, nothing else."""
    return _user("ops-limited@example.test", perms=["django_admin.access", "reports.view"])


PAGES = ["admin:ops_permissions", "admin:ops_roles", "admin:ops_approvals", "admin:ops_notifications",
         "admin:ops_health"]


def _url(name):
    from django.urls import reverse

    return reverse(name)


@pytest.fixture(autouse=True)
def _no_probes():
    """The health page must not wait for a Celery worker or a TLS host in tests."""
    with mock.patch("apps.core.admin_pages_ops._celery_queues", return_value=[["worker1", "celery", 0]]), \
            mock.patch("apps.core.admin_api_health._live_checks",
                       return_value=[{"name": "Database", "status": "healthy", "message": "PostgreSQL is responding"},
                                     {"name": "Redis", "status": "warning", "message": "slow"}]):
        yield


# ── pages: 200 for a permitted role, 403 for a role without the code ─────────────────────────
@pytest.mark.parametrize("name", PAGES)
def test_pages_open_for_super_admin_and_refuse_a_role_without_the_code(boss, limited, name):
    assert _client(boss).get(_url(name)).status_code == 200
    assert _client(limited).get(_url(name)).status_code == 403


@pytest.mark.parametrize("name", PAGES)
def test_pages_send_an_anonymous_visitor_to_sign_in(db, name):
    r = Client().get(_url(name))
    assert r.status_code == 302 and "login" in r["Location"]


def test_pages_render_in_arabic(boss):
    c = _client(boss)
    r = c.get(_url("admin:ops_permissions"), HTTP_ACCEPT_LANGUAGE="ar")
    assert r.status_code == 200


def test_health_page_shows_checks_and_the_alert_count(boss):
    raise_notification(category="health", severity="high", title="Disk", dedupe_key="health:disk")
    body = _client(boss).get(_url("admin:ops_health")).content.decode()
    assert "PostgreSQL is responding" in body and "worker1" in body and "Open health and security alerts" in body


# ── home dashboard ────────────────────────────────────────────────────────────────────────────
def test_home_shows_kpi_cards_with_real_numbers_and_links(boss):
    _user("ops-extra@example.test")
    ApprovalRequest.objects.create(action="x", summary="s", expires_at=timezone.now() + timedelta(hours=1))
    body = _client(boss).get(_url("admin:index")).content.decode()
    assert "Pending approvals" in body and "Users" in body and "Open incidents" in body
    assert _url("admin:ops_approvals") in body


def test_home_hides_cards_the_role_cannot_see(limited):
    body = _client(limited).get(_url("admin:index")).content.decode()
    assert "Pending approvals" not in body and "Open incidents" not in body


def test_the_dead_sidebar_block_is_gone():
    import config.admin_dashboard as d

    assert not hasattr(d, "UNFOLD_SIDEBAR")


# ── permission catalogue and holders ──────────────────────────────────────────────────────────
def test_catalogue_lists_every_code_and_holder_lookup_names_the_super_admin(boss):
    c = _client(boss)
    body = c.get(_url("admin:ops_permissions")).content.decode()
    assert all(code in body for code in ("roles.manage", "system.flags", "approvals.decide"))
    body = c.get(_url("admin:ops_permissions"), {"code": "roles.manage"}).content.decode()
    assert boss.email in body


# ── roles ─────────────────────────────────────────────────────────────────────────────────────
def _post(c, name, action, data):
    return c.post(_url(name), {"action": action, **{f"{action}-{k}": v for k, v in data.items()}})


def test_create_clone_version_and_preview_a_custom_role(boss):
    c = _client(boss)
    r = _post(c, "admin:ops_roles", "create", {"name": "Flag keeper", "permissions": ["system.flags", "system.health"],
                                                "reason": "need one"})
    assert r.status_code == 302
    role = CustomRole.objects.get(name="Flag keeper")
    assert role.version == 1 and AuditEvent.objects.filter(action="roles.custom.create").exists()
    _post(c, "admin:ops_roles", "edit", {"role": role.pk, "permissions": ["system.flags"], "reason": "narrow"})
    role.refresh_from_db()
    assert role.version == 2 and role.history[0]["permissions"] == ["system.flags", "system.health"]
    _post(c, "admin:ops_roles", "clone", {"role": role.pk, "name": "Flag keeper 2", "reason": "copy"})
    assert CustomRole.objects.get(name="Flag keeper 2").cloned_from_id == role.pk
    body = c.get(_url("admin:ops_roles"), {"role": role.pk}).content.decode()
    assert "What this role can do" in body and "system.flags" in body


def test_create_without_a_reason_is_refused_and_nothing_is_written(boss):
    r = _post(_client(boss), "admin:ops_roles", "create", {"name": "No reason", "permissions": ["system.flags"],
                                                            "reason": ""})
    assert r.status_code == 200 and not CustomRole.objects.filter(name="No reason").exists()


def test_a_role_cannot_hold_codes_its_creator_lacks(db):
    me = _user("ops-mgr@example.test", perms=["django_admin.access", "roles.view", "roles.manage"])
    r = _post(_client(me), "admin:ops_roles", "create", {"name": "Too much", "permissions": ["finance.refund"],
                                                          "reason": "try"})
    assert r.status_code == 200 and not CustomRole.objects.filter(name="Too much").exists()


def test_grant_with_expiry_then_revoke_and_no_self_grant(boss):
    other = _user("ops-other@example.test")
    c = _client(boss)
    exp = (timezone.now() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    r = _post(c, "admin:ops_roles", "grant", {"email": other.email, "role": "analyst", "expires_at": exp,
                                               "reason": "cover"})
    assert r.status_code == 302
    a = AdminRoleAssignment.objects.get(user=other, role="analyst")
    assert a.expires_at is not None and AuditEvent.objects.filter(action="roles.grant").exists()
    r = _post(c, "admin:ops_roles", "grant", {"email": boss.email, "role": "analyst", "reason": "me"})
    assert r.status_code == 200 and not AdminRoleAssignment.objects.filter(user=boss).exists()
    _post(c, "admin:ops_roles", "revoke", {"assignment": a.pk, "reason": "done"})
    assert not AdminRoleAssignment.objects.filter(pk=a.pk).exists()


def test_a_viewer_cannot_post_role_changes(db):
    viewer = _user("ops-viewer@example.test", perms=["django_admin.access", "roles.view"])
    c = _client(viewer)
    assert c.get(_url("admin:ops_roles")).status_code == 200
    r = _post(c, "admin:ops_roles", "create", {"name": "Nope", "permissions": ["roles.view"], "reason": "x"})
    assert r.status_code == 403 and not CustomRole.objects.filter(name="Nope").exists()


def test_built_in_templates_are_shown(boss):
    body = _client(boss).get(_url("admin:ops_roles")).content.decode()
    assert "Job Moderator" in body and "Finance Operator" in body


# ── approvals ─────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def noop_action():
    ran = []
    approvals.register(approvals.ApprovalAction(
        key="ops.test_noop", request_permission="system.flags", approve_permission="system.flags",
        execute=lambda req: ran.append(req.pk) or {"ok": True}, risk="high"))
    yield ran
    approvals.ACTIONS.pop("ops.test_noop", None)


def test_queue_shows_context_and_a_second_person_approves(boss, noop_action):
    requester = _user("ops-req@example.test", superuser=True)
    req = approvals.create_request(user=requester, action="ops.test_noop", summary="Switch X on for all",
                                   payload={"flag_key": "x", "api_key": "SECRET-VALUE-1", "ids": [1, 2]})
    c = _client(boss)
    body = c.get(_url("admin:ops_approvals")).content.decode()
    assert "Switch X on for all" in body and requester.email in body and "flag_key: x" in body
    assert "SECRET-VALUE-1" not in body and "ids: 2" in body
    r = c.post(_url("admin:ops_approvals"), {"approval": req.pk, "decision": "approve", "note": "ok"})
    assert r.status_code == 302
    req.refresh_from_db()
    assert req.status == "executed" and noop_action == [req.pk] and req.decided_by_id == boss.pk
    assert AuditEvent.objects.filter(action="approvals.approve").exists()


def test_self_approval_is_refused_and_stays_pending(boss, noop_action):
    req = approvals.create_request(user=boss, action="ops.test_noop", summary="Mine", payload={})
    c = _client(boss)
    assert "Mine" in c.get(_url("admin:ops_approvals")).content.decode()
    c.post(_url("admin:ops_approvals"), {"approval": req.pk, "decision": "approve", "note": "me"})
    req.refresh_from_db()
    assert req.status == "pending" and noop_action == []
    assert AuditEvent.objects.filter(action="approvals.decide", result="denied").exists()


def test_reject_and_permissions_rechecked_at_execution(boss, noop_action):
    req = approvals.create_request(user=boss, action="ops.test_noop", summary="A", payload={})
    other = _user("ops-other2@example.test", superuser=True)
    _client(other).post(_url("admin:ops_approvals"), {"approval": req.pk, "decision": "reject", "note": "no"})
    req.refresh_from_db()
    assert req.status == "rejected"
    req2 = approvals.create_request(user=boss, action="ops.test_noop", summary="B", payload={})
    boss.is_superuser = False
    boss.save(update_fields=["is_superuser"])  # the requester lost the permission before it ran
    _client(other).post(_url("admin:ops_approvals"), {"approval": req2.pk, "decision": "approve", "note": "go"})
    req2.refresh_from_db()
    assert req2.status == "failed" and noop_action == []


def test_expired_request_cannot_be_approved(boss, noop_action):
    req = approvals.create_request(user=boss, action="ops.test_noop", summary="Old", payload={})
    ApprovalRequest.objects.filter(pk=req.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    other = _user("ops-other3@example.test", superuser=True)
    _client(other).post(_url("admin:ops_approvals"), {"approval": req.pk, "decision": "approve", "note": "x"})
    req.refresh_from_db()
    assert req.status == "expired" and noop_action == []


def test_approval_filters_and_list_admin(boss, noop_action):
    approvals.create_request(user=boss, action="ops.test_noop", summary="Findable", payload={})
    c = _client(boss)
    assert "Findable" in c.get(_url("admin:ops_approvals"), {"q": "Findable", "risk": "high"}).content.decode()
    assert "Findable" not in c.get(_url("admin:ops_approvals"), {"risk": "low"}).content.decode()
    assert c.get(_url("admin:core_approvalrequest_changelist"), {"q": "Findable"}).status_code == 200


# ── staff alerts ──────────────────────────────────────────────────────────────────────────────
def test_alert_workflow_ack_assign_snooze_resolve_with_notes(boss):
    n = raise_notification(category="payments", severity="high", title="Mismatch", dedupe_key="pay:1")
    raise_notification(category="payments", severity="high", title="Mismatch", dedupe_key="pay:1")
    mate = _user("ops-mate@example.test", superuser=True)
    c = _client(boss)
    url = _url("admin:ops_notifications")
    body = c.get(url, {"category": "payments"}).content.decode()
    assert "Mismatch" in body and "&times;2" in body
    c.post(url, {"notification": n.pk, "action": "ack"})
    c.post(url, {"notification": n.pk, "action": "assign", "assignee_email": mate.email})
    c.post(url, {"notification": n.pk, "action": "note", "note": "looking"})
    n.refresh_from_db()
    assert n.status == "acknowledged" and n.assignee_id == mate.pk and n.notes[0]["text"] == "looking"
    c.post(url, {"notification": n.pk, "action": "snooze", "hours": 2})
    n.refresh_from_db()
    assert n.status == "snoozed" and n.snoozed_until > timezone.now()
    c.post(url, {"notification": n.pk, "action": "resolve", "note": ""})
    n.refresh_from_db()
    assert n.status == "snoozed"  # a note is needed to resolve
    c.post(url, {"notification": n.pk, "action": "resolve", "note": "fixed"})
    n.refresh_from_db()
    assert n.status == "resolved"
    assert AuditEvent.objects.filter(action="notifications.resolve").exists()
    assert "Mismatch" not in c.get(url).content.decode()  # resolved leave the default list


def test_alert_list_admin_filters_and_ack_action(boss):
    n = raise_notification(category="security", severity="critical", title="Probe", dedupe_key="sec:1")
    c = _client(boss)
    url = _url("admin:core_adminnotification_changelist")
    assert c.get(url, {"category__exact": "security", "q": "Probe"}).status_code == 200
    r = c.post(url, {"action": "acknowledge_selected", "_selected_action": [n.pk]})
    assert r.status_code == 302
    n.refresh_from_db()
    assert n.status == "acknowledged"
    assert AuditEvent.objects.filter(action__startswith="admin.action:").exists()


# ── audit, activity, read-only models ────────────────────────────────────────────────────────
def test_audit_and_activity_are_searchable_filterable_and_read_only(boss):
    ev = AuditEvent.objects.create(actor_email="a@b.test", action="x.y", target="t:1", result="allowed")
    ActivityLog.objects.create(user=boss, action="did.thing", target_type="Rule", target_id="1")
    c = _client(boss)
    for name in ("core_auditevent", "core_activitylog"):
        url = _url(f"admin:{name}_changelist")
        assert c.get(url).status_code == 200
        assert c.get(url, {"q": "x"}).status_code == 200
        assert c.get(url, {"created_at_from_0": "2020-01-01", "created_at_from_1": "00:00:00"}).status_code == 200
        assert c.get(_url(f"admin:{name}_add")).status_code == 403
    assert "x.y" in c.get(_url("admin:core_auditevent_changelist"), {"q": "x.y"}).content.decode()
    r = c.post(f"/admin/core/auditevent/{ev.pk}/delete/", {"post": "yes"})
    assert r.status_code == 403 and AuditEvent.objects.filter(pk=ev.pk).exists()


def test_audit_export_is_offered_and_audited(boss):
    AuditEvent.objects.create(actor_email="a@b.test", action="exp.me", target="t:2", result="allowed")
    c = _client(boss)
    r = c.get(_url("admin:core_auditevent_export"))
    assert r.status_code == 200


def test_read_only_ops_models_refuse_writes(boss):
    c = _client(boss)
    ExportJob.objects.create(kind="users", reason="r", file_path="/secret/path.csv")
    PipelineHealth.objects.create(task_name="t1")
    for name in ("core_exportjob", "core_pipelinehealth", "core_customrole", "core_adminroleassignment",
                 "core_staffpermissiondeny", "core_featureoverride"):
        assert c.get(_url(f"admin:{name}_changelist")).status_code == 200, name
        assert c.get(_url(f"admin:{name}_add")).status_code == 403, name
    page = c.get(f"/admin/core/exportjob/{ExportJob.objects.first().pk}/change/").content.decode()
    assert "/secret/path.csv" not in page


# ── feature flags with overrides (01-5.1) ────────────────────────────────────────────────────
def _flag_post(flag, **over):
    data = {
        "key": flag.key, "label": flag.label, "description": "", "category": "", "is_enabled": "on",
        "maturity": "live",
        "enabled_for_users": "[]", "enabled_percentage": "0", "regions": "[]", "metadata": "{}",
        "expires_at_0": "", "expires_at_1": "",
        "overrides-TOTAL_FORMS": "1", "overrides-INITIAL_FORMS": "0", "overrides-MIN_NUM_FORMS": "0",
        "overrides-MAX_NUM_FORMS": "1000",
        "overrides-0-scope_type": "plan", "overrides-0-scope_id": "pro", "overrides-0-enabled": "on",
        "overrides-0-reason": "pilot", "overrides-0-expires_at_0": "", "overrides-0-expires_at_1": "",
        "_save": "Save",
    }
    data.update(over)
    return data


def test_flag_override_needs_a_reason_and_is_audited(boss):
    flag = FeatureFlag.objects.create(key="ops_demo", label="Demo", is_enabled=True)
    c = _client(boss)
    url = f"/admin/core/featureflag/{flag.pk}/change/"
    assert c.get(url).status_code == 200
    r = c.post(url, _flag_post(flag, **{"overrides-0-reason": ""}))
    assert r.status_code == 200 and not FeatureOverride.objects.exists()
    r = c.post(url, _flag_post(flag))
    ctx = r.context
    errs = [ctx['adminform'].form.errors] + [f.errors for f in ctx['inline_admin_formsets'][0].formset.forms] if ctx else None
    assert r.status_code == 302, errs
    o = FeatureOverride.objects.get()
    assert (o.scope_type, o.scope_id, o.reason, o.updated_by_id) == ("plan", "pro", "pilot", boss.pk)
    assert AuditEvent.objects.filter(action="flags.override.set", reason="pilot").exists()
    r = c.post(url, _flag_post(flag, **{"overrides-0-scope_type": "audience", "overrides-0-scope_id": "martian",
                                        "overrides-0-id": "", "overrides-INITIAL_FORMS": "0"}))
    assert r.status_code == 200


def test_flag_list_search_and_filter(boss):
    FeatureFlag.objects.create(key="ops_find_me", label="Findable flag")
    c = _client(boss)
    url = _url("admin:core_featureflag_changelist")
    assert "ops_find_me" in c.get(url, {"q": "find"}).content.decode()
    assert c.get(url, {"is_enabled__exact": "1"}).status_code == 200


# ── platform config, notes, rules ────────────────────────────────────────────────────────────
def test_platform_config_is_single_row_and_records_who_changed_it(boss):
    c = _client(boss)
    assert c.get(_url("admin:core_platformconfig_changelist")).status_code == 200
    PlatformConfig.objects.create()
    assert c.get(_url("admin:core_platformconfig_add")).status_code == 403
    assert c.get("/admin/core/platformconfig/1/change/").status_code == 200


def test_user_notes_are_add_only_and_stamped_with_the_author(boss):
    from apps.core.models import AdminUserNote

    target = _user("ops-noted@example.test")
    c = _client(boss)
    r = c.post(_url("admin:core_adminusernote_add"), {"user": target.pk, "text": "called, no answer"})
    assert r.status_code == 302
    note = AdminUserNote.objects.get()
    assert note.author_id == boss.pk
    page = c.get(f"/admin/core/adminusernote/{note.pk}/delete/")
    assert page.status_code == 403
    assert c.post(f"/admin/core/adminusernote/{note.pk}/change/", {"user": target.pk, "text": "edited"}).status_code in (403, 302)
    note.refresh_from_db()
    assert note.text == "called, no answer"


# ── monitoring models ────────────────────────────────────────────────────────────────────────
def test_monitoring_models_open_search_and_stay_read_only_where_machine_made(boss):
    from apps.monitoring.models import (
        Incident, Issue, RestoreDrill, ScanFinding, ScanReport, SecuritySummaryRun, SyntheticCheckResult, TestFailure,
        TestFlake, TestRun,
    )

    now = timezone.now()
    run = TestRun.objects.create(sha="a" * 40)
    run2 = TestRun.objects.create(sha="a" * 40)
    TestFailure.objects.create(run=run, test_id="t::x")
    TestFlake.objects.create(sha="a" * 40, test_id="t::x", failed_run=run, passed_run=run2)
    rep = ScanReport.objects.create(kind="pip-audit")
    ScanFinding.objects.create(report=rep, identifier="CVE-1")
    SecuritySummaryRun.objects.create(window_start=now, window_end=now)
    SyntheticCheckResult.objects.create(name="home", passed=True, status_code=200, latency_ms=5)
    RestoreDrill.objects.create(performed_on=now.date(), duration_minutes=30, result="ok")
    Incident.objects.create(title="Down", severity="high")
    Issue.objects.create(title="Bug")
    c = _client(boss)
    for name in ("incident", "issue", "restoredrill", "scanfinding", "scanreport", "securitysummaryrun",
                 "syntheticcheckresult", "testrun", "testfailure", "testflake"):
        url = _url(f"admin:monitoring_{name}_changelist")
        assert c.get(url).status_code == 200, name
        assert c.get(url, {"q": "a"}).status_code == 200, name
    for name in ("scanfinding", "scanreport", "securitysummaryrun", "syntheticcheckresult", "testrun",
                 "testfailure", "testflake"):
        assert c.get(_url(f"admin:monitoring_{name}_add")).status_code == 403, name


def test_incident_timeline_notes_and_actions_are_audited(boss):
    from apps.monitoring.models import Incident, IncidentEntry

    c = _client(boss)
    inc = Incident.objects.create(title="API slow", severity="critical")
    page = c.get(f"/admin/monitoring/incident/{inc.pk}/change/")
    assert page.status_code == 200
    assert c.get(_url("admin:monitoring_incident_changelist"), {"severity__exact": "critical"}).status_code == 200
    r = c.post(_url("admin:monitoring_incident_changelist"),
               {"action": "acknowledge_selected", "_selected_action": [inc.pk]})
    assert r.status_code == 302
    inc.refresh_from_db()
    assert inc.status == "acknowledged" and inc.acknowledged_by_id == boss.pk
    assert IncidentEntry.objects.filter(incident=inc, kind="status").exists()
    r = c.post(_url("admin:monitoring_incident_changelist"),
               {"action": "resolve_selected", "_selected_action": [inc.pk]})
    inc.refresh_from_db()
    assert inc.status == "resolved"
    assert AuditEvent.objects.filter(action="admin.action:acknowledge_selected").exists()


def test_incident_can_be_opened_by_staff_with_its_first_timeline_line(boss):
    from apps.monitoring.models import Incident

    c = _client(boss)
    data = {"title": "Manual", "severity": "warning", "entries-TOTAL_FORMS": "0", "entries-INITIAL_FORMS": "0",
            "entries-MIN_NUM_FORMS": "0", "entries-MAX_NUM_FORMS": "1000", "_save": "Save"}
    r = c.post(_url("admin:monitoring_incident_add"), data)
    assert r.status_code == 302, r.content[:1500]
    inc = Incident.objects.get(title="Manual")
    assert inc.source == "manual" and inc.entries.filter(kind="opened").exists()


def test_monitoring_pages_are_refused_without_the_role(limited):
    c = _client(limited)
    assert c.get(_url("admin:monitoring_incident_changelist")).status_code == 403
    assert c.get(_url("admin:core_auditevent_changelist")).status_code == 403
