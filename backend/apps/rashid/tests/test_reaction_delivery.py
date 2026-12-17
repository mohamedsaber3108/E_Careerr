"""Spec 11 task 5: a reaction reaches the browser in the event response (polling) and on the open socket (push).

Socket tests run their DB work through sync_to_async/async_to_sync on the main test thread, like
test_websocket_security.py."""
from unittest import mock

import pytest
from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.legal.consent_purposes import ANALYTICS, FUNCTIONAL
from apps.rashid import reactions
from apps.rashid.consumers import RashidConsumer
from apps.rashid.models import RashidReactionLog, RashidReactionRule

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/analytics/events/"


@pytest.fixture(autouse=True)
def _env(settings):
    cache.clear()
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    with mock.patch("apps.rashid.consumers.rashid_service") as svc:
        svc.get_greeting.return_value = "Hello"
        yield svc


def _user(email="deliver@example.test", consent=True):
    from apps.legal.models import CookieConsent

    u = User.objects.create_user(email=email, password=None, role="candidate")
    if consent:
        CookieConsent.objects.create(user=u, action="custom", categories={FUNCTIONAL: True, ANALYTICS: True})
    return u


def _on(on=True):
    FeatureFlag.objects.update_or_create(key=reactions.SWITCH, defaults={"label": "Rashid reactions", "is_enabled": on})
    RashidReactionRule.objects.filter(name="CV uploaded").update(is_active=True)


def _post(user, *events, **headers):
    client = APIClient()
    client.force_authenticate(user)
    body = {"events": [{"name": name, "properties": props} for name, props in events]}
    return client.post(URL, body, format="json", **headers)


def test_the_event_response_carries_the_reaction_and_one_log_row():
    u = _user()
    _on()
    resp = _post(u, ("cv_uploaded", {"file_type": "pdf"}))
    assert resp.status_code == 202
    got = resp.data["data"]["reaction"]
    assert got["state"] == "celebrating" and got["message"].startswith("Your CV is in")
    (row,) = RashidReactionLog.objects.all()
    assert got["id"] == row.pk and row.channel == "poll"


def test_arabic_browsers_get_the_arabic_text():
    u = _user()
    _on()
    got = _post(u, ("cv_uploaded", {"file_type": "pdf"}), HTTP_ACCEPT_LANGUAGE="ar-EG").data["data"]["reaction"]
    assert got["message"] and not got["message"].startswith("Your CV is in")


def test_no_reaction_while_the_switch_is_off_and_the_event_is_still_accepted():
    u = _user()
    _on(on=False)
    resp = _post(u, ("cv_uploaded", {"file_type": "pdf"}))
    assert resp.status_code == 202 and resp.data["data"]["accepted"] == 1
    assert "reaction" not in resp.data["data"]
    assert RashidReactionLog.objects.count() == 0


def test_an_event_without_consent_is_dropped_and_gets_no_reaction():
    u = _user("noconsent@example.test", consent=False)
    _on()
    resp = _post(u, ("cv_uploaded", {"file_type": "pdf"}))
    assert resp.status_code == 204
    assert RashidReactionLog.objects.count() == 0


def test_one_post_returns_one_reaction_even_with_several_matching_events():
    u = _user()
    _on()
    RashidReactionRule.objects.filter(name="Saved a job").update(is_active=True)
    resp = _post(u, ("cv_uploaded", {"file_type": "pdf"}), ("job_saved", {"job_id": "j1"}))
    assert resp.status_code == 202
    assert resp.data["data"]["reaction"]["message_key"] == "cv-uploaded"
    assert RashidReactionLog.objects.count() == 1  # the second event was never asked, so no cap was used up


def test_a_broken_reaction_service_never_fails_the_event_post():
    u = _user()
    _on()
    with mock.patch("apps.rashid.reactions.react", side_effect=RuntimeError("boom")):
        resp = _post(u, ("cv_uploaded", {"file_type": "pdf"}))
    assert resp.status_code == 202 and "reaction" not in resp.data["data"]


def test_deliver_is_best_effort():
    u = _user()
    assert reactions.deliver(u, None) is False
    with mock.patch("channels.layers.get_channel_layer", side_effect=RuntimeError("redis is down")):
        assert reactions.deliver(u, {"id": 1}) is False
    with mock.patch("channels.layers.get_channel_layer", return_value=None):
        assert reactions.deliver(u, {"id": 1}) is False


def _comm(user):
    comm = WebsocketCommunicator(RashidConsumer.as_asgi(), "/ws/rashid/")
    comm.scope["user"] = user
    comm.scope["url_route"] = {"kwargs": {}}
    return comm


def test_the_open_socket_gets_the_pushed_reaction_and_other_users_do_not():
    mine, other = _user("mine@example.test"), _user("other@example.test")
    payload = {"id": 7, "state": "celebrating", "message": "Hi", "ttl": 8}

    async def go():
        a, b = _comm(mine), _comm(other)
        assert (await a.connect())[0] and (await b.connect())[0]
        await a.receive_output()  # the greeting of the new conversation
        await b.receive_output()
        assert await sync_to_async(reactions.deliver)(mine, payload) is True
        got = await a.receive_json_from()
        quiet = await b.receive_nothing(timeout=0.2)
        await a.disconnect()
        await b.disconnect()
        return got, quiet

    got, quiet = async_to_sync(go)()
    assert got == {"type": "reaction", "reaction": payload}
    assert quiet is True


def test_a_closed_socket_leaves_its_group():
    u = _user()

    async def go():
        a = _comm(u)
        await a.connect()
        await a.receive_output()
        await a.disconnect()
        return await sync_to_async(reactions.deliver)(u, {"id": 1})

    # Sending to an empty group is fine; the point is that nothing raises after the socket is gone.
    assert async_to_sync(go)() is True
