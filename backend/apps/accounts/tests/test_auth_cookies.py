"""Spec 09 task 3: JWT in httpOnly cookies behind AUTH_COOKIE_MODE, with header auth still accepted."""
import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA

User = get_user_model()
PW = "Str0ng-pass-123!"
LOGIN = "/api/v1/auth/login/"
REFRESH = "/api/v1/auth/token/refresh/"
LOGOUT = "/api/v1/auth/logout/"
ME = "/api/v1/auth/me/"
CHANGE_PW = "/api/v1/auth/change-password/"  # a plain POST; 400 on empty data means the CSRF check passed

cookie_on = override_settings(AUTH_COOKIE_MODE=True)


def _client():
    return APIClient(enforce_csrf_checks=True)


def _user(email="cookie-user@example.test", role="jobseeker"):
    return User.objects.create_user(email=email, password=PW, role=role)


def _login(client, email="cookie-user@example.test"):
    r = client.post(LOGIN, {"email": email, "password": PW}, format="json")
    assert r.status_code == 200, r.content
    return r


# ── flag off: nothing changes ────────────────────────────────────────────────

@pytest.mark.django_db
def test_flag_off_login_returns_tokens_and_sets_no_cookies():
    _user()
    r = _login(_client())
    data = r.json()["data"]
    assert data["access"] and data["refresh"] and "csrf" not in data
    assert "ecareer_access" not in r.cookies and "ecareer_refresh" not in r.cookies


@pytest.mark.django_db
def test_flag_off_ignores_auth_cookies():
    u = _user()
    c = _client()
    c.cookies["ecareer_access"] = str(RefreshToken.for_user(u).access_token)
    assert c.get(ME).status_code == 401


@pytest.mark.django_db
def test_flag_off_refresh_and_logout_need_the_body_token():
    u = _user()
    refresh = str(RefreshToken.for_user(u))
    c = _client()
    assert c.post(REFRESH, {}, format="json").status_code == 400
    r = c.post(REFRESH, {"refresh": refresh}, format="json")
    assert r.status_code == 200 and r.json()["data"]["access"]
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['data']['access']}")
    assert c.post(LOGOUT, {}, format="json").status_code == 400
    assert c.post(LOGOUT, {"refresh": refresh}, format="json").status_code == 200


# ── flag on ──────────────────────────────────────────────────────────────────

@pytest.mark.django_db
@cookie_on
def test_login_sets_httponly_secure_lax_cookies_and_keeps_tokens_out_of_the_body():
    _user()
    r = _login(_client())
    data = r.json()["data"]
    assert "access" not in data and "refresh" not in data and data["csrf"] and data["user"]["email"]
    for name in ("ecareer_access", "ecareer_refresh"):
        morsel = r.cookies[name]
        assert morsel["httponly"] and morsel["secure"] and morsel["samesite"] == "Lax"
    assert r.cookies["ecareer_refresh"]["path"] == "/api/v1/"
    assert "csrftoken" in r.cookies


@pytest.mark.django_db
@cookie_on
def test_cookie_authenticates_safe_requests_without_csrf():
    _user()
    c = _client()
    _login(c)
    r = c.get(ME)
    assert r.status_code == 200, r.content


@pytest.mark.django_db
@cookie_on
def test_cookie_post_without_csrf_header_is_rejected_and_with_it_passes():
    _user()
    c = _client()
    csrf = _login(c).json()["data"]["csrf"]
    r = c.post(CHANGE_PW, {}, format="json")
    assert r.status_code == 403
    r = c.post(CHANGE_PW, {}, format="json", HTTP_X_CSRFTOKEN="wrong")
    assert r.status_code == 403
    r = c.post(CHANGE_PW, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 400  # past the CSRF check, rejected for empty data


@pytest.mark.django_db
@cookie_on
def test_header_auth_still_works_without_csrf_in_cookie_mode():
    u = _user()
    c = _client()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(u).access_token}")
    assert c.get(ME).status_code == 200
    assert c.post(CHANGE_PW, {}, format="json").status_code == 400


@pytest.mark.django_db
@cookie_on
def test_header_wins_over_cookie():
    a, b = _user(), _user("cookie-b@example.test")
    c = _client()
    _login(c)  # cookie = user a
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(b).access_token}")
    assert c.get(ME).json()["data"]["email"] == b.email


@pytest.mark.django_db
@cookie_on
def test_expired_or_garbage_access_cookie_is_signed_out_not_an_error():
    _user()
    c = _client()
    c.cookies["ecareer_access"] = "not-a-jwt"
    assert c.get(ME).status_code == 401


