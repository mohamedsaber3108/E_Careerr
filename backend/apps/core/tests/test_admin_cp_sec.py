"""Admin shell, step-up policy, dual approval, security centre, go-live checks, IP allowlist [admin-cp sec]."""
import importlib
import json
import time
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import pytest
from django.conf import settings as dj_settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.core.cache import cache
from django.test import Client, RequestFactory, override_settings
from django.urls import clear_url_caches
from django.utils import timezone

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.core import admin_security, admin_shell, admin_stepup, approvals
from apps.core.models import AdminNotification, AdminRoleAssignment, AuditEvent

User = get_user_model()
PW = "Str0ng-pass-123!"
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _gate_flags(db):
    """The security centre is gated by the security_console switch (off by default; spec 01 req 1.2)."""
    from apps.core.models import FeatureFlag

    FeatureFlag.objects.update_or_create(key="security_console", defaults={"label": "Security console", "is_enabled": True})


@pytest.fixture(autouse=True)
def _env():
    cache.clear()
    admin_shell._register()  # make sure the routes are registered, then rebuild the url table
    clear_url_caches()
    importlib.reload(importlib.import_module(dj_settings.ROOT_URLCONF))
    clear_url_caches()
    with override_settings(STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _user(email, *, superuser=True, role=None, staff=True):
    u = User.objects.create_user(email=email, password=PW, role="candidate")
    u.is_staff, u.is_superuser = staff, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if role:
        AdminRoleAssignment.objects.create(user=u, role=role)
    return u


def _client(user, mfa_session=False):
    c = Client()
    c.force_login(user)
    if mfa_session:
        s = c.session
        s[mfa.SESSION_KEY] = {"uid": user.pk, "at": time.time()}
        s.save()
    return c


def _device(user):
    return StaffMFA.objects.create(user=user, secret=mfa.new_secret(), confirmed_at=timezone.now())


def _req(user, method="get", data=None, path="/admin/x/"):
    rf = RequestFactory()
    request = getattr(rf, method)(path, data or {})
    request.user = user
    request.session = SessionStore()
    return request


# ── header, summary, copilot ────────────────────────────────────────────────
@pytest.mark.django_db
def test_header_has_bell_approvals_and_chat_drawer():
    r = _client(_user("a@x.test")).get("/admin/security-centre/")
    body = r.content.decode()
    assert r.status_code == 200
    assert "usam-bell" in body and "usam-approvals" in body and "usam-ai-drawer" in body and "shell.js" in body


@pytest.mark.django_db
def test_shell_js_is_shipped_and_uses_text_nodes_only():
    from pathlib import Path

    js = (Path(admin_shell.__file__).parent / "static" / "admin_brand" / "shell.js").read_text()
    assert "textContent" in js and "innerHTML" not in js


@pytest.mark.django_db
def test_summary_counts_unread_and_pending_for_a_permitted_role():
    from apps.core.admin_notifications import raise_notification

    raise_notification(category="health", severity="high", title="Queue stuck <b>x</b>", dedupe_key="t1")
    a, b = _user("a@x.test"), _user("b@x.test")
    approvals.register(approvals.ApprovalAction("t.act", "roles.view", "roles.view", lambda r: {}))
    approvals.create_request(user=b, action="t.act", payload={}, summary="do it")
    data = _client(a).get("/admin/shell/summary/").json()
    assert data["bell"]["count"] == 2 and any(i["title"].startswith("Queue stuck") for i in data["bell"]["items"])
    assert data["approvals"]["count"] == 1  # another person's request
    assert _client(b).get("/admin/shell/summary/").json()["approvals"]["count"] == 0  # own request is not counted


@pytest.mark.django_db
def test_summary_hides_what_the_role_cannot_see_and_refuses_non_staff():
    analyst = _user("an@x.test", superuser=False, role="source_manager")
    analyst.is_staff = True
    analyst.save()
    data = _client(analyst).get("/admin/shell/summary/")
    assert data.status_code in (200, 302, 403)
    if data.status_code == 200:
        assert data.json()["approvals"] is None and data.json()["copilot"] is False
    plain = _user("p@x.test", superuser=False, staff=False)
    assert _client(plain).get("/admin/shell/summary/").status_code in (302, 403)
    assert Client().get("/admin/shell/summary/").status_code == 302


@pytest.mark.django_db
def test_copilot_bridge_uses_the_existing_endpoint_and_checks_role_and_flag():
    from rest_framework.response import Response

    from apps.core.admin_api_views import AdminCopilotChatView

    c = _client(_user("a@x.test"))
    with mock.patch.object(AdminCopilotChatView, "post",
                           lambda self, request: Response({"response": "ok", "approvals": [{"id": 1, "summary": "s"}]})):
        r = c.post("/admin/shell/copilot/", json.dumps({"message": "hi"}), content_type="application/json")
        assert r.status_code == 200 and r.json()["response"] == "ok" and "url" in r.json()["approvals"][0]
        assert c.post("/admin/shell/copilot/", "{", content_type="application/json").status_code == 400
        assert c.post("/admin/shell/copilot/", json.dumps({"message": " "}), content_type="application/json").status_code == 400
        assert c.get("/admin/shell/copilot/").status_code == 405
        with mock.patch("apps.core.flags.is_enabled", return_value=False):
            assert c.post("/admin/shell/copilot/", json.dumps({"message": "hi"}), content_type="application/json").status_code == 403
        lacking = _client(_user("an@x.test", superuser=False, role="analyst"))
        assert lacking.post("/admin/shell/copilot/", json.dumps({"message": "hi"}), content_type="application/json").status_code in (302, 403)


# ── 1.2 page gate ────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_page_gate_needs_flag_code_and_probe():
    req = _req(_user("a@x.test"))
    assert admin_shell.module_visible(req, code="roles.view", probe=lambda: True) == (True, "")
    assert admin_shell.module_visible(req, probe=lambda: False) == (False, "unhealthy")
    assert admin_shell.module_visible(req, probe=lambda: 1 / 0) == (False, "unhealthy")
    low = _req(_user("an@x.test", superuser=False, role="analyst"))
    assert admin_shell.module_visible(low, code="roles.manage") == (False, "no_permission")
    with mock.patch("apps.core.flags.is_enabled", return_value=False):
        assert admin_shell.module_visible(req, flag="x") == (False, "flag_off")


@pytest.mark.django_db
def test_gate_decorator_maps_reasons_to_404_403_503():
    from django.core.exceptions import PermissionDenied
    from django.http import Http404, HttpResponse

    req = _req(_user("a@x.test"))

    @admin_shell.gate_page(flag="x")
    def v1(request):
        return HttpResponse("ok")

    with mock.patch("apps.core.flags.is_enabled", return_value=False), pytest.raises(Http404):
        v1(req)

    @admin_shell.gate_page(code="roles.manage")
    def v2(request):
        return HttpResponse("ok")

    with pytest.raises(PermissionDenied):
        v2(_req(_user("an@x.test", superuser=False, role="analyst")))

    @admin_shell.gate_page(probe=lambda: False)
    def v3(request):
        return HttpResponse("ok")

    assert v3(req).status_code == 503


# ── 3.2 step-up ──────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_step_up_is_off_while_mfa_is_off():
    assert admin_stepup.require(_req(_user("a@x.test")), "bulk_export") is None


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_step_up_page_then_password_opens_the_window_and_audits():
    u = _user("a@x.test")
    _device(u)
    c = _client(u, mfa_session=True)
    assert c.get("/admin/security/stepup/?next=/admin/").status_code == 200
    wrong = c.post("/admin/security/stepup/", {"method": "password", "secret": "nope", "next": "/admin/"})
    assert wrong.status_code == 200 and b"did not match" in wrong.content
    ok = c.post("/admin/security/stepup/", {"method": "password", "secret": PW, "next": "/admin/products/"})
    assert ok.status_code == 302 and ok["Location"] == "/admin/products/"
    assert admin_stepup.is_fresh(SimpleNamespace(user=u, session=c.session))
    actions = set(AuditEvent.objects.filter(action="admin.stepup").values_list("result", flat=True))
    assert actions == {"allowed", "denied"}


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_step_up_refuses_an_outside_next_and_locks_after_five_wrong_entries():
    u = _user("a@x.test")
    _device(u)
    c = _client(u, mfa_session=True)
    r = c.post("/admin/security/stepup/", {"method": "password", "secret": PW, "next": "https://evil.test/"})
    assert r.status_code == 302 and r["Location"] == "/admin/"
    cache.clear()
    c2 = _client(u, mfa_session=True)
    for _i in range(5):
        c2.post("/admin/security/stepup/", {"method": "password", "secret": "bad"})
    locked = c2.post("/admin/security/stepup/", {"method": "password", "secret": PW})
    assert locked.status_code == 403


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_step_up_by_two_step_code_shares_the_api_window():
    u = _user("a@x.test")
    d = _device(u)
    c = _client(u, mfa_session=True)
    r = c.post("/admin/security/stepup/", {"method": "code", "secret": mfa.totp_at(d.secret, mfa.current_step()), "next": "/admin/"})
    assert r.status_code == 302
    d.refresh_from_db()
    assert d.stepup_until and d.stepup_until > timezone.now()  # the same field RequiresStepUp reads


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_step_up_page_replays_the_original_post():
    u = _user("a@x.test")
    _device(u)
    c = _client(u, mfa_session=True)
    replay = json.dumps({"action": ["export_selected"], "_selected_action": ["1", "2"]})
    r = c.post("/admin/security/stepup/", {"method": "password", "secret": PW, "next": "/admin/x/", "replay": replay})
    body = r.content.decode()
    assert r.status_code == 200 and 'name="_selected_action" value="2"' in body and "csrfmiddlewaretoken" in body


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_require_returns_the_step_up_page_until_fresh():
    u = _user("a@x.test")
    _device(u)
    req = _req(u, "post", {"x": "1"})
    resp = admin_stepup.require(req, "bulk_export")
    assert resp is not None and resp.status_code == 200 and b"Bulk data export" in resp.content
    assert AuditEvent.objects.filter(action="admin.stepup_required", result="denied").exists()
    admin_stepup.mark_fresh(req)
    assert admin_stepup.require(req, "bulk_export") is None
    req.session[admin_stepup.SESSION_KEY]["at"] = time.time() - 3600
    assert admin_stepup.require(req, "bulk_export") is not None


# ── S12-c bulk confirmation ──────────────────────────────────────────────────
@pytest.mark.django_db
def test_bulk_action_over_one_row_needs_confirmation_once():
    u = _user("a@x.test")
    for i in range(3):
        _user(f"r{i}@x.test", superuser=False)
    ma = SimpleNamespace(model=User)
    req = _req(u, "post", {"action": "x", "_selected_action": ["1", "2"]}, path="/admin/accounts/user/")
    qs = User.objects.all()[:0] or User.objects.filter(email__startswith="r")
    resp = admin_stepup.guard_bulk(ma, req, qs, "mark_things")
    assert resp is not None and b"Yes, run it" in resp.content and b"mark things" in resp.content
    req2 = _req(u, "post", {"usam_bulk_confirmed": "1"}, path="/admin/accounts/user/")
    assert admin_stepup.guard_bulk(ma, req2, qs, "mark_things") is None
    req2.method = "POST"
    assert admin_stepup.guard_bulk(ma, req2, qs, "mark_things") is None  # a later step of the same action
    one = admin_stepup.guard_bulk(ma, _req(u, "post", {}), User.objects.filter(email="r0@x.test"), "mark_things")
    assert one is None  # one row: no page
    assert admin_stepup.guard_bulk(ma, _req(u, "get"), qs, "mark_things") is None


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True, ADMIN_BULK_STEPUP_ROWS=2, ADMIN_BULK_DELETE_STEPUP_ROWS=2)
def test_big_bulk_actions_and_deletes_need_step_up_first():
    u = _user("a@x.test")
    _device(u)
    for i in range(3):
        _user(f"r{i}@x.test", superuser=False)
    ma = SimpleNamespace(model=User)
    qs = User.objects.filter(email__startswith="r")
    resp = admin_stepup.guard_bulk(ma, _req(u, "post", {"action": "x"}), qs, "mark_things")
    assert b"Confirm it is you" in resp.content
    resp = admin_stepup.guard_bulk(ma, _req(u, "post", {"action": "delete_selected"}), qs, "delete_selected", is_delete=True)
    assert b"Confirm it is you" in resp.content and b"Mass delete" in resp.content
    assert admin_stepup.guard_bulk(ma, _req(u, "post", {}), User.objects.filter(email="r0@x.test"), "x", is_delete=True) is None


