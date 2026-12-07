"""PR 80 judge fixes: step-up everywhere, fail-closed audit, denial rows, export safety, gated paths."""
import csv
import io
import uuid
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.views import get_tokens_for_user
from apps.core import approvals, exports
from apps.core.models import (
    AdminNotification, AdminRoleAssignment, ApprovalRequest, AuditEvent, CustomRole, ExportJob, FeatureFlag,
    FeatureOverride,
)

User = get_user_model()
ADMIN = "/api/v1/admin-api/"


@pytest.fixture(autouse=True)
def _env(settings, tmp_path):
    cache.clear()
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.EXPORT_ROOT = str(tmp_path / "private_exports")


def _user(email, role="jobseeker", **kw):
    return User.objects.create_user(email=email, password=None, role=role, **kw)


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _mfa_client(user):
    """A client with an MFA session and NO step-up yet."""
    secret = mfa.new_secret()
    StaffMFA.objects.create(user=user, secret=secret, confirmed_at="2026-01-01T00:00:00Z")
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user, mfa=True)['access']}")
    return c, secret


def _step_up(c, secret):
    assert c.post("/api/v1/auth/mfa/step-up/", {"code": mfa.totp_at(secret, mfa.current_step())}, format="json").status_code == 200


def _break_audit(monkeypatch):
    """Make every audit write fail, as a full disk or a down table would."""
    monkeypatch.setattr("apps.core.audit.record", lambda **kw: None)


# ── 1. step-up on every state-changing admin action ───────────────────────────

@pytest.mark.django_db
def test_every_user_and_flag_write_needs_a_fresh_authenticator_code():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        admin = _user("su-admin@example.test", role="admin")
        target = _user("su-target@example.test")
        flag = FeatureFlag.objects.get(key="voice")
        c, secret = _mfa_client(admin)
        u = f"{ADMIN}users/{target.pk}"
        f = f"{ADMIN}feature-flags/{flag.uuid}"
        calls = [
            ("post", f"{u}/suspend/", {"reason": "r"}),
            ("post", f"{u}/reactivate/", {"reason": "r"}),
            ("post", f"{u}/password-reset/", {"reason": "r"}),
            ("post", f"{u}/plan/", {"plan_uuid": str(uuid.uuid4()), "reason": "r"}),
            ("delete", f"{u}/plan/{uuid.uuid4()}/", {"reason": "r"}),
            ("post", f"{u}/feature-grants/", {"feature_key": "voice", "enabled": False, "reason": "r"}),
            ("delete", f"{u}/feature-grants/1/", {"reason": "r"}),
            ("post", f"{f}/overrides/", {"scope_type": "audience", "scope_id": "candidate", "enabled": False, "reason": "r"}),
            ("delete", f"{f}/overrides/1/", {"reason": "r"}),
            ("patch", f"{f}/", {"is_enabled": False, "reason": "r"}),
        ]
        for method, url, body in calls:
            r = getattr(c, method)(url, body, format="json")
            assert r.status_code == 403, (method, url, r.status_code)
            assert r.json()["errors"]["code"] == "step_up_required", (method, url)
        assert FeatureFlag.objects.get(pk=flag.pk).is_enabled is True
        # after the code is accepted the same calls work
        _step_up(c, secret)
        assert c.post(f"{u}/suspend/", {"reason": "fraud"}, format="json").status_code == 200
        r = c.patch(f"{f}/", {"is_enabled": False, "reason": "incident 42"}, format="json")
        assert r.status_code == 200 and FeatureFlag.objects.get(pk=flag.pk).is_enabled is False
        ev = AuditEvent.objects.get(action="flags.global.set")
        assert ev.reason == "incident 42" and ev.before == {"is_enabled": True} and ev.after == {"is_enabled": False}


@pytest.mark.django_db
def test_the_flag_list_and_overrides_list_stay_readable_without_step_up():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        c, _ = _mfa_client(_user("su-read@example.test", role="admin"))
        flag = FeatureFlag.objects.get(key="voice")
        assert c.get(f"{ADMIN}feature-flags/").status_code == 200
        assert c.get(f"{ADMIN}feature-flags/{flag.uuid}/overrides/").status_code == 200


