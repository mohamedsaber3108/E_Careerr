"""Security keys (WebAuthn) as an optional second factor in the Django admin sign-in (ADR 0006).

The package itself is not called here: the four `lib_*` functions of apps.accounts.webauthn_admin are replaced by
fakes that behave like the package (they refuse a wrong origin, RP id or challenge). The server side that is under
test: settings, challenge store, sign counter rule, audit rows, session flag, pages, removal.
"""
import base64
import json

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts import mfa, webauthn_admin as wa
from apps.accounts.models_mfa import StaffMFA, StaffSecurityKey
from apps.core.models import AuditEvent

User = get_user_model()
BASE = "/admin/"
LOGIN = BASE + "login/"
KEYS = BASE + "security-keys/"
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
CRED_ID = b"cred-id-0123456789"
PUBLIC_KEY = b"public-key-bytes-never-logged"
CHALLENGE = b"server-challenge-32-bytes-000000"


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    cache.clear()
    mail.outbox.clear()
    state = {"count": 7, "challenges": []}

    def reg_options(*, rp, user, exclude_ids):
        state["challenges"].append(CHALLENGE)
        return {"challenge": b64u(CHALLENGE), "rp": {"id": rp}, "user": {"id": b64u(b"u")},
                "excludeCredentials": [{"id": b64u(i)} for i in exclude_ids]}, CHALLENGE

    def reg_verify(*, credential, challenge, rp, origin):
        if challenge != CHALLENGE or rp != "testserver" or origin != "http://testserver":
            raise ValueError("origin or rp id or challenge mismatch")
        return {"credential_id": CRED_ID, "public_key": PUBLIC_KEY, "sign_count": 0}

    def auth_options(*, rp, credential_ids):
        return {"challenge": b64u(CHALLENGE), "rpId": rp,
                "allowCredentials": [{"id": b64u(i)} for i in credential_ids]}, CHALLENGE

    def auth_verify(*, credential, challenge, rp, origin, public_key, sign_count):
        if challenge != CHALLENGE or rp != "testserver" or origin != "http://testserver":
            raise ValueError("origin or rp id or challenge mismatch")
        if public_key != PUBLIC_KEY:
            raise ValueError("bad signature")
        return state["count"]

    monkeypatch.setattr(wa, "lib_registration_options", reg_options)
    monkeypatch.setattr(wa, "lib_verify_registration", reg_verify)
    monkeypatch.setattr(wa, "lib_authentication_options", auth_options)
    monkeypatch.setattr(wa, "lib_verify_authentication", auth_verify)
    with override_settings(ADMIN_MFA_REQUIRED=True, STATICFILES_STORAGE=PLAIN_STATIC):
        yield state


def _staff(email="staff@example.test", *, superuser=False):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="admin")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    StaffMFA.objects.create(user=u, secret=mfa.new_secret(), confirmed_at=timezone.now())
    return u


def _key(user, name="Office key", count=5):
    return StaffSecurityKey.objects.create(user=user, credential_id=CRED_ID, public_key=PUBLIC_KEY,
                                           sign_count=count, name=name)


def _client(user):
    c = Client()
    c.force_login(user)
    return c


def _pass_totp(c, user):
    secret = StaffMFA.objects.get(user=user).secret
    assert c.post(LOGIN, {"code": mfa.totp_at(secret, mfa.current_step()), "next": BASE}).status_code == 302


def _post(c, url, data):
    return c.post(url, data=json.dumps(data), content_type="application/json")


def _assertion(raw=CRED_ID):
    return {"id": b64u(raw), "rawId": b64u(raw), "type": "public-key",
            "response": {"clientDataJSON": "x", "authenticatorData": "x", "signature": "x"}}


def _admin_open(c) -> bool:
    return c.get(BASE).status_code == 200


# ── enrolment ────────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_registration_happy_path_adds_key_audits_and_notifies():
    u = _staff()
    c = _client(u)
    _pass_totp(c, u)
    o = c.post(KEYS + "options/")
    assert o.status_code == 200 and "no-store" in o["Cache-Control"] and o.json()["rp"]["id"] == "testserver"
    r = _post(c, KEYS + "verify/", {"name": "  Office   YubiKey ", "credential": {"response": {"transports": ["usb"]}}})
    assert r.status_code == 200 and r.json()["ok"] is True
    key = StaffSecurityKey.objects.get(user=u)
    assert key.name == "Office YubiKey" and key.transports == ["usb"] and key.sign_count == 0
    assert bytes(key.credential_id) == CRED_ID
    row = AuditEvent.objects.get(action="mfa.webauthn_enrol", result="allowed")
    assert row.target == f"user:{u.pk}"
    # One notice about the new key (other staff alerts, such as the sign-in itself, may also be mailed).
    assert sum("key" in (m.subject + m.body).lower() for m in mail.outbox) == 1
    assert b"Office YubiKey" in c.get(KEYS).content