# ── 3.3 dual approval ───────────────────────────────────────────────────────
@pytest.mark.django_db
def test_dual_approval_blocks_self_approval_and_runs_once_for_another_person():
    ran = []
    approvals.register(approvals.ApprovalAction("t.dual", "roles.view", "roles.view", lambda r: ran.append(r.pk) or {"ok": 1}))
    a, b = _user("a@x.test"), _user("b@x.test")
    req = admin_stepup.submit_for_approval(_req(a), "t.dual", {"k": 1}, "change price")
    assert req is not None and req.status == "pending"
    assert admin_stepup.decide(_req(a), req.pk, True) is None and not ran  # self-approval
    done = admin_stepup.decide(_req(b), req.pk, True)
    assert done.status == "executed" and ran == [req.pk]
    assert admin_stepup.submit_for_approval(_req(a), "t.unknown", {}, "x") is None


# ── 09-2.3 / 2.4 security centre ────────────────────────────────────────────
@pytest.mark.django_db
def test_security_centre_shows_rules_fired_state_access_limits_and_runbooks():
    for _i in range(2):
        AuditEvent.objects.create(action="mfa.locked", actor_email="x@x.test", result="denied")
    r = _client(_user("a@x.test")).get("/admin/security-centre/")
    body = r.content.decode()
    assert r.status_code == 200
    for text in ("Brute-force sign-ins", "Unusual exports", "Coupon abuse", "Scraping egress", "Configuration changes",
                 "Privilege escalation", "Fired: 2", "Idle sign-out", "Absolute sign-out", "Runbooks"):
        assert text in body
    assert "/admin/security-centre/runbook/" in body