# ── 2. no audit row, no change (fail closed) ──────────────────────────────────

@pytest.mark.django_db
def test_approval_decision_is_rolled_back_when_the_audit_row_cannot_be_written(monkeypatch):
    alice, bob = _user("fc-a@example.test", role="admin"), _user("fc-b@example.test", role="admin")
    ran = []
    approvals.register(approvals.ApprovalAction("fc", "exports.run", "exports.run", lambda r: ran.append(1) or {}))
    req = approvals.create_request(user=alice, action="fc", payload={}, summary="x")
    _break_audit(monkeypatch)
    r = _client(bob).post(f"{ADMIN}approvals/{req.pk}/decide/", {"approve": True}, format="json")
    assert r.status_code == 503 and r.json()["errors"]["code"] == "audit_unavailable"
    assert ApprovalRequest.objects.get(pk=req.pk).status == "pending"


@pytest.mark.django_db
def test_creating_an_approval_request_leaves_nothing_when_the_audit_row_fails(monkeypatch):
    alice = _user("fc-c@example.test", role="admin")
    approvals.register(approvals.ApprovalAction("fc2", "exports.run", "exports.run", lambda r: {}))
    _break_audit(monkeypatch)
    with pytest.raises(approvals.AuditWriteFailed):
        approvals.create_request(user=alice, action="fc2", payload={}, summary="x")
    assert not ApprovalRequest.objects.exists()


@pytest.mark.django_db
def test_export_request_and_download_fail_closed(monkeypatch, django_capture_on_commit_callbacks):
    c = _client(_user("fc-exp@example.test", role="admin"))
    _break_audit(monkeypatch)
    r = c.post(f"{ADMIN}exports/", {"kind": "users", "reason": "x"}, format="json")
    assert r.status_code == 503 and not ExportJob.objects.exists()
    monkeypatch.undo()
    with django_capture_on_commit_callbacks(execute=True):
        d = c.post(f"{ADMIN}exports/", {"kind": "users", "reason": "x"}, format="json").json()["data"]
    token = c.get(f"{ADMIN}exports/{d['id']}/link/").json()["data"]["token"]
    _break_audit(monkeypatch)
    r = c.get(f"{ADMIN}exports/{d['id']}/download/?token={token}")
    assert r.status_code == 503  # no audit row, no file


@pytest.mark.django_db
def test_password_reset_sends_no_mail_when_the_audit_row_fails(monkeypatch):
    c = _client(_user("fc-pw@example.test", role="admin"))
    target = _user("fc-pw-t@example.test")
    mail.outbox.clear()
    _break_audit(monkeypatch)
    r = c.post(f"{ADMIN}users/{target.pk}/password-reset/", {"reason": "locked out"}, format="json")
    assert r.status_code == 503
    assert not [m for m in mail.outbox if "reset-password" in m.body]


@pytest.mark.django_db
def test_notification_action_and_global_switch_fail_closed(monkeypatch):
    from apps.core.admin_notifications import raise_notification

    c = _client(_user("fc-n@example.test", role="admin"))
    n = raise_notification(category="health", severity="high", title="x", dedupe_key="fc-n")
    flag = FeatureFlag.objects.get(key="voice")
    _break_audit(monkeypatch)
    assert c.post(f"{ADMIN}notifications/{n.pk}/action/", {"action": "ack"}, format="json").status_code == 503
    assert AdminNotification.objects.get(pk=n.pk).status == "open"
    assert c.patch(f"{ADMIN}feature-flags/{flag.uuid}/", {"is_enabled": False}, format="json").status_code == 503
    assert FeatureFlag.objects.get(pk=flag.pk).is_enabled is True


# ── 3. refusals leave their audit row ─────────────────────────────────────────

