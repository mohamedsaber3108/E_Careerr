"""One-click connect for the browser extension: code issue, exchange, expiry, reuse, user binding, revoke."""
import time
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.extension_tokens import ExtensionToken
from apps.core.models import AuditEvent

pytestmark = pytest.mark.django_db
User = get_user_model()
CODE = "/api/v1/auth/extension-connect/code/"
EXCHANGE = "/api/v1/auth/extension-connect/exchange/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _user(email):
    user = User.objects.create_user(email=email, password="pw-12345-Ok")
    c = APIClient()
    c.force_authenticate(user)
    return user, c


def _code(c):
    r = c.post(CODE)
    assert r.status_code == 200, r.content
    return r.json()["data"]["code"]


def test_code_then_exchange_gives_a_scoped_token_that_works_and_is_audited():
    user, c = _user("c1@example.com")
    data = c.post(CODE).json()["data"]
    assert data["expires_in"] == 60 and data["code"].startswith("ecc_")
    r = APIClient().post(EXCHANGE, {"code": data["code"]}, format="json")
    assert r.status_code == 200, r.content
    raw = r.json()["data"]["token"]
    assert raw.startswith("eck_") and r.json()["data"]["scopes"] == ["profile_read", "jobs_read", "autofill_log"]
    ext = APIClient()
    ext.credentials(HTTP_AUTHORIZATION=f"ExtToken {raw}")
    assert ext.get(reverse("accounts:extension-profile")).status_code == 200
    assert AuditEvent.objects.filter(action="accounts.extension_connect.code", actor=user).count() == 1
    assert AuditEvent.objects.filter(action="accounts.extension_connect.exchange", actor=user).count() == 1
    assert data["code"] not in str(AuditEvent.objects.values_list("target", "reason", "after"))


def test_code_is_single_use():
    _, c = _user("c2@example.com")
    code = _code(c)
    assert APIClient().post(EXCHANGE, {"code": code}, format="json").status_code == 200
    again = APIClient().post(EXCHANGE, {"code": code}, format="json")
    assert again.status_code == 400 and again.json()["errors"]["code"] == "invalid_code"
    assert ExtensionToken.objects.count() == 1


def test_code_expires_after_sixty_seconds():
    _, c = _user("c3@example.com")
    code = _code(c)
    with patch("time.time", return_value=time.time() + 61):
        assert APIClient().post(EXCHANGE, {"code": code}, format="json").status_code == 400
    assert not ExtensionToken.objects.exists()


@pytest.mark.parametrize("bad", ["", "ecc_nope", "eck_" + "x" * 20, None, 123, "ecc_" + "a" * 200])
def test_unknown_or_malformed_code_is_refused(bad):
    assert APIClient().post(EXCHANGE, {"code": bad}, format="json").status_code == 400
    assert not ExtensionToken.objects.exists()


def test_token_belongs_to_the_user_who_asked_for_the_code():
    alice, ca = _user("alice@example.com")
    bob, cb = _user("bob@example.com")
    code = _code(ca)
    raw = APIClient().post(EXCHANGE, {"code": code}, format="json").json()["data"]["token"]
    assert ExtensionToken.objects.get().user == alice
    assert not ExtensionToken.objects.filter(user=bob).exists()
    # Bob's own session cannot use Alice's code to get a token for himself either: the exchange takes no session.
    assert cb.post(EXCHANGE, {"code": code}, format="json").status_code == 400
    assert raw


def test_a_code_needs_a_signed_in_user():
    assert APIClient().post(CODE).status_code in (401, 403)
    ext_user, _ = _user("c5@example.com")
    _, raw = ExtensionToken.create_token(ext_user, "paste")
    ext = APIClient()
    ext.credentials(HTTP_AUTHORIZATION=f"ExtToken {raw}")
    assert ext.post(CODE).status_code in (401, 403)  # an extension token cannot mint more access


def test_connecting_again_replaces_the_earlier_one_click_token_and_keeps_paste_tokens():
    user, c = _user("c6@example.com")
    ExtensionToken.create_token(user, "My paste token")
    first = APIClient().post(EXCHANGE, {"code": _code(c)}, format="json").json()["data"]["id"]
    second = APIClient().post(EXCHANGE, {"code": _code(c)}, format="json").json()["data"]["id"]
    assert ExtensionToken.objects.get(pk=first).is_active is False
    assert ExtensionToken.objects.get(pk=second).is_active is True
    assert ExtensionToken.objects.filter(user=user, name="My paste token", is_active=True).count() == 1


def test_revoke_invalidates_the_token_server_side():
    user, c = _user("c7@example.com")
    data = APIClient().post(EXCHANGE, {"code": _code(c)}, format="json").json()["data"]
    ext = APIClient()
    ext.credentials(HTTP_AUTHORIZATION=f"ExtToken {data['token']}")
    assert ext.get(reverse("accounts:extension-profile")).status_code == 200
    assert c.delete(reverse("accounts:extension-token-revoke", kwargs={"token_id": data["id"]})).status_code == 200
    assert ext.get(reverse("accounts:extension-profile")).status_code in (401, 403)
    listing = c.get(reverse("accounts:extension-token-list")).json()["data"]
    assert [t["is_active"] for t in listing if t["id"] == data["id"]] == [False]


def test_another_user_cannot_revoke_the_token():
    _, c = _user("c8@example.com")
    data = APIClient().post(EXCHANGE, {"code": _code(c)}, format="json").json()["data"]
    _, other = _user("c9@example.com")
    assert other.delete(reverse("accounts:extension-token-revoke", kwargs={"token_id": data["id"]})).status_code == 404
    assert ExtensionToken.objects.get(pk=data["id"]).is_active is True


def test_code_issue_is_rate_limited():
    _, c = _user("c10@example.com")
    codes = [c.post(CODE).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


@pytest.mark.parametrize("failure", ["set_ignored", "set_raises"])
def test_no_code_is_handed_out_when_the_cache_cannot_keep_it(failure):
    from unittest.mock import MagicMock

    user, c = _user("c11@example.com")
    broken = MagicMock()
    broken.get.return_value = None  # a cache that ignores errors: nothing comes back
    if failure == "set_raises":
        broken.set.side_effect = ConnectionError("redis down")
    # Only the connect module sees the broken cache; the request throttle keeps the working one.
    with patch("apps.accounts.extension_connect.cache", broken):
        r = c.post(CODE)
    assert r.status_code == 503 and r.json()["errors"]["code"] == "temporarily_unavailable"
    assert not AuditEvent.objects.filter(action="accounts.extension_connect.code").exists()
    assert c.post(CODE).status_code == 200  # back to normal once the cache works
