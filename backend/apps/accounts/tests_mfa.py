"""Spec 01 tasks 2.1 and 2.2: staff TOTP, MFA gate, step-up, reset."""
import time

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA
from apps.core.models import AdminRoleAssignment, AuditEvent

User = get_user_model()
PW = "Str0ng-pass-123!"


def _staff(email="mfa-staff@example.test", role="admin", superuser=False):
    u = User.objects.create_user(email=email, password=PW, role=role)
    if superuser:
        u.is_superuser = True
        u.save(update_fields=["is_superuser"])
    return u


def _code(secret, offset=0):
    return mfa.totp_at(secret, mfa.current_step() + offset)


def test_totp_matches_rfc6238_vector():
    # RFC 6238 appendix B, SHA-1, secret "12345678901234567890", T=59 -> 94287082 (8 digits); last 6 digits.
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode().rstrip("=")
    assert mfa.totp_at(secret, 59 // 30) == "287082"


@pytest.mark.django_db
def test_enrol_confirm_login_flow():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        u = _staff()
        c = APIClient()
        # 1. login without a device: tokens, but admin API is refused until enrolment
        r = c.post("/api/v1/auth/login/", {"email": u.email, "password": PW}, format="json")
        assert r.status_code == 200, r.content
        access = r.json()["data"]["access"]
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        r = c.get("/api/v1/admin-api/feature-flags/")
        assert r.status_code == 403
        assert "mfa_enroll_required" in r.content.decode()

        # 2. enrol and confirm
        r = c.post("/api/v1/auth/mfa/enroll/")
        assert r.status_code == 201
        secret = r.json()["data"]["secret"]
        assert r.json()["data"]["otpauth_uri"].startswith("otpauth://totp/")
        assert c.post("/api/v1/auth/mfa/confirm/", {"code": "000000"}, format="json").status_code == 400
        r = c.post("/api/v1/auth/mfa/confirm/", {"code": _code(secret)}, format="json")
        assert r.status_code == 200
        data = r.json()["data"]
        assert len(data["recovery_codes"]) == mfa.BACKUP_COUNT
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
        assert c.get("/api/v1/admin-api/feature-flags/").status_code == 200

        # 3. the old token (no mfa claim) is now refused: a device exists
        c2 = APIClient()
        c2.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        r = c2.get("/api/v1/admin-api/feature-flags/")
        assert r.status_code == 403 and "mfa_required" in r.content.decode()

        # 4. next login needs the second step
        r = APIClient().post("/api/v1/auth/login/", {"email": u.email, "password": PW}, format="json")
        d = r.json()["data"]
        assert d["mfa_required"] is True and "access" not in d
        token = d["mfa_token"]
        # replay of the code used at confirmation is refused
        assert APIClient().post("/api/v1/auth/mfa/verify/", {"mfa_token": token, "code": _code(secret)},
                                format="json").status_code == 401
        # the next step works
        r = APIClient().post("/api/v1/auth/mfa/verify/", {"mfa_token": token, "code": _code(secret, 1)},
                             format="json")
        assert r.status_code == 200 and r.json()["data"]["access"]
        # a bad token is refused
        assert APIClient().post("/api/v1/auth/mfa/verify/", {"mfa_token": "bad", "code": "123456"},
                                format="json").status_code == 401


@pytest.mark.django_db
def test_recovery_code_works_once():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        u = _staff()
        codes, hashes = mfa.make_backup_codes()
        StaffMFA.objects.create(user=u, secret=mfa.new_secret(), confirmed_at=time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                backup_code_hashes=hashes)
        tok = mfa.make_login_token(u)
        r = APIClient().post("/api/v1/auth/mfa/verify/", {"mfa_token": tok, "code": codes[0]}, format="json")
        assert r.status_code == 200
        r = APIClient().post("/api/v1/auth/mfa/verify/", {"mfa_token": tok, "code": codes[0]}, format="json")
        assert r.status_code == 401


@pytest.mark.django_db
def test_non_staff_never_needs_mfa():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        u = User.objects.create_user(email="plain-mfa@example.test", password=PW, role="jobseeker")
        r = APIClient().post("/api/v1/auth/login/", {"email": u.email, "password": PW}, format="json")
        assert r.status_code == 200 and r.json()["data"]["access"]
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['data']['access']}")
        assert c.post("/api/v1/auth/mfa/enroll/").status_code == 403