@pytest.mark.django_db
def test_self_approval_leaves_a_denial_row():
    alice = _user("dn-a@example.test", role="admin")
    approvals.register(approvals.ApprovalAction("dn", "exports.run", "exports.run", lambda r: {}))
    req = approvals.create_request(user=alice, action="dn", payload={}, summary="x")
    r = _client(alice).post(f"{ADMIN}approvals/{req.pk}/decide/", {"approve": True}, format="json")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "self_approval_blocked"
    row = AuditEvent.objects.get(action="approvals.decide", reason="self_approval_blocked")
    assert row.result == "denied" and row.actor_id == alice.pk and row.target == f"approval:{req.pk}"
    assert ApprovalRequest.objects.get(pk=req.pk).status == "pending"


@pytest.mark.django_db
def test_an_expired_request_stays_expired_and_leaves_a_denial_row():
    alice, bob = _user("ex-a@example.test", role="admin"), _user("ex-b@example.test", role="admin")
    approvals.register(approvals.ApprovalAction("ex", "exports.run", "exports.run", lambda r: {}))
    req = approvals.create_request(user=alice, action="ex", payload={}, summary="x", ttl_hours=-1)
    r = _client(bob).post(f"{ADMIN}approvals/{req.pk}/decide/", {"approve": True}, format="json")
    assert r.status_code == 409 and r.json()["errors"]["code"] == "expired"
    assert ApprovalRequest.objects.get(pk=req.pk).status == "expired"  # the update was not rolled back
    assert AuditEvent.objects.filter(action="approvals.decide", reason="expired", result="denied").exists()


@pytest.mark.django_db
def test_requester_who_lost_permission_is_audited():
    ua = _user("lp-a@example.test")
    role = CustomRole.objects.create(name="LP", permissions=["exports.run"])
    a = AdminRoleAssignment.objects.create(user=ua, role=f"custom:{role.pk}")
    bob = _user("lp-b@example.test", role="admin")
    ran = []
    approvals.register(approvals.ApprovalAction("lp", "exports.run", "exports.run", lambda r: ran.append(1) or {}))
    req = approvals.create_request(user=ua, action="lp", payload={}, summary="x")
    a.delete()
    r = _client(bob).post(f"{ADMIN}approvals/{req.pk}/decide/", {"approve": True}, format="json")
    assert r.json()["data"]["status"] == "failed" and ran == []
    assert AuditEvent.objects.filter(action="approvals.approve", reason="requester_lost_permission",
                                     result="denied", target=f"approval:{req.pk}").exists()


@pytest.mark.django_db
def test_a_non_staff_or_inactive_approver_cannot_decide():
    alice = _user("na-a@example.test", role="admin")
    approvals.register(approvals.ApprovalAction("na", "exports.run", "exports.run", lambda r: {}))
    req = approvals.create_request(user=alice, action="na", payload={}, summary="x")
    plain = _user("na-plain@example.test")
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=req.pk, approver=plain, approve=True)
    assert e.value.code == "not_allowed"
    inactive = _user("na-off@example.test", role="admin")
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=req.pk, approver=inactive, approve=True)
    assert e.value.code == "not_allowed"
    assert AuditEvent.objects.filter(action="approvals.decide", reason="approver_not_allowed").count() == 2
    assert ApprovalRequest.objects.get(pk=req.pk).status == "pending"
    # and over the API a plain user never reaches the decision
    assert _client(plain).post(f"{ADMIN}approvals/{req.pk}/decide/", {"approve": True}, format="json").status_code == 403


# ── 4. export throttle and pending cap ────────────────────────────────────────

@pytest.mark.django_db
def test_exports_are_rate_limited_per_user(monkeypatch):
    from rest_framework.throttling import SimpleRateThrottle

    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "admin_exports", "2/hour")
    c = _client(_user("th-a@example.test", role="admin"))
    body = {"kind": "users", "reason": "x"}
    assert c.post(f"{ADMIN}exports/", body, format="json").status_code == 201
    assert c.post(f"{ADMIN}exports/", body, format="json").status_code == 201
    assert c.post(f"{ADMIN}exports/", body, format="json").status_code == 429
    other = _client(_user("th-b@example.test", role="admin"))
    assert other.post(f"{ADMIN}exports/", body, format="json").status_code == 201