@pytest.mark.django_db
def test_security_centre_lists_the_latest_summary_run():
    from apps.monitoring.models import SecuritySummaryRun

    now = timezone.now()
    SecuritySummaryRun.objects.create(window_start=now - timedelta(hours=6), window_end=now, severity="high",
                                      findings=[{"rule": "mass_export", "severity": "high", "count": 7, "lines": ["a@x.test: 7"]}])
    body = _client(_user("a@x.test")).get("/admin/security-centre/").content.decode()
    assert "mass_export (7)" in body and "a@x.test: 7" in body


@pytest.mark.django_db
def test_security_centre_is_closed_to_a_role_without_audit_view():
    c = _client(_user("an@x.test", superuser=False, role="analyst"))
    assert c.get("/admin/security-centre/").status_code in (302, 403)
    assert Client().get("/admin/security-centre/").status_code == 302


@pytest.mark.django_db
def test_runbook_page_shows_a_known_file_and_404s_for_others():
    c = _client(_user("a@x.test"))
    slugs = [rb["slug"] for rb in admin_security.runbooks()]
    assert "credential-leak" in slugs
    assert c.get("/admin/security-centre/runbook/credential-leak/").status_code == 200
    assert c.get("/admin/security-centre/runbook/not-there/").status_code == 404
    assert c.get("/admin/security-centre/runbook/readme/").status_code == 404


