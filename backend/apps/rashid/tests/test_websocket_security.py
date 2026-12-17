"""AUDIT 12.7: WebSocket sign-in at connect, re-check on every message, and no events across users.

DB work runs through async_to_sync on the main test thread (a threaded or asyncio.run test would leave a
connection open and break later websocket tests)."""
import time
from unittest import mock

import pytest
from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.ws_auth import JWTCookieAuthMiddleware
from apps.rashid.consumers import RashidConsumer
from apps.rashid.models import RashidConversation

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _env(settings):
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    with mock.patch("apps.rashid.consumers.rashid_service") as svc:
        svc.get_greeting.return_value = "Hello"
        svc.reply_safely.side_effect = lambda conv, text, ui_language="": f"reply to: {text}"  # the socket answers through reply_safely (P08)
        yield svc


def _user(email):
    return User.objects.create_user(email=email, password=None)


def _comm(user, conversation_id=None, **scope_extra):
    path = f"/ws/rashid/{conversation_id}/" if conversation_id else "/ws/rashid/"
    comm = WebsocketCommunicator(RashidConsumer.as_asgi(), path)
    comm.scope["user"] = user
    comm.scope["url_route"] = {"kwargs": {"conversation_id": conversation_id} if conversation_id else {}}
    comm.scope.update(scope_extra)
    return comm


def _token(user, **claims):
    t = AccessToken.for_user(user)
    for k, v in claims.items():
        t[k] = v
    return str(t)


def test_anonymous_is_refused_at_connect():
    async def go():
        connected, _ = await _comm(AnonymousUser()).connect(timeout=10)
        return connected

    assert async_to_sync(go)() is False


def test_expired_token_never_signs_in_and_is_refused():
    user = _user("ws-exp@example.test")
    expired = _token(user, exp=int(time.time()) - 60)

    async def go():
        app = JWTCookieAuthMiddleware(RashidConsumer.as_asgi())
        comm = WebsocketCommunicator(app, "/ws/rashid/", headers=[(b"authorization", f"Bearer {expired}".encode())])
        comm.scope["user"] = AnonymousUser()
        comm.scope["url_route"] = {"kwargs": {}}
        connected, _ = await comm.connect(timeout=10)
        return connected

    assert async_to_sync(go)() is False


def test_valid_token_connects_and_exp_is_recorded():
    user = _user("ws-ok@example.test")
    ok = _token(user)

    async def go():
        seen = {}
        inner = RashidConsumer.as_asgi()

        async def spy(scope, receive, send):
            seen["exp"] = scope.get("token_exp")
            return await inner(scope, receive, send)

        app = JWTCookieAuthMiddleware(spy)
        comm = WebsocketCommunicator(app, "/ws/rashid/", headers=[(b"authorization", f"Bearer {ok}".encode())])
        comm.scope["user"] = AnonymousUser()
        comm.scope["url_route"] = {"kwargs": {}}
        connected, _ = await comm.connect(timeout=10)
        await comm.receive_json_from(timeout=10)  # greeting
        await comm.disconnect(timeout=10)
        return connected, seen.get("exp")

    connected, exp = async_to_sync(go)()
    assert connected is True and exp > time.time()


def test_socket_is_closed_when_the_token_runs_out_while_open():
    user = _user("ws-late@example.test")

    async def go():
        comm = _comm(user, token_exp=int(time.time()) + 3600)
        assert (await comm.connect(timeout=10))[0] is True
        await comm.receive_json_from(timeout=10)
        comm.scope["token_exp"] = int(time.time()) - 1  # time passes
        await comm.send_json_to({"type": "message", "message": "hi"})
        err = await comm.receive_json_from(timeout=10)
        close = await comm.receive_output(timeout=10)
        return err, close

    err, close = async_to_sync(go)()
    assert err["type"] == "error" and close["type"] == "websocket.close" and close["code"] == 4401