@pytest.mark.django_db
@override_settings(EXPORT_MAX_PENDING=2)
def test_pending_exports_are_capped_per_user():
    c = _client(_user("cap-a@example.test", role="admin"))
    body = {"kind": "users", "reason": "x"}
    assert c.post(f"{ADMIN}exports/", body, format="json").status_code == 201
    assert c.post(f"{ADMIN}exports/", body, format="json").status_code == 201
    r = c.post(f"{ADMIN}exports/", body, format="json")
    assert r.status_code == 429 and r.json()["errors"]["code"] == "too_many_pending"
    ExportJob.objects.update(status="done")
    assert c.post(f"{ADMIN}exports/", body, format="json").status_code == 201


# ── 5, 6, 8. file safety and queueing ─────────────────────────────────────────

@pytest.mark.django_db
def test_spreadsheet_formulas_in_exported_text_are_defused(django_capture_on_commit_callbacks):
    from tests.factories import JobFactory

    JobFactory(title='=HYPERLINK("http://evil.test","click")')
    JobFactory(title="+1+1")
    JobFactory(title="-2+3")
    JobFactory(title="@SUM(A1)")
    JobFactory(title="Normal title")
    c = _client(_user("csv-a@example.test", role="admin"))
    with django_capture_on_commit_callbacks(execute=True):
        d = c.post(f"{ADMIN}exports/", {"kind": "jobs", "reason": "audit"}, format="json").json()["data"]
    job = ExportJob.objects.get(pk=d["id"])
    rows = list(csv.reader(io.StringIO(exports.read_export_bytes(job.file_path).decode("utf-8"), newline="")))
    titles = {r[1] for r in rows[2:]}
    assert {"'=HYPERLINK(\"http://evil.test\",\"click\")", "'+1+1", "'-2+3", "'@SUM(A1)", "Normal title"} <= titles
    assert not any(t[:1] in "=+-@" for t in titles)


def test_safe_cell_leaves_numbers_and_plain_text_alone():
    assert exports.safe_cell(5) == 5 and exports.safe_cell(-5) == -5 and exports.safe_cell(True) is True
    assert exports.safe_cell("abc") == "abc" and exports.safe_cell("") == ""
    assert exports.safe_cell("=1") == "'=1" and exports.safe_cell("\tx") == "'\tx"


@pytest.mark.django_db
def test_export_files_are_kept_outside_the_served_media_folder(settings, django_capture_on_commit_callbacks):
    c = _client(_user("loc-a@example.test", role="admin"))
    with django_capture_on_commit_callbacks(execute=True):
        d = c.post(f"{ADMIN}exports/", {"kind": "users", "reason": "x"}, format="json").json()["data"]
    path = ExportJob.objects.get(pk=d["id"]).file_path
    assert path.startswith(settings.EXPORT_ROOT)
    assert not path.startswith(settings.MEDIA_ROOT)
    import os

    assert (os.stat(settings.EXPORT_ROOT).st_mode & 0o077) == 0  # private folder