@pytest.mark.django_db
@cookie_on
def test_refresh_rotates_cookies_and_blacklists_the_old_token():
    _user()
    c = _client()
    csrf = _login(c).json()["data"]["csrf"]
    old = c.cookies["ecareer_refresh"].value
    assert c.post(REFRESH, {}, format="json").status_code == 403  # no CSRF header
    r = c.post(REFRESH, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 200, r.content
    assert "access" not in r.json()["data"] and r.json()["data"]["csrf"]
    new = r.cookies["ecareer_refresh"].value
    assert new and new != old and r.cookies["ecareer_access"].value
    assert r.cookies["ecareer_refresh"]["httponly"]
    # the old refresh token is dead, even sent by an API client in the body
    r = APIClient().post(REFRESH, {"refresh": old}, format="json")
    assert r.status_code == 401
    # the cookie still holds the new token and keeps working
    r = c.post(REFRESH, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 200


@pytest.mark.django_db
@cookie_on
def test_refresh_with_bad_cookie_is_401_and_clears_cookies():
    c = _client()
    c.cookies["ecareer_refresh"] = "junk"
    r = c.post(REFRESH, {}, format="json", HTTP_X_CSRFTOKEN="x")
    # CSRF is checked first, so junk plus a bad token is a 403; with a real CSRF token it is a 401
    assert r.status_code in (401, 403)
    csrf = c.get("/api/v1/auth/csrf/").json()["data"]["csrf"]
    r = c.post(REFRESH, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 401
    assert r.cookies["ecareer_refresh"]["max-age"] == 0


@pytest.mark.django_db
@cookie_on
def test_logout_blacklists_refresh_and_clears_cookies():
    _user()
    c = _client()
    csrf = _login(c).json()["data"]["csrf"]
    refresh = c.cookies["ecareer_refresh"].value
    assert c.post(LOGOUT, {}, format="json").status_code == 403  # CSRF
    r = c.post(LOGOUT, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 200, r.content
    assert r.cookies["ecareer_access"]["max-age"] == 0 and r.cookies["ecareer_refresh"]["max-age"] == 0
    assert APIClient().post(REFRESH, {"refresh": refresh}, format="json").status_code == 401


@pytest.mark.django_db
@cookie_on
def test_register_sets_cookies(live_policies):
    r = _client().post("/api/v1/auth/register/", {
        "email": "cookie-new@example.test", "password": PW, "password_confirm": PW,
        "first_name": "A", "last_name": "B",
    }, format="json")
    assert r.status_code == 201, r.content
    assert "access" not in r.json()["data"] and r.cookies["ecareer_access"]["httponly"]


# ── MFA ──────────────────────────────────────────────────────────────────────

def _staff_with_device():
    u = _user("cookie-staff@example.test", role="admin")
    secret = mfa.new_secret()
    StaffMFA.objects.create(user=u, secret=secret, confirmed_at="2026-01-01T00:00:00Z")
    return u, secret


@pytest.mark.django_db
@cookie_on
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_mfa_second_step_sets_cookies_that_pass_the_staff_gate():
    u, secret = _staff_with_device()
    c = _client()
    r = c.post(LOGIN, {"email": u.email, "password": PW}, format="json")
    d = r.json()["data"]
    assert d["mfa_required"] is True and "ecareer_access" not in r.cookies
    r = c.post("/api/v1/auth/mfa/verify/", {"mfa_token": d["mfa_token"], "code": mfa.totp_at(secret, mfa.current_step())},
               format="json")
    assert r.status_code == 200, r.content
    assert "access" not in r.json()["data"] and r.cookies["ecareer_access"]["httponly"]
    csrf = r.json()["data"]["csrf"]
    assert c.get("/api/v1/admin-api/feature-flags/").status_code == 200  # the mfa claim rides in the cookie
    # refresh keeps the mfa claim
    assert c.post(REFRESH, {}, format="json", HTTP_X_CSRFTOKEN=csrf).status_code == 200
    assert c.get("/api/v1/admin-api/feature-flags/").status_code == 200
    # step-up works with the cookie and CSRF
    code = mfa.totp_at(secret, mfa.current_step() + 1)
    assert c.post("/api/v1/auth/mfa/step-up/", {"code": code}, format="json").status_code == 403
    assert c.post("/api/v1/auth/mfa/step-up/", {"code": code}, format="json", HTTP_X_CSRFTOKEN=csrf).status_code == 200


@pytest.mark.django_db
@cookie_on
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_a_cookie_without_the_mfa_claim_is_refused_by_the_staff_gate():
    u, _ = _staff_with_device()
    c = _client()
    c.cookies["ecareer_access"] = str(RefreshToken.for_user(u).access_token)
    r = c.get("/api/v1/admin-api/feature-flags/")
    assert r.status_code == 403 and "mfa_required" in r.content.decode()


@pytest.mark.django_db
@override_settings(ADMIN_MFA_REQUIRED=True)
def test_mfa_login_flag_off_still_returns_tokens():
    u, secret = _staff_with_device()
    c = _client()
    d = c.post(LOGIN, {"email": u.email, "password": PW}, format="json").json()["data"]
    r = c.post("/api/v1/auth/mfa/verify/", {"mfa_token": d["mfa_token"], "code": mfa.totp_at(secret, mfa.current_step())},
               format="json")
    assert r.status_code == 200 and r.json()["data"]["access"] and "ecareer_access" not in r.cookies


# ── WebSocket (Rashid) ───────────────────────────────────────────────────────

async def _ws_user(headers):
    from channels.testing import WebsocketCommunicator

    from apps.accounts.ws_auth import JWTCookieAuthMiddleware

    seen = {}

    async def app(scope, receive, send):
        seen["user"] = scope.get("user")
        await receive()
        await send({"type": "websocket.accept"})

    comm = WebsocketCommunicator(JWTCookieAuthMiddleware(app), "/ws/rashid/", headers=headers)
    comm.scope["user"] = type("Anon", (), {"is_authenticated": False})()
    await comm.connect()
    await comm.disconnect()
    return seen["user"]


class _StubUser:
    pk = 7
    is_authenticated = True


@pytest.mark.anyio
async def test_websocket_accepts_the_cookie_in_cookie_mode_and_the_header_always(monkeypatch):
    # The token is a real signed JWT; only the user lookup is stubbed (keeps the async test off the database).
    from rest_framework_simplejwt.authentication import JWTAuthentication
    from rest_framework_simplejwt.tokens import AccessToken

    monkeypatch.setattr(JWTAuthentication, "get_user", lambda self, validated: _StubUser())
    t = AccessToken()
    t["user_id"] = 7
    token = str(t)
    cookie = [(b"cookie", f"ecareer_access={token}".encode())]
    header = [(b"authorization", f"Bearer {token}".encode())]
    with override_settings(AUTH_COOKIE_MODE=True):
        assert (await _ws_user(cookie)).pk == 7
        assert (await _ws_user(header)).pk == 7
        assert not (await _ws_user([(b"cookie", b"ecareer_access=junk")])).is_authenticated
    with override_settings(AUTH_COOKIE_MODE=False):
        assert not (await _ws_user(cookie)).is_authenticated
        assert (await _ws_user(header)).pk == 7


# ── session revocation in cookie mode ────────────────────────────────────────

CHANGE_PW_ME = "/api/v1/users/me/change-password/"


def _rotate(client):
    csrf = client.get("/api/v1/auth/csrf/").json()["data"]["csrf"]
    r = client.post(REFRESH, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 200, r.content
    return csrf


def _refresh_status(client, csrf):
    return client.post(REFRESH, {}, format="json", HTTP_X_CSRFTOKEN=csrf).status_code


@pytest.mark.django_db
@cookie_on
def test_rotated_refresh_token_is_outstanding_and_revocable():
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    from apps.accounts.session_revocation import revoke_refresh_tokens

    u = _user()
    c = _client()
    _login(c)
    _rotate(c)
    jti = RefreshToken(c.cookies["ecareer_refresh"].value)["jti"]
    assert OutstandingToken.objects.filter(user=u, jti=jti).exists()
    assert revoke_refresh_tokens(u) >= 1
    csrf = c.get("/api/v1/auth/csrf/").json()["data"]["csrf"]
    assert _refresh_status(c, csrf) == 401


@pytest.mark.django_db
@cookie_on
def test_password_reset_after_rotation_revokes_the_session():
    from django.contrib.auth.tokens import default_token_generator
    from django.urls import reverse
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    u = _user()
    c = _client()
    _login(c)
    csrf = _rotate(c)
    r = _client().post(reverse("accounts:password-reset-confirm"), {
        "uid": urlsafe_base64_encode(force_bytes(u.pk)), "token": default_token_generator.make_token(u),
        "new_password": "Another-Str0ng-9!", "new_password_confirm": "Another-Str0ng-9!",
    }, format="json")
    assert r.status_code == 200, r.content
    assert _refresh_status(c, csrf) == 401


@pytest.mark.django_db
@cookie_on
@pytest.mark.parametrize("url", [CHANGE_PW, CHANGE_PW_ME])
def test_password_change_keeps_the_callers_cookie_session_and_revokes_others(url):
    _user()
    mine, other = _client(), _client()
    csrf = _login(mine).json()["data"]["csrf"]
    other_csrf = _login(other).json()["data"]["csrf"]
    csrf = _rotate(mine)  # the caller's current refresh token is a rotated one
    r = mine.post(url, {
        "current_password": PW, "new_password": "Another-Str0ng-9!", "new_password_confirm": "Another-Str0ng-9!",
    }, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert r.status_code == 200, r.content
    assert _refresh_status(mine, csrf) == 200
    assert _refresh_status(other, other_csrf) == 401
