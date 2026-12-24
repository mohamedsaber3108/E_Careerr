"""
AUDIT.md section 12.1: identity and session behaviour.

Already covered elsewhere and not repeated here:
  - recovery code works once: apps/accounts/tests_mfa.py::test_recovery_code_works_once
  - MFA lockout and login ticket use-up: apps/accounts/tests_mfa_hardening_more.py
Not testable because the rule does not exist: "an unverified email cannot do privileged actions". The JWT login and
register flow never reads an email-verified flag (ACCOUNT_EMAIL_VERIFICATION is an allauth setting the API ignores).
"""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()
pytestmark = pytest.mark.django_db

RESET = "/api/v1/auth/password/reset/"
CONFIRM = "/api/v1/auth/password/reset/confirm/"
OLD_PW, NEW_PW = "OldPass123!x", "BrandNewPass456!y"


@pytest.fixture
def person():
    return User.objects.create_user(email="p11-person@example.test", password=OLD_PW, first_name="P", last_name="P")


def _link(user):
    return {"uid": urlsafe_base64_encode(force_bytes(user.pk)), "token": default_token_generator.make_token(user)}


def _confirm(link, pw=NEW_PW):
    return APIClient().post(CONFIRM, {**link, "new_password": pw, "new_password_confirm": pw}, format="json")


# ── password reset ────────────────────────────────────────────────────────────

def test_reset_gives_the_same_answer_for_known_and_unknown_emails(person):
    known = APIClient().post(RESET, {"email": person.email}, format="json")
    mail.outbox.clear()
    unknown = APIClient().post(RESET, {"email": "nobody-here@example.test"}, format="json")
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert mail.outbox == []  # nothing is sent to an unknown address


def test_reset_for_a_known_email_sends_one_mail(person):
    mail.outbox.clear()
    APIClient().post(RESET, {"email": person.email}, format="json")
    assert len(mail.outbox) == 1


def test_reset_token_works_once(person):
    link = _link(person)
    assert _confirm(link).status_code == 200
    person.refresh_from_db()
    assert person.check_password(NEW_PW)
    again = _confirm(link, "AnotherPass789!z")
    assert again.status_code == 400
    person.refresh_from_db()
    assert person.check_password(NEW_PW)


def test_reset_token_expires(person, settings):
    link = _link(person)
    settings.PASSWORD_RESET_TIMEOUT = 60 * 60
    later = timezone.now() + timedelta(hours=2)
    from unittest.mock import patch

    with patch.object(type(default_token_generator), "_now", lambda self: later.replace(tzinfo=None)):
        r = _confirm(link)
    assert r.status_code == 400
    person.refresh_from_db()
    assert person.check_password(OLD_PW)


def test_reset_token_is_dead_after_a_password_change(person):
    link = _link(person)
    person.set_password("ChangedElsewhere123!")
    person.save()
    assert _confirm(link).status_code == 400


def test_reset_with_a_forged_token_or_uid_is_refused(person):
    assert _confirm({"uid": _link(person)["uid"], "token": "forged-token"}).status_code == 400
    assert _confirm({"uid": "not-a-uid", "token": "x"}).status_code == 400


# ── sessions are revoked on password change and reset ────────────────────────

def _login(email, pw):
    r = APIClient().post("/api/v1/auth/login/", {"email": email, "password": pw}, format="json")
    assert r.status_code == 200, r.content
    data = r.json()["data"]
    return data["access"], data["refresh"]


def _refresh(refresh):
    return APIClient().post("/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json").status_code


def test_password_reset_signs_out_every_other_session(person):
    _a1, r1 = _login(person.email, OLD_PW)
    _a2, r2 = _login(person.email, OLD_PW)
    assert _refresh(r1) == 200 and _refresh(r2) == 200
    assert _confirm(_link(person)).status_code == 200
    assert _refresh(r1) == 401 and _refresh(r2) == 401
    _login(person.email, NEW_PW)  # the new password signs in and gets a working session