@pytest.mark.django_db
def test_an_export_root_inside_the_media_folder_is_refused(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.EXPORT_ROOT = str(tmp_path / "media" / "exports")
    with pytest.raises(RuntimeError):
        exports.export_dir()


@pytest.mark.django_db
def test_the_build_starts_only_after_the_commit(django_capture_on_commit_callbacks):
    c = _client(_user("oc-a@example.test", role="admin"))
    with django_capture_on_commit_callbacks() as callbacks:  # collected, not run
        d = c.post(f"{ADMIN}exports/", {"kind": "users", "reason": "x"}, format="json").json()["data"]
    assert len(callbacks) == 1
    assert ExportJob.objects.get(pk=d["id"]).status == "queued"  # nothing ran yet
    callbacks[0]()
    assert ExportJob.objects.get(pk=d["id"]).status == "done"


@pytest.mark.django_db
def test_a_large_export_is_queued_after_the_approval_commits(settings, django_capture_on_commit_callbacks):
    settings.EXPORT_APPROVAL_THRESHOLD = 0
    alice, bob = _user("lg-a@example.test", role="admin"), _user("lg-b@example.test", role="admin")
    d = _client(alice).post(f"{ADMIN}exports/", {"kind": "users", "reason": "x"}, format="json").json()["data"]
    assert d["status"] == "awaiting_approval"
    with django_capture_on_commit_callbacks() as callbacks:
        r = _client(bob).post(f"{ADMIN}approvals/{d['approval_id']}/decide/", {"approve": True}, format="json")
    assert r.json()["data"]["status"] == "executed"
    assert len(callbacks) == 1  # queued by on_commit, not inside the approval transaction
    assert ExportJob.objects.get(pk=d["id"]).status == "queued"
    callbacks[0]()
    assert ExportJob.objects.get(pk=d["id"]).status == "done"


# ── 9. switch-off paths ───────────────────────────────────────────────────────

def _off(key):
    FeatureFlag.objects.filter(key=key).update(is_enabled=False)
    cache.clear()


def _flag_refusal(r):
    return r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"


@pytest.mark.django_db
def test_question_audio_is_gated_by_the_voice_switch():
    c = _client(_user("qa-a@example.test"))
    _off("voice")
    assert _flag_refusal(c.get("/api/v1/interviews/1/question-audio/0/"))


@pytest.mark.django_db
def test_other_rashid_and_recommendation_entry_points_are_gated():
    from tests.factories import JobFactory

    job = JobFactory()
    c = _client(_user("gp-a@example.test"))
    _off("rashid")
    _off("recommendations")
    assert _flag_refusal(c.post("/api/v1/intelligence/rashid/chat/", {"message": "hi"}, format="json"))
    assert _flag_refusal(c.get(f"/api/v1/jobs/{job.slug}/ask-rashid/"))
    assert _flag_refusal(c.get("/api/v1/profile/profile/matches/"))
    assert _flag_refusal(c.post("/api/v1/profile/profile/calculate_matches/", {}, format="json"))


@pytest.mark.django_db
def test_background_tasks_skip_when_their_switch_is_off():
    from apps.rashid.tasks import check_all_user_triggers
    from apps.scraper.orchestrator import scrape_all_sources_orchestrated, scrape_single_source_orchestrated
    from apps.scraper.tasks import scrape_single_url

    _off("rashid")
    _off("scraping")
    skipped = {"skipped": "feature_disabled"}
    assert check_all_user_triggers() == skipped
    assert scrape_single_url("https://example.test/careers") == skipped
    assert scrape_single_source_orchestrated("00000000-0000-0000-0000-000000000000") == skipped
    assert scrape_all_sources_orchestrated.run() == skipped


@pytest.mark.django_db
def test_the_recommendation_tool_obeys_the_switch():
    from apps.intelligence.tool_registry import TOOL_REGISTRY, ToolContext

    u = _user("tool-a@example.test")
    _off("recommendations")
    out = TOOL_REGISTRY.execute("get_recommendations", ToolContext(user_id=u.pk, args={"limit": 3}))
    assert "switched off" in out.text


# ── websocket (no database: the switch and the conversation are stubbed) ────────

@pytest.fixture
def anyio_backend():
    return "asyncio"


class _FakeUser:
    is_authenticated = True
    pk = 1
    id = 1


@pytest.fixture
def ws_env(settings, monkeypatch):
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    state = {"on": True}
    monkeypatch.setattr("apps.core.flags.is_enabled", lambda key, **kw: state["on"])

    async def conv(self):
        return object()

    async def zero(self):
        return 1  # an existing conversation: no greeting, no AI call

    monkeypatch.setattr("apps.rashid.consumers.RashidConsumer.create_conversation", conv)
    monkeypatch.setattr("apps.rashid.consumers.RashidConsumer.get_message_count", zero)

    async def active(self):
        return True  # these tests run without a database

    monkeypatch.setattr("apps.rashid.consumers.RashidConsumer.user_still_active", active)
    return state


def _comm():
    from channels.testing import WebsocketCommunicator

    from apps.rashid.consumers import RashidConsumer

    comm = WebsocketCommunicator(RashidConsumer.as_asgi(), "/ws/rashid/")
    comm.scope["user"] = _FakeUser()
    comm.scope["url_route"] = {"kwargs": {}}
    return comm


@pytest.mark.anyio
async def test_websocket_is_refused_with_4403_when_rashid_is_off(ws_env):
    ws_env["on"] = False
    connected, code = await _comm().connect()
    assert connected is False and code == 4403


@pytest.mark.anyio
async def test_an_open_socket_is_closed_when_the_switch_goes_off(ws_env):
    comm = _comm()
    connected, _ = await comm.connect()
    assert connected is True
    ws_env["on"] = False
    await comm.send_json_to({"type": "typing"})
    msg = await comm.receive_json_from(timeout=5)
    assert msg["type"] == "error"
    out = await comm.receive_output(timeout=5)
    assert out["type"] == "websocket.close" and out["code"] == 4403


# ── staff accounts are protected on every action ──────────────────────────────

@pytest.mark.django_db
def test_every_action_on_a_staff_account_needs_a_super_admin():
    admin = _client(_user("pr-admin@example.test", role="admin"))
    staff = _user("pr-staff@example.test")
    AdminRoleAssignment.objects.create(user=staff, role="analyst")
    u = f"{ADMIN}users/{staff.pk}"
    for url, body in [
        (f"{u}/suspend/", {"reason": "r"}), (f"{u}/reactivate/", {"reason": "r"}),
        (f"{u}/password-reset/", {"reason": "r"}), (f"{u}/plan/", {"plan_uuid": str(uuid.uuid4()), "reason": "r"}),
        (f"{u}/feature-grants/", {"feature_key": "voice", "enabled": False, "reason": "r"}),
    ]:
        r = admin.post(url, body, format="json")
        assert r.status_code in (403, 404) and (r.status_code == 404 or r.json()["errors"]["code"] == "staff_protected"), url
    assert admin.delete(f"{u}/feature-grants/1/", {"reason": "r"}, format="json").status_code == 403
    assert admin.delete(f"{u}/plan/{uuid.uuid4()}/", {"reason": "r"}, format="json").status_code == 403


# ── audit filter is exact ─────────────────────────────────────────────────────

@pytest.mark.django_db
def test_user_detail_shows_audit_rows_of_that_user_only():
    c = _client(_user("af-a@example.test", role="admin"))
    t = _user("af-t@example.test")
    AuditEvent.objects.create(actor=None, action="x.mine", target=f"user:{t.pk}", result="allowed")
    AuditEvent.objects.create(actor=None, action="x.mine2", target=f"user:{t.pk} role:analyst", result="allowed")
    AuditEvent.objects.create(actor=None, action="x.other", target=f"user:{t.pk}0", result="allowed")
    AuditEvent.objects.create(actor=None, action="x.other2", target=f"user:1{t.pk}", result="allowed")
    actions = {a["action"] for a in c.get(f"{ADMIN}users/{t.pk}/").json()["data"]["audit"]}
    assert {"x.mine", "x.mine2"} <= actions and not ({"x.other", "x.other2"} & actions)


# ── the switched-on case really works, not only "not refused" ─────────────────

@pytest.mark.django_db
def test_switched_on_features_really_answer():
    c = _client(_user("on-a@example.test"))
    r = c.get("/api/v1/career/recommendations/")
    assert r.status_code == 200 and not _flag_refusal(r)
    r = c.get("/api/v1/rashid/conversations/")
    assert r.status_code == 200 and r.json()["data"]["results"] == []