@pytest.mark.django_db
def test_setting_off_changes_nothing():
    with override_settings(ADMIN_MFA_REQUIRED=False):
        u = _staff()
        c = APIClient()
        c.force_authenticate(u)
        assert c.get("/api/v1/admin-api/feature-flags/").status_code == 200


def _mfa_client(user):
    secret = mfa.new_secret()
    d = StaffMFA.objects.create(user=user, secret=secret, confirmed_at="2026-01-01T00:00:00Z")
    from apps.accounts.views import get_tokens_for_user

    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user, mfa=True)['access']}")
    return c, secret, d


@pytest.mark.django_db
def test_step_up_is_required_for_role_changes_and_expires():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        root = _staff("root-su@example.test", role="jobseeker", superuser=True)
        # a superuser is staff via super_admin role
        target = User.objects.create_user(email="target-su@example.test", password=PW, role="jobseeker")
        c, secret, d = _mfa_client(root)
        body = {"user_id": target.pk, "role": "analyst", "reason": "t"}
        r = c.post("/api/v1/admin-api/roles/assignments/", body, format="json")
        assert r.status_code == 403 and "step_up_required" in r.content.decode()

        r = c.post("/api/v1/auth/mfa/step-up/", {"code": "111111"}, format="json")
        assert r.status_code == 401
        r = c.post("/api/v1/auth/mfa/step-up/", {"code": _code(secret)}, format="json")
        assert r.status_code == 200
        r = c.post("/api/v1/admin-api/roles/assignments/", body, format="json")
        assert r.status_code == 201, r.content

        # the window closes
        StaffMFA.objects.filter(pk=d.pk).update(stepup_until="2020-01-01T00:00:00Z")
        body["role"] = "support_agent"
        r = c.post("/api/v1/admin-api/roles/assignments/", body, format="json")
        assert r.status_code == 403


@pytest.mark.django_db
def test_super_admin_resets_a_lost_device_with_audit():
    with override_settings(ADMIN_MFA_REQUIRED=True):
        root = _staff("root-rs@example.test", role="jobseeker", superuser=True)
        victim = _staff("victim-rs@example.test", role="jobseeker")
        AdminRoleAssignment.objects.create(user=victim, role="analyst")
        StaffMFA.objects.create(user=victim, secret=mfa.new_secret(), confirmed_at="2026-01-01T00:00:00Z")
        c, secret, d = _mfa_client(root)
        url = f"/api/v1/admin-api/users/{victim.pk}/mfa-reset/"
        assert c.post(url, {"reason": "lost phone"}, format="json").status_code == 403  # no step-up yet
        c.post("/api/v1/auth/mfa/step-up/", {"code": _code(secret)}, format="json")
        assert c.post(url, {}, format="json").status_code == 400  # reason required
        assert c.post(url, {"reason": "lost phone"}, format="json").status_code == 200
        assert not StaffMFA.objects.filter(user=victim).exists()
        assert AuditEvent.objects.filter(action="mfa.reset", result="allowed").exists()
        # no self reset
        own = f"/api/v1/admin-api/users/{root.pk}/mfa-reset/"
        assert c.post(own, {"reason": "x"}, format="json").status_code == 403


@pytest.mark.django_db
def test_cli_break_glass_removes_the_device_and_audits():
    from django.core.management import call_command
    from django.core.management.base import CommandError

    u = _staff("cli-staff@example.test")
    StaffMFA.objects.create(user=u, secret=mfa.new_secret(), confirmed_at="2026-01-01T00:00:00Z")
    call_command("reset_staff_mfa", email="CLI-staff@example.test", reason="lost phone")
    assert not StaffMFA.objects.filter(user=u).exists()
    ev = AuditEvent.objects.get(action="mfa.reset", actor_email="cli")
    assert ev.reason == "lost phone"
    with pytest.raises(CommandError):
        call_command("reset_staff_mfa", email="cli-staff@example.test", reason="again")
    with pytest.raises(CommandError):
        call_command("reset_staff_mfa", email="nobody@example.test", reason="x")