@pytest.mark.django_db
def test_registration_needs_the_authenticator_app_first_and_the_two_step_pass():
    u = _staff()
    StaffMFA.objects.filter(user=u).update(confirmed_at=None)
    c = _client(u)
    assert c.post(KEYS + "options/").status_code == 302  # not through two-step: sent to sign-in
    u2 = _staff("second@example.test")
    c2 = _client(u2)
    _pass_totp(c2, u2)
    assert c2.post(KEYS + "verify/", data="{}", content_type="application/json").status_code == 400  # no challenge


@pytest.mark.django_db
def test_registration_with_a_wrong_origin_is_refused_and_audited(settings):
    settings.ADMIN_WEBAUTHN_ORIGIN = "https://evil.example"
    u = _staff()
    c = _client(u)
    _pass_totp(c, u)
    assert c.post(KEYS + "options/").status_code == 200
    r = _post(c, KEYS + "verify/", {"name": "Key", "credential": {}})
    assert r.status_code == 400 and r.json()["error"] == "verify_failed"
    assert not StaffSecurityKey.objects.exists()
    assert AuditEvent.objects.filter(action="mfa.webauthn_enrol", result="denied").exists()


@pytest.mark.django_db
def test_registration_challenge_works_once_and_needs_a_name():
    u = _staff()
    c = _client(u)
    _pass_totp(c, u)
    c.post(KEYS + "options/")
    # A missing name is refused before the challenge is used, so the user can fix the name and retry once.
    assert _post(c, KEYS + "verify/", {"name": "", "credential": {}}).json()["error"] == "name_required"
    assert _post(c, KEYS + "verify/", {"name": "Key", "credential": {}}).json()["ok"] is True  # fake verifier accepts
    # The challenge is single use: a second verify without new options is refused.
    assert _post(c, KEYS + "verify/", {"name": "Key 2", "credential": {}}).json()["error"] == "no_challenge"


@pytest.mark.django_db
def test_rp_id_and_origin_settings_override_the_host(settings):
    settings.ADMIN_WEBAUTHN_RP_ID = "Example.COM"
    settings.ADMIN_WEBAUTHN_ORIGIN = "https://admin.example.com/"
    req = type("R", (), {"get_host": lambda s: "testserver", "is_secure": lambda s: False})()
    assert wa.rp_id(req) == "example.com" and wa.expected_origin(req) == "https://admin.example.com"


# ── sign-in ──────────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_sign_in_with_a_key_opens_the_admin_and_stores_the_new_counter():
    u = _staff()
    key = _key(u)
    c = _client(u)
    assert not _admin_open(c)
    page = c.get(LOGIN)
    assert b"Use security key" in page.content and b"admin_brand/webauthn.js" in page.content
    o = c.post(LOGIN + "?webauthn=options")
    assert o.status_code == 200 and o.json()["allowCredentials"][0]["id"] == b64u(CRED_ID)
    r = _post(c, LOGIN + "?webauthn=verify", _assertion())
    assert r.status_code == 200 and r.json()["ok"] is True
    key.refresh_from_db()
    assert key.sign_count == 7 and key.last_used_at is not None
    assert _admin_open(c)
    assert AuditEvent.objects.filter(action="mfa.webauthn_login", result="allowed").count() == 1


@pytest.mark.django_db
def test_counter_replay_is_refused(_setup):
    u = _staff()
    key = _key(u, count=7)
    c = _client(u)
    c.post(LOGIN + "?webauthn=options")
    r = _post(c, LOGIN + "?webauthn=verify", _assertion())  # the key answers 7 again: replay or cloned key
    assert r.status_code == 403 and r.json()["error"] == "verify_failed"
    key.refresh_from_db()
    assert key.sign_count == 7 and key.last_used_at is None
    assert not _admin_open(c)
    assert AuditEvent.objects.get(action="mfa.webauthn_login", result="denied").reason == "counter_not_increased"


@pytest.mark.django_db
def test_a_key_that_always_reports_zero_still_works(_setup):
    _setup["count"] = 0
    u = _staff()
    _key(u, count=0)
    c = _client(u)
    c.post(LOGIN + "?webauthn=options")
    assert _post(c, LOGIN + "?webauthn=verify", _assertion()).status_code == 200
    assert _admin_open(c)


@pytest.mark.django_db
def test_sign_in_with_a_wrong_origin_is_refused(settings):
    settings.ADMIN_WEBAUTHN_ORIGIN = "https://evil.example"
    u = _staff()
    _key(u)
    c = _client(u)
    c.post(LOGIN + "?webauthn=options")
    r = _post(c, LOGIN + "?webauthn=verify", _assertion())
    assert r.status_code == 403 and not _admin_open(c)
    row = AuditEvent.objects.get(action="mfa.webauthn_login", result="denied")
    assert row.reason == "verification failed (ValueError)"  # the type only, never the library text