# ── 10-4.1 go-live checks ───────────────────────────────────────────────────
@pytest.mark.django_db
def test_golive_page_lists_every_check_without_secret_values(monkeypatch):
    monkeypatch.setenv("PAYMENTS_USE_MOCK", "1")
    monkeypatch.setenv("SENTRY_DSN", "https://secretpublickey@sentry.test/1")
    r = _client(_user("a@x.test")).get("/admin/go-live/")
    body = r.content.decode()
    assert r.status_code == 200
    for text in ("DEBUG is off", "Allowed hosts", "HTTPS redirect", "HSTS", "Secure cookies", "FIELD_ENCRYPTION_KEY",
                 "No mock providers", "Celery beat", "Backups", "Error tracking", "PAYMENTS_USE_MOCK"):
        assert text in body
    assert "secretpublickey" not in body
    assert dj_settings.SECRET_KEY not in body


@pytest.mark.django_db
def test_golive_checks_fail_and_pass_on_the_real_settings():
    with override_settings(DEBUG=True, ALLOWED_HOSTS=["*"], SECURE_HSTS_SECONDS=0, SESSION_COOKIE_SECURE=False):
        by = {str(r["name"]): r["status"] for r in admin_security.golive_checks()}
    assert by["DEBUG is off"] == "fail" and by["Allowed hosts"] == "fail" and by["HSTS"] == "fail"
    assert by["Secure cookies"] == "fail"
    with override_settings(DEBUG=False, ALLOWED_HOSTS=["jobs.example.test"], SECURE_HSTS_SECONDS=31536000,
                           SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True, SECURE_SSL_REDIRECT=True):
        by = {str(r["name"]): r["status"] for r in admin_security.golive_checks()}
    assert by["DEBUG is off"] == by["Allowed hosts"] == by["HSTS"] == by["Secure cookies"] == "ok"


@pytest.mark.django_db
def test_golive_page_needs_system_health():
    assert _client(_user("an@x.test", superuser=False, role="analyst")).get("/admin/go-live/").status_code in (302, 403)


# ── M-20 IP allowlist ───────────────────────────────────────────────────────
def _mw(path, ip):
    mw = admin_security.AdminIPAllowlistMiddleware(lambda request: SimpleNamespace(status_code=200))
    return mw(RequestFactory().get(path, REMOTE_ADDR=ip)).status_code


def test_ip_allowlist_is_off_without_a_setting():
    assert _mw("/admin/", "8.8.8.8") == 200


def test_ip_allowlist_limits_only_the_admin_paths():
    with override_settings(ADMIN_IP_ALLOWLIST="10.0.0.0/8, 192.168.1.5, junk"):
        assert _mw("/admin/", "10.2.3.4") == 200
        assert _mw("/admin/login/", "192.168.1.5") == 200
        assert _mw("/admin/", "8.8.8.8") == 403
        assert _mw("/admin/", "") == 403
        assert _mw("/api/v1/jobs/", "8.8.8.8") == 200
    with override_settings(ADMIN_IP_ALLOWLIST=["2001:db8::/32"]):
        assert _mw("/admin/", "2001:db8::1") == 200 and _mw("/admin/", "2001:dc8::1") == 403