def test_suspended_account_loses_the_socket_on_the_next_message():
    user = _user("ws-susp@example.test")

    async def go():
        comm = _comm(user)
        assert (await comm.connect(timeout=10))[0] is True
        await comm.receive_json_from(timeout=10)
        await sync_to_async(User.objects.filter(pk=user.pk).update)(is_active=False)
        await comm.send_json_to({"type": "message", "message": "still here?"})
        await comm.receive_json_from(timeout=10)
        return await comm.receive_output(timeout=10)

    assert async_to_sync(go)()["code"] == 4401


def test_privileged_tool_message_cannot_choose_its_user():
    user = _user("ws-tool@example.test")
    seen = {}

    def fake_tool(name, context):
        seen.update(context)
        return "ok"

    async def go():
        comm = _comm(user)
        assert (await comm.connect(timeout=10))[0] is True
        await comm.receive_json_from(timeout=10)
        with mock.patch("apps.rashid.consumers.execute_tool", fake_tool):
            await comm.send_json_to({"type": "tool", "tool": "x", "context": {"user": "someone-else", "n": 1}})
            await comm.receive_json_from(timeout=10)  # tool_processing
            await comm.receive_json_from(timeout=10)  # tool_result
        await comm.send_json_to({"type": "tool", "tool": "x", "context": "not a dict"})
        await comm.receive_json_from(timeout=10)
        await comm.disconnect(timeout=10)

    async_to_sync(go)()
    assert seen["user"] == user and seen["n"] == 1


def test_tool_errors_do_not_leak_details():
    user = _user("ws-leak@example.test")

    def boom(name, context):
        raise RuntimeError("secret-internal-detail")

    async def go():
        comm = _comm(user)
        await comm.connect(timeout=10)
        await comm.receive_json_from(timeout=10)
        with mock.patch("apps.rashid.consumers.execute_tool", boom):
            await comm.send_json_to({"type": "tool", "tool": "x"})
            await comm.receive_json_from(timeout=10)
            return await comm.receive_json_from(timeout=10)

    out = async_to_sync(go)()
    assert out["type"] == "error" and "secret-internal-detail" not in out["message"]


def test_user_a_never_sees_user_b_events_and_cannot_open_b_conversation():
    a, b = _user("ws-a@example.test"), _user("ws-b@example.test")
    b_conv = RashidConversation.objects.create(user=b, mode="general")

    async def go():
        ca, cb = _comm(a), _comm(b)
        assert (await ca.connect(timeout=10))[0] is True and (await cb.connect(timeout=10))[0] is True
        await ca.receive_json_from(timeout=10)
        await cb.receive_json_from(timeout=10)
        await ca.send_json_to({"type": "message", "message": "A private question"})
        got = [await ca.receive_json_from(timeout=10), await ca.receive_json_from(timeout=10)]
        b_nothing = await cb.receive_nothing(timeout=0.3)
        steal = _comm(a, conversation_id=str(b_conv.id))
        stolen, code = await steal.connect(timeout=10)
        for c in (ca, cb):
            await c.disconnect(timeout=10)
        return got, b_nothing, stolen, code

    got, b_nothing, stolen, code = async_to_sync(go)()
    assert got[1]["content"] == "reply to: A private question"
    assert b_nothing is True
    assert stolen is False and code == 4403
    assert not RashidConversation.objects.filter(user=a, id=b_conv.id).exists()


def test_a_socket_message_emits_ai_message_sent_without_the_text():
    from apps.events.models import EventLog

    user = _user("ws-ev@example.test")

    async def go():
        comm = _comm(user)
        assert (await comm.connect(timeout=10))[0] is True
        await comm.receive_json_from(timeout=10)
        await comm.send_json_to({"type": "message", "message": "call me on 0100 555 1234"})
        await comm.receive_json_from(timeout=10)
        await comm.receive_json_from(timeout=10)
        await comm.disconnect(timeout=10)

    async_to_sync(go)()
    ev = EventLog.objects.get(event_type="ai_message_sent", user=user)
    assert ev.data == {"chars": 24, "channel": "ws"} and "0100" not in repr(ev.data)
