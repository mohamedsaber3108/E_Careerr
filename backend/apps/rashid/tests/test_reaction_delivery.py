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


def _post(user, *events, language=None, **headers):
    client = APIClient()
    client.force_authenticate(user)
    body = {"events": [{"name": name, "properties": props} for name, props in events]}
    if language:
        body["language"] = language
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
    RashidReactionRule.objects.filter(name="Saved a job").update(is_celebration=True)  # the gap cannot be the reason
    with mock.patch.object(reactions, "react", wraps=reactions.react) as spy:
        resp = _post(u, ("cv_uploaded", {"file_type": "pdf"}), ("job_saved", {"job_id": "j1"}))
    assert spy.call_count == 1  # the loop stopped at the first answer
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


WAIT = 15  # seconds


class _Comm(WebsocketCommunicator):
    """The stock communicator waits 1 second for a connect or a message. A busy CI worker (four test processes)
    needs more than that for the first connect, which failed test_a_closed_socket_leaves_its_group with a
    TimeoutError on the release PR. The assertions are unchanged; a socket that never answers still fails, after
    WAIT seconds. receive_nothing keeps its own short wait: it asserts that nothing arrives."""

    async def connect(self, timeout=WAIT):
        return await super().connect(timeout)

    async def receive_output(self, timeout=WAIT):
        return await super().receive_output(timeout)

    async def receive_from(self, timeout=WAIT):
        return await super().receive_from(timeout)

    async def receive_json_from(self, timeout=WAIT):
        return await super().receive_json_from(timeout)


def _comm(user):
    comm = _Comm(RashidConsumer.as_asgi(), "/ws/rashid/")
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
    from channels.layers import get_channel_layer

    u = _user()
    group = reactions.group_name(u)

    async def go():
        a = _comm(u)
        await a.connect()
        await a.receive_output()
        joined = len(get_channel_layer().groups.get(group, {}))
        await a.disconnect()
        return joined, len(get_channel_layer().groups.get(group, {}))

    assert async_to_sync(go)() == (1, 0)


def test_the_event_post_pushes_the_same_reaction_to_the_open_socket():
    """Deleting the deliver() call in the view must turn this test red."""
    u = _user()
    _on()

    async def go():
        a = _comm(u)
        assert (await a.connect())[0]
        await a.receive_output()  # the greeting
        resp = await sync_to_async(_post)(u, ("cv_uploaded", {"file_type": "pdf"}))
        pushed = await a.receive_json_from()
        await a.disconnect()
        return resp, pushed

    resp, pushed = async_to_sync(go)()
    assert pushed["type"] == "reaction"
    assert pushed["reaction"]["id"] == resp.data["data"]["reaction"]["id"]


def test_a_socket_whose_account_was_disabled_is_closed_instead_of_pushed_to():
    u = _user()

    async def go():
        a = _comm(u)
        await a.connect()
        await a.receive_output()
        try:
            with mock.patch.object(RashidConsumer, "user_still_active", mock.AsyncMock(return_value=False)):
                await sync_to_async(reactions.deliver)(u, {"id": 1, "state": "idle", "message": "Hi"})
                first = await a.receive_output()
        finally:
            await a.wait()  # the application has finished: no task is left pending
        return first

    closed = async_to_sync(go)()
    assert closed["type"] == "websocket.close" and closed["code"] == 4401


def test_anonymous_requests_never_ask_rashid():
    from django.contrib.auth.models import AnonymousUser
    from apps.analytics.views_events import EventIngestView

    request = mock.Mock(user=AnonymousUser())
    with mock.patch("apps.rashid.reactions.react") as react:
        assert EventIngestView._reaction(request, [("cv_uploaded", {})]) is None
    react.assert_not_called()


def test_with_the_switch_off_rashid_is_not_asked_at_all():
    u = _user()
    _on(on=False)
    with mock.patch("apps.rashid.reactions.react") as react:
        resp = _post(u, ("cv_uploaded", {"file_type": "pdf"}))
    assert resp.status_code == 202
    react.assert_not_called()  # one flag read, nothing more


def test_events_without_an_active_rule_never_push_out_a_celebration():
    u = _user()
    _on()  # only the "CV uploaded" rule is active
    events = [("job_viewed", {"job_id": f"j{i}"}) for i in range(5)] + [("cv_uploaded", {"file_type": "pdf"})]
    with mock.patch.object(reactions, "react", wraps=reactions.react) as spy:
        resp = _post(u, *events)
    assert resp.status_code == 202 and resp.data["data"]["accepted"] == 6
    assert resp.data["data"]["reaction"]["message_key"] == "cv-uploaded"
    assert spy.call_count == 1  # the five views have no rule, so Rashid was asked about one event


def test_at_most_three_events_with_rules_are_asked():
    u = _user()
    _on()
    names = sorted(set(RashidReactionRule.objects.values_list("event", flat=True)))[:5]
    assert len(names) >= 4
    RashidReactionRule.objects.filter(event__in=names).update(is_active=True)
    from apps.analytics.views_events import EventIngestView

    request = mock.Mock(user=u, data={}, headers={})
    with mock.patch.object(reactions, "react", return_value=None) as spy:  # react is mocked: names need no taxonomy
        assert EventIngestView._reaction(request, [(n, {}) for n in names]) is None
    assert spy.call_count == 3


def test_the_page_language_in_the_body_beats_the_browser_header():
    u = _user()
    _on()
    got = _post(u, ("cv_uploaded", {"file_type": "pdf"}), language="ar", HTTP_ACCEPT_LANGUAGE="en-US")
    assert not got.data["data"]["reaction"]["message"].startswith("Your CV is in")
    cache.clear()
    RashidReactionLog.objects.all().delete()
    got = _post(u, ("cv_uploaded", {"file_type": "pdf"}), language="fr", HTTP_ACCEPT_LANGUAGE="ar")
    assert not got.data["data"]["reaction"]["message"].startswith("Your CV is in")  # unknown value: header decides
    RashidReactionLog.objects.all().delete()
    got = _post(u, ("cv_uploaded", {"file_type": "pdf"}), language=["ar"])  # not a string: ignored, default English
    assert got.data["data"]["reaction"]["message"].startswith("Your CV is in")


def test_a_slow_channel_layer_cannot_hold_the_request():
    import asyncio

    u = _user()

    class Slow:
        async def group_send(self, group, message):
            await asyncio.sleep(5)

    with mock.patch("channels.layers.get_channel_layer", return_value=Slow()), \
            mock.patch.object(reactions, "DELIVER_TIMEOUT", 0.05):
        assert reactions.deliver(u, {"id": 1}) is False