@pytest.mark.django_db
def test_challenge_is_single_use_and_a_foreign_key_is_unknown():
    u, other = _staff(), _staff("other@example.test")
    _key(u)
    c = _client(u)
    c.post(LOGIN + "?webauthn=options")
    assert _post(c, LOGIN + "?webauthn=verify", _assertion()).status_code == 200
    c2 = _client(u)
    assert _post(c2, LOGIN + "?webauthn=verify", _assertion()).status_code == 403  # no challenge in this session
    c3 = _client(other)  # other person tries the first person's key id
    assert c3.post(LOGIN + "?webauthn=options").status_code == 403  # other has no key
    assert not _admin_open(c3)


@pytest.mark.django_db
def test_totp_still_works_next_to_a_key():
    u = _staff()
    _key(u)
    c = _client(u)
    _pass_totp(c, u)
    assert _admin_open(c)


@pytest.mark.django_db
def test_page_without_keys_has_no_key_button_and_non_staff_is_unaffected():
    u = _staff()
    c = _client(u)
    assert b"Use security key" not in c.get(LOGIN).content
    plain = User.objects.create_user(email="plain@example.test", password="Str0ng-pass-123!", role="candidate")
    pc = _client(plain)
    assert pc.get(KEYS).status_code == 302  # the admin is closed to them, as before
    assert pc.post(KEYS + "options/").status_code == 302
    assert not StaffSecurityKey.objects.exists()
    assert wa.has_keys(plain) is False and mfa.django_block_reason(pc.get("/").wsgi_request) is None


# ── no credential material in logs ───────────────────────────────────────────
@pytest.mark.django_db
def test_audit_rows_never_hold_credential_material():
    u = _staff()
    c = _client(u)
    _pass_totp(c, u)
    c.post(KEYS + "options/")
    _post(c, KEYS + "verify/", {"name": "Key", "credential": {}})
    c.post(LOGIN + "?webauthn=options")
    text = " ".join(f"{a.reason} {a.target} {a.before} {a.after}" for a in AuditEvent.objects.all())
    for secret in (CRED_ID.decode(), b64u(CRED_ID), PUBLIC_KEY.decode(), b64u(PUBLIC_KEY), b64u(CHALLENGE)):
        assert secret not in text


# ── list and remove ──────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_remove_own_key_only():
    u, other = _staff(), _staff("other@example.test")
    mine = _key(u)
    theirs = StaffSecurityKey.objects.create(user=other, credential_id=b"other-cred", public_key=b"k", name="Theirs")
    c = _client(u)
    _pass_totp(c, u)
    c.post(KEYS, {"action": "remove_own", "key_id": theirs.pk})
    assert StaffSecurityKey.objects.filter(pk=theirs.pk).exists()
    c.post(KEYS, {"action": "remove_own", "key_id": mine.pk})
    assert not StaffSecurityKey.objects.filter(pk=mine.pk).exists()
    assert AuditEvent.objects.filter(action="mfa.webauthn_remove", target=f"user:{u.pk}").count() == 1


@pytest.mark.django_db
def test_super_admin_removes_a_staff_key_with_a_reason_and_others_cannot():
    boss = _staff("boss@example.test", superuser=True)
    worker = _staff("worker@example.test")
    key = _key(worker)
    c = _client(boss)
    _pass_totp(c, boss)
    assert b"worker@example.test" in c.get(KEYS).content
    c.post(KEYS, {"action": "remove_staff", "key_id": key.pk, "reason": " "})
    assert StaffSecurityKey.objects.filter(pk=key.pk).exists()  # a reason is required
    c.post(KEYS, {"action": "remove_staff", "key_id": key.pk, "reason": "key lost on a trip"})
    assert not StaffSecurityKey.objects.filter(pk=key.pk).exists()
    row = AuditEvent.objects.get(action="mfa.webauthn_remove")
    assert "key lost on a trip" in row.reason and row.actor_id == boss.pk and row.target == f"user:{worker.pk}"
    assert any("worker@example.test" in m.to for m in mail.outbox)
    # a staff member without the Super Admin role cannot use the action
    k2 = _key(boss)
    wc = _client(worker)
    _pass_totp(wc, worker)
    assert b"Keys of other staff" not in wc.get(KEYS).content
    assert wc.post(KEYS, {"action": "remove_staff", "key_id": k2.pk, "reason": "x"}).status_code == 405
    assert StaffSecurityKey.objects.filter(pk=k2.pk).exists()


@pytest.mark.django_db
def test_security_keys_page_in_arabic_is_rtl_and_not_cached():
    u = _staff()
    c = _client(u)
    _pass_totp(c, u)
    assert reverse("admin:security_keys") == KEYS
    r = c.get(KEYS, HTTP_ACCEPT_LANGUAGE="ar")
    assert r.status_code == 200 and "no-store" in r["Cache-Control"]
    assert b'dir="rtl"' in r.content