def test_password_change_signs_out_other_sessions_but_can_keep_the_current_one(person):
    a1, r1 = _login(person.email, OLD_PW)
    _a2, r2 = _login(person.email, OLD_PW)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {a1}")
    r = c.post("/api/v1/auth/change-password/", {
        "current_password": OLD_PW, "new_password": NEW_PW, "new_password_confirm": NEW_PW, "refresh": r1,
    }, format="json")
    assert r.status_code == 200, r.content
    assert _refresh(r2) == 401
    assert _refresh(r1) == 200


def test_password_change_without_a_refresh_token_signs_out_every_session(person):
    a1, r1 = _login(person.email, OLD_PW)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {a1}")
    c.post("/api/v1/auth/change-password/", {
        "current_password": OLD_PW, "new_password": NEW_PW, "new_password_confirm": NEW_PW}, format="json")
    assert _refresh(r1) == 401


def test_a_refresh_token_of_another_user_cannot_be_used_to_keep_a_session(person):
    other = User.objects.create_user(email="p11-other@example.test", password=OLD_PW, first_name="O", last_name="O")
    _oa, other_refresh = _login(other.email, OLD_PW)
    a1, r1 = _login(person.email, OLD_PW)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {a1}")
    c.post("/api/v1/auth/change-password/", {
        "current_password": OLD_PW, "new_password": NEW_PW, "new_password_confirm": NEW_PW,
        "refresh": other_refresh}, format="json")
    assert _refresh(r1) == 401
    assert _refresh(other_refresh) == 200  # the other user is untouched


# ── logout ────────────────────────────────────────────────────────────────────

def test_logout_blacklists_the_refresh_token_on_the_server(person):
    access, refresh = _login(person.email, OLD_PW)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    assert c.post("/api/v1/auth/logout/", {"refresh": refresh}, format="json").status_code == 200
    assert _refresh(refresh) == 401
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

    jti = RefreshToken(refresh, verify=False)["jti"]
    assert BlacklistedToken.objects.filter(token__jti=jti).exists()


# ── registration ──────────────────────────────────────────────────────────────

def _register(email):
    return APIClient().post("/api/v1/auth/register/", {
        "email": email, "password": "RegisterPass123!x", "password_confirm": "RegisterPass123!x",
        "first_name": "R", "last_name": "R"}, format="json")


def test_registering_an_existing_email_in_any_case_makes_no_duplicate(person, live_policies):
    for variant in (person.email.upper(), person.email.title(), f" {person.email}".strip()):
        assert _register(variant).status_code == 400
    assert User.objects.filter(email__iexact=person.email).count() == 1


def test_a_plus_alias_is_a_separate_address_and_gets_its_own_account(person, live_policies):
    r = _register("p11-person+alias@example.test")
    assert r.status_code == 201
    assert User.objects.filter(email="p11-person+alias@example.test").count() == 1
    assert User.objects.filter(email="p11-person@example.test").count() == 1


def test_registering_with_an_existing_email_does_not_change_the_account(person):
    before = person.password
    _register(person.email)
    person.refresh_from_db()
    assert person.password == before


# ── throttles on the confirm endpoints ───────────────────────────────────────

def test_reset_confirm_and_email_verify_use_the_fail_closed_throttle():
    from apps.accounts.views import AuthRateThrottle, EmailVerifyView, PasswordResetConfirmView
    from apps.core.throttles import FailClosedAnonRateThrottle

    for view in (PasswordResetConfirmView, EmailVerifyView):
        assert AuthRateThrottle in view.throttle_classes
    assert issubclass(AuthRateThrottle, FailClosedAnonRateThrottle)


def test_reset_confirm_and_email_verify_answer_429_with_retry_after_when_the_cache_is_down(monkeypatch):
    from rest_framework.throttling import SimpleRateThrottle

    class Down:
        def get(self, key, default=None, *a, **k):
            return default

        def set(self, *a, **k):
            return None

        delete = set

    monkeypatch.setattr(SimpleRateThrottle, "cache", Down())
    c = APIClient(raise_request_exception=False)
    r1 = c.post(CONFIRM, {"uid": "x", "token": "y", "new_password": "a", "new_password_confirm": "a"}, format="json")
    r2 = c.get("/api/v1/auth/verify-email/some-key/")
    for r in (r1, r2):
        assert r.status_code == 429 and r["Retry-After"] == "30"
