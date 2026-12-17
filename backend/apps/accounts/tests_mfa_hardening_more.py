"""PR 79 judge fixes, part 2: staff doors, brute force, grants, break-glass. Helpers come from part 1."""
import re
import uuid
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.tests_mfa_hardening import _client, _code, _device, _staff
from apps.accounts.views import get_tokens_for_user
from apps.core.models import AdminRoleAssignment, AuditEvent, CustomRole

User = get_user_model()
CONVERTER = re.compile(r"<(?:(\w+):)?(\w+)>")
FAKE = {"uuid": str(uuid.uuid4()), "int": "1", "str": "x", "slug": "x", "path": "x"}


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    mail.outbox.clear()


def _fill(route: str) -> str:
    route = re.sub(r"\(\?P<[^>]+>[^)]*\)", "x", route.replace("^", "").replace("$", ""))
    return "/" + CONVERTER.sub(lambda m: FAKE.get(m.group(1) or "str", "x"), route.replace("\\.", ".").replace("/?", ""))


def _walk_with_prefix(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk_with_prefix(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p


def _staff_mfa_urls():
    urls = []
    for route, p in _walk_with_prefix(get_resolver().url_patterns):
        cls = getattr(p.callback, "cls", None)
        if cls and mfa.IsStaffMFA in (getattr(cls, "permission_classes", None) or []):
            urls.append(_fill(route))
    return sorted(set(urls))


# ═══ 1. every staff door has the gate ═══════════════════════════════════════════

def test_the_staff_mfa_views_exist():
    assert len(_staff_mfa_urls()) >= 10  # 2 in accounts and 9 in intelligence used the bare IsAdminUser


@pytest.mark.django_db
def test_every_staff_mfa_view_refuses_a_password_only_session_and_a_missing_device():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        urls = _staff_mfa_urls()
        with_device = _staff("gate-one@example.test")
        _device(with_device)
        no_device = _staff("gate-two@example.test")
        password_only, nodev_client = _client(with_device, mfa_claim=False), _client(no_device, mfa_claim=False)
        for url in urls:
            for method in ("get", "post"):
                r = getattr(password_only, method)(url, {}, format="json")
                assert r.status_code == 403 and r.json()["errors"]["code"] == "mfa_required", (method, url, r.status_code)
                r = getattr(nodev_client, method)(url, {}, format="json")
                assert r.status_code == 403 and r.json()["errors"]["code"] == "mfa_enroll_required", (method, url)


@pytest.mark.django_db
def test_a_staff_view_works_with_an_mfa_session():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        u = _staff("gate-ok@example.test")
        _device(u)
        assert _client(u, mfa_claim=True).get("/api/v1/auth/users/").status_code == 200


@pytest.mark.django_db
def test_rashid_config_patch_needs_the_mfa_session():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        u = _staff("gate-rc@example.test")
        _device(u)
        r = _client(u, mfa_claim=False).patch("/api/v1/rashid/config/", {"temperature": 0.5}, format="json")
        assert r.status_code == 403 and "Two-step" in r.json()["message"]
        assert _client(u, mfa_claim=True).patch("/api/v1/rashid/config/", {"temperature": 0.5}, format="json").status_code == 200


@pytest.mark.django_db
def test_accounts_isadmin_permission_and_email_preview_use_the_gate():
    from django.test import RequestFactory
    from rest_framework.request import Request

    from apps.accounts.permissions import IsAdmin
    from apps.emails.views import EmailPreviewView

    with override_settings(ADMIN_MFA_REQUIRED=True):
        u = _staff("gate-misc@example.test")
        _device(u)
        raw = RequestFactory().get("/x/")
        raw.user = u
        dr = Request(raw)
        dr._user, dr.auth = u, None  # password-only session
        assert IsAdmin().has_permission(dr, None) is False
        dr.auth = {"mfa": True}
        assert IsAdmin().has_permission(dr, None) is True

        raw2 = RequestFactory().get("/emails/preview/1/")
        raw2.user = u
        raw2.session = {}
        resp = EmailPreviewView().get(raw2, template_id=1)
        assert resp.status_code == 403 and b"Two-step" in resp.content


# ── Django admin ──────────────────────────────────────────────────────────────

def _django_client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.mark.django_db
def test_django_admin_needs_a_code_after_the_password(settings):
    with override_settings(ADMIN_MFA_REQUIRED=True, STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"):
        u = _staff("dj-one@example.test", role="admin")
        secret = _device(u)
        c = _django_client(u)
        base = "/" + settings.ADMIN_URL.lstrip("/")
        r = c.get(base)
        assert r.status_code == 302 and "login" in r["Location"]  # password alone is not enough
        r = c.get(base + "login/?next=" + base)
        assert r.status_code == 200 and b"Two-step sign-in" in r.content
        r = c.post(base + "login/", {"code": "000000", "next": base})
        assert r.status_code == 403 and b"not right" in r.content
        code = _code(secret)  # one code for both posts: a new 30 s window between them would make a new code
        r = c.post(base + "login/", {"code": code, "next": base})
        assert r.status_code == 302
        assert c.get(base).status_code == 200  # now the admin opens
        c2 = _django_client(u)  # the same code is not accepted twice
        r = c2.post(base + "login/", {"code": code, "next": base})
        assert r.status_code == 403 and b"already used" in r.content
        assert AuditEvent.objects.filter(action="mfa.admin_login", result="allowed").exists()


@pytest.mark.django_db
def test_django_admin_without_a_device_enrols_on_the_sign_in_page(settings):
    with override_settings(ADMIN_MFA_REQUIRED=True, STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"):
        u = _staff("dj-two@example.test", role="admin")
        c = _django_client(u)
        base = "/" + settings.ADMIN_URL.lstrip("/")
        assert c.get(base).status_code == 302
        r = c.get(base + "login/")
        assert r.status_code == 200 and b"<svg" in r.content and b"admin/console" not in r.content


@pytest.mark.django_db
def test_django_admin_is_unchanged_when_mfa_is_off(settings):
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"):
        u = _staff("dj-three@example.test", role="admin")
        assert _django_client(u).get("/" + settings.ADMIN_URL.lstrip("/")).status_code == 200


# ═══ 2. brute force ═══════════════════════════════════════════════════════════

@pytest.mark.django_db
def test_five_wrong_codes_lock_the_device_for_fifteen_minutes_with_audit_rows():
    u = _staff("bf-one@example.test")
    secret = _device(u)
    c = _client(u)
    for i in range(4):
        r = c.post("/api/v1/auth/mfa/step-up/", {"code": "000000"}, format="json")
        assert r.status_code == 401 and r.json()["errors"]["code"] == "bad_code", i
    r = c.post("/api/v1/auth/mfa/step-up/", {"code": "000000"}, format="json")
    assert r.status_code == 429 and r.json()["errors"]["code"] == "mfa_locked"
    assert c.post("/api/v1/auth/mfa/step-up/", {"code": _code(secret)}, format="json").status_code == 429
    dev = StaffMFA.objects.get(user=u)
    assert dev.locked_until and dev.locked_until > timezone.now() + timedelta(minutes=14)
    assert AuditEvent.objects.filter(action="mfa.step_up", result="denied", reason="wrong_code").count() == 5
    assert AuditEvent.objects.filter(action="mfa.locked", result="denied").count() == 1
    assert AuditEvent.objects.filter(action="mfa.locked_attempt").count() == 1
    assert any("locked" in m.subject.lower() for m in mail.outbox)
    StaffMFA.objects.filter(user=u).update(locked_until=timezone.now() - timedelta(seconds=1))
    assert c.post("/api/v1/auth/mfa/step-up/", {"code": _code(secret)}, format="json").status_code == 200


@pytest.mark.django_db
def test_failures_older_than_ten_minutes_do_not_add_up():
    u = _staff("bf-two@example.test")
    _device(u)
    c = _client(u)
    for _ in range(4):
        c.post("/api/v1/auth/mfa/step-up/", {"code": "000000"}, format="json")
    StaffMFA.objects.filter(user=u).update(window_started_at=timezone.now() - timedelta(minutes=11))
    assert c.post("/api/v1/auth/mfa/step-up/", {"code": "000000"}, format="json").status_code == 401
    assert StaffMFA.objects.get(user=u).failed_count == 1


@pytest.mark.django_db
def test_the_limit_is_per_user_across_all_endpoints():
    u = _staff("bf-three@example.test")
    _device(u)
    token = mfa.make_login_token(u)
    api = APIClient()
    for _ in range(2):
        assert api.post("/api/v1/auth/mfa/verify/", {"mfa_token": token, "code": "111111"}, format="json").status_code == 401
    c = _client(u)
    for _ in range(2):
        assert c.post("/api/v1/auth/mfa/step-up/", {"code": "111111"}, format="json").status_code == 401
    fresh = mfa.make_login_token(u)  # a new ticket does not reset the count
    r = api.post("/api/v1/auth/mfa/verify/", {"mfa_token": fresh, "code": "111111"}, format="json")
    assert r.status_code == 429 and r.json()["errors"]["code"] == "mfa_locked"


@pytest.mark.django_db
def test_enrolment_confirm_is_limited_too():
    u = _staff("bf-four@example.test")
    c = _client(u, mfa_claim=False)
    c.post("/api/v1/auth/mfa/enroll/")
    for _ in range(4):
        assert c.post("/api/v1/auth/mfa/confirm/", {"code": "000000"}, format="json").status_code == 400
    assert c.post("/api/v1/auth/mfa/confirm/", {"code": "000000"}, format="json").status_code == 429


@pytest.mark.django_db
def test_the_login_ticket_is_used_up_after_three_tries_and_burned_by_a_success():
    u = _staff("bf-five@example.test")
    secret = _device(u)
    api = APIClient()
    t1 = mfa.make_login_token(u)
    for _ in range(3):
        assert api.post("/api/v1/auth/mfa/verify/", {"mfa_token": t1, "code": "222222"}, format="json").status_code == 401
    r = api.post("/api/v1/auth/mfa/verify/", {"mfa_token": t1, "code": _code(secret, 1)}, format="json")
    assert r.status_code == 401 and r.json()["errors"]["code"] == "mfa_token_invalid"
    StaffMFA.objects.filter(user=u).update(failed_count=0, window_started_at=None)
    t2 = mfa.make_login_token(u)
    assert api.post("/api/v1/auth/mfa/verify/", {"mfa_token": t2, "code": _code(secret, 1)}, format="json").status_code == 200
    again = api.post("/api/v1/auth/mfa/verify/", {"mfa_token": t2, "code": _code(secret, -1)}, format="json")
    assert again.status_code == 401 and again.json()["errors"]["code"] == "mfa_token_invalid"


@pytest.mark.django_db
def test_a_used_code_gets_the_wait_message_and_is_not_counted_as_a_failure():
    u = _staff("bf-six@example.test")
    secret = _device(u)
    c = _client(u)
    code = _code(secret)
    assert c.post("/api/v1/auth/mfa/step-up/", {"code": code}, format="json").status_code == 200
    for _ in range(6):  # more than the limit: reuse never locks
        r = c.post("/api/v1/auth/mfa/step-up/", {"code": code}, format="json")
        assert r.status_code == 401 and r.json()["errors"]["code"] == "code_reused"
        assert "Wait for the next code" in r.json()["message"]
    assert StaffMFA.objects.get(user=u).failed_count == 0


@pytest.mark.django_db
def test_enrol_confirm_and_step_up_leave_audit_rows_and_enrol_sends_mail():
    u = _staff("au-one@example.test")
    c = _client(u, mfa_claim=False)
    secret = c.post("/api/v1/auth/mfa/enroll/").json()["data"]["secret"]
    assert AuditEvent.objects.filter(action="mfa.enrol_started", actor=u).exists()
    assert any("setup was started" in m.subject for m in mail.outbox)
    c.post("/api/v1/auth/mfa/confirm/", {"code": _code(secret)}, format="json")
    assert AuditEvent.objects.filter(action="mfa.enrol_confirmed", actor=u).exists()
    assert any("is now on" in m.subject for m in mail.outbox)
    assert AuditEvent.objects.filter(action="mfa.enrol_confirm", result="allowed").exists()
    assert _client(u).post("/api/v1/auth/mfa/step-up/", {"code": _code(secret, 1)}, format="json").status_code == 200
    assert AuditEvent.objects.filter(action="mfa.step_up", result="allowed").exists()


# ═══ 3. role grants cannot climb ═══════════════════════════════════════════════

@pytest.mark.django_db
def test_a_granter_cannot_give_a_role_that_holds_more_than_they_hold():
    granter = User.objects.create_user(email="gr-one@example.test", password=None, role="jobseeker")
    role = CustomRole.objects.create(name="Grant desk", permissions=["roles.manage", "roles.view", "reports.view"])
    AdminRoleAssignment.objects.create(user=granter, role=f"custom:{role.pk}")
    target = User.objects.create_user(email="gr-two@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(granter)
    url = "/api/v1/admin-api/roles/assignments/"
    r = c.post(url, {"user_id": target.pk, "role": "finance_operator", "reason": "x"}, format="json")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "exceeds_your_permissions"
    assert "finance.refund" in r.json()["message"]
    assert not AdminRoleAssignment.objects.filter(user=target).exists()
    assert AuditEvent.objects.filter(action="roles.grant", result="denied", reason__startswith="exceeds_granter").exists()
    big = CustomRole.objects.create(name="Big", permissions=["finance.refund"])
    assert c.post(url, {"user_id": target.pk, "role": f"custom:{big.pk}", "reason": "x"}, format="json").status_code == 403
    assert c.post(url, {"user_id": target.pk, "role": "analyst", "reason": "x"}, format="json").status_code == 201


@pytest.mark.django_db
def test_a_super_admin_can_give_any_role():
    root = User.objects.create_user(email="gr-root@example.test", password=None, role="jobseeker")
    root.is_superuser = True
    root.save(update_fields=["is_superuser"])
    target = User.objects.create_user(email="gr-three@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(root)
    r = c.post("/api/v1/admin-api/roles/assignments/",
               {"user_id": target.pk, "role": "finance_operator", "reason": "x"}, format="json")
    assert r.status_code == 201


# ═══ 4. break-glass, recovery codes, reset rank ═════════════════════════════════

@pytest.mark.django_db
def test_recovery_codes_can_be_regenerated_with_step_up_and_the_old_ones_die():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        u = _staff("rc-one@example.test")
        secret = _device(u)
        old, hashes = mfa.make_backup_codes()
        StaffMFA.objects.filter(user=u).update(backup_code_hashes=hashes)
        c = _client(u)
        r = c.post("/api/v1/auth/mfa/recovery-codes/", {}, format="json")
        assert r.status_code == 403 and r.json()["errors"]["code"] == "step_up_required"
        assert c.post("/api/v1/auth/mfa/step-up/", {"code": _code(secret)}, format="json").status_code == 200
        r = c.post("/api/v1/auth/mfa/recovery-codes/", {}, format="json")
        assert r.status_code == 200 and len(r.json()["data"]["recovery_codes"]) == mfa.BACKUP_COUNT
        new = r.json()["data"]["recovery_codes"]
        assert AuditEvent.objects.filter(action="mfa.recovery_codes_regenerated", actor=u).exists()
        assert any("recovery codes" in m.subject.lower() for m in mail.outbox)
        tok = mfa.make_login_token(u)
        assert APIClient().post("/api/v1/auth/mfa/verify/", {"mfa_token": tok, "code": old[0]}, format="json").status_code == 401
        tok = mfa.make_login_token(u)
        assert APIClient().post("/api/v1/auth/mfa/verify/", {"mfa_token": tok, "code": new[0]}, format="json").status_code == 200


@pytest.mark.django_db
def test_using_a_recovery_code_warns_when_two_or_fewer_are_left():
    u = _staff("rc-two@example.test")
    _device(u)
    codes, hashes = mfa.make_backup_codes()
    StaffMFA.objects.filter(user=u).update(backup_code_hashes=hashes[:4])  # four left
    api = APIClient()
    r = api.post("/api/v1/auth/mfa/verify/", {"mfa_token": mfa.make_login_token(u), "code": codes[0]}, format="json")
    assert r.json()["data"]["recovery_codes_left"] == 3 and r.json()["data"]["recovery_low"] is False
    r = api.post("/api/v1/auth/mfa/verify/", {"mfa_token": mfa.make_login_token(u), "code": codes[1]}, format="json")
    assert r.json()["data"]["recovery_codes_left"] == 2 and r.json()["data"]["recovery_low"] is True
    st = _client(u).get("/api/v1/auth/mfa/status/").json()["data"]
    assert st["recovery_codes_left"] == 2 and st["recovery_low"] is True
    assert AuditEvent.objects.filter(action="mfa.recovery_code_used").count() == 2


@pytest.mark.django_db
def test_the_cli_break_glass_resets_signs_out_emails_and_audits():
    from django.core.management.base import CommandError
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

    u = _staff("cli-one@example.test")
    _device(u)
    get_tokens_for_user(u)  # creates a refresh token row
    call_command("reset_staff_mfa", email="CLI-one@example.test", reason="lost phone")
    assert not StaffMFA.objects.filter(user=u).exists()
    ev = AuditEvent.objects.get(action="mfa.reset", actor_email="cli")
    assert ev.reason == "lost phone" and ev.after["sessions_revoked"] >= 1
    assert BlacklistedToken.objects.filter(token__user=u).exists()
    assert any("reset" in m.subject.lower() for m in mail.outbox)
    with pytest.raises(CommandError):
        call_command("reset_staff_mfa", email="cli-one@example.test", reason="again")
    with pytest.raises(CommandError):
        call_command("reset_staff_mfa", email="nobody@example.test", reason="x")


@pytest.mark.django_db
def test_lost_device_reset_checks_rank_and_signs_the_target_out():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        desk = User.objects.create_user(email="rk-desk@example.test", password=None, role="jobseeker")
        role = CustomRole.objects.create(name="Reset desk", permissions=["roles.manage", "roles.view", "reports.view"])
        AdminRoleAssignment.objects.create(user=desk, role=f"custom:{role.pk}")
        s = _device(desk)
        c = _client(desk)
        c.post("/api/v1/auth/mfa/step-up/", {"code": _code(s)}, format="json")

        boss = User.objects.create_user(email="rk-boss@example.test", password=None, role="jobseeker")
        boss.is_superuser = True
        boss.save(update_fields=["is_superuser"])
        _device(boss)
        r = c.post(f"/api/v1/admin-api/users/{boss.pk}/mfa-reset/", {"reason": "x"}, format="json")
        assert r.status_code == 403 and r.json()["errors"]["code"] == "target_outranks_actor"
        assert StaffMFA.objects.filter(user=boss).exists()

        other = _staff("rk-other@example.test", role="jobseeker", is_staff=False)
        AdminRoleAssignment.objects.create(user=other, role="analyst")
        _device(other)
        get_tokens_for_user(other)
        r = c.post(f"/api/v1/admin-api/users/{other.pk}/mfa-reset/", {"reason": "lost phone"}, format="json")
        assert r.status_code == 200 and r.json()["data"]["sessions_revoked"] >= 1
        assert any(m.to == [other.email] for m in mail.outbox)


# ═══ pepper ═══════════════════════════════════════════════════════════════════

def test_recovery_hashes_use_the_pepper_when_it_is_set(settings):
    settings.MFA_PEPPER = ""
    plain = mfa._hash_backup("abcdef0123")
    settings.MFA_PEPPER = "x" * 40
    peppered = mfa._hash_backup("abcdef0123")
    assert plain != peppered and len(peppered) == 64
    settings.MFA_PEPPER = "y" * 40
    assert mfa._hash_backup("abcdef0123") != peppered
