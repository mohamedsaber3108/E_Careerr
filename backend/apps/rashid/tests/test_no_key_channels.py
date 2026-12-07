"""Spec 05 task 5 on every channel: with no model key, REST and the chat WebSocket answer from the knowledge
base and rules with an EN/AR note that AI is off, and never answer with a 500."""
import json
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.rashid.admin_views import ensure_collections
from apps.rashid.brain import composer, knowledge
from apps.rashid.models import KnowledgeCollection, RashidConversation, RashidMessage
from apps.rashid.service import KB_LABEL_AR, KB_LABEL_EN, RashidService

User = get_user_model()


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()


def _on(*keys):
    for k in keys:
        FeatureFlag.objects.update_or_create(key=k, defaults={"label": k, "is_enabled": True})
    cache.clear()


def _kb():
    ensure_collections()
    knowledge.create_document(collection=KnowledgeCollection.objects.get(kind="cv_guides"), title="CV length",
                              content="Keep a CV to one page for under ten years of experience.",
                              source_label="CV Handbook", language="en")


def _user(email):
    u = User.objects.create_user(email=email, password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(u)
    return u, c


@pytest.mark.django_db
def test_rest_conversation_without_a_key_answers_from_the_knowledge_base():
    _on("rashid", "rashid_brain")
    _kb()
    user, c = _user("nokey-rest@example.test")
    conv = RashidConversation.objects.create(user=user, mode="general")
    with patch.object(composer, "model_configured", return_value=False):
        r = c.post(f"/api/v1/rashid/conversations/{conv.pk}/send_message/", {"message": "How long should my CV be?"},
                   format="json")
    assert r.status_code == 200, r.content
    text = r.json()["data"]["assistant_response"]
    assert text.startswith(KB_LABEL_EN) and "one page" in text and "Next steps:" in text


@pytest.mark.django_db
def test_rest_conversation_never_500s_when_the_reply_pipeline_breaks():
    _on("rashid", "rashid_brain")
    _kb()
    user, c = _user("nokey-break@example.test")
    conv = RashidConversation.objects.create(user=user, mode="general")
    with patch.object(RashidService, "get_system_prompt", side_effect=RuntimeError("db hiccup")):
        r = c.post(f"/api/v1/rashid/conversations/{conv.pk}/send_message/", {"message": "اكتب السيرة الذاتية"},
                   format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["assistant_response"].startswith(KB_LABEL_AR)
    assert RashidMessage.objects.filter(conversation=conv, role="assistant").exists()


@pytest.mark.django_db
def test_brain_off_and_no_key_keeps_the_labelled_fixed_reply_without_500():
    _on("rashid")
    FeatureFlag.objects.update_or_create(key="rashid_brain", defaults={"label": "b", "is_enabled": False})
    cache.clear()
    user, _ = _user("nokey-brainoff@example.test")
    conv = RashidConversation.objects.create(user=user, mode="general")
    with patch.object(RashidService, "generate_response", side_effect=RuntimeError("boom")):
        text = RashidService().reply_safely(conv, "hello")
    assert text.startswith("Automatic reply")


@pytest.mark.django_db
def test_intelligence_rest_chat_without_a_key_answers_from_the_knowledge_base():
    _on("rashid", "rashid_brain")
    _kb()
    _, c = _user("nokey-agent@example.test")
    with patch.object(composer, "model_configured", return_value=False), \
            patch("apps.intelligence.agent.get_rashid_agent", side_effect=AssertionError("no model must be called")):
        r = c.post("/api/v1/intelligence/rashid/chat/", {"message": "How long should my CV be?"}, format="json")
    assert r.status_code == 200, r.content
    body = r.json().get("data", r.json())
    assert body["response"].startswith(KB_LABEL_EN) and body["ai_status"] == "no_model" and "one page" in body["response"]


@pytest.mark.django_db
def test_intelligence_rest_chat_falls_back_to_the_knowledge_base_when_the_agent_fails():
    _on("rashid", "rashid_brain")
    _kb()
    _, c = _user("nokey-agentfail@example.test")
    with patch.object(composer, "model_configured", return_value=True), \
            patch("apps.intelligence.agent.get_rashid_agent", side_effect=RuntimeError("no credentials")):
        r = c.post("/api/v1/intelligence/rashid/chat/", {"message": "كم صفحة السيرة الذاتية"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json().get("data", r.json())["response"].startswith(KB_LABEL_AR)


class _FakeUser:
    is_authenticated = True
    pk = 1
    id = 1


@pytest.mark.anyio
async def test_websocket_sends_the_safe_reply(settings, monkeypatch):
    """The socket uses reply_safely, so a broken model path still sends an answer, not an error frame."""
    from channels.testing import WebsocketCommunicator

    from apps.rashid.consumers import RashidConsumer

    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    monkeypatch.setattr("apps.core.flags.is_enabled", lambda key, **kw: True)

    async def conv(self):
        return _FakeUser()  # any object with a pk: the socket labels its analytics event with conversation.pk

    async def one(self):
        return 1

    monkeypatch.setattr(RashidConsumer, "create_conversation", conv)
    monkeypatch.setattr(RashidConsumer, "get_message_count", one)
    monkeypatch.setattr("apps.rashid.consumers.consume_user", lambda *a, **k: None)

    async def active(self):
        return True

    monkeypatch.setattr(RashidConsumer, "user_still_active", active)  # the per-message account check reads the database
    monkeypatch.setattr("apps.analytics.product_events.rashid_message", lambda *a, **k: None)
    monkeypatch.setattr("apps.rashid.consumers.rashid_service.reply_safely",
                        lambda conv, msg, ui_language="": KB_LABEL_EN + "Here is what our guides say: one page.")
    monkeypatch.setattr("apps.rashid.consumers.rashid_service.generate_response",
                        lambda *a: (_ for _ in ()).throw(AssertionError("must not be called directly")))
    comm = WebsocketCommunicator(RashidConsumer.as_asgi(), "/ws/rashid/")
    comm.scope["user"] = _FakeUser()
    comm.scope["url_route"] = {"kwargs": {}}
    connected, _ = await comm.connect()
    assert connected
    await comm.send_to(text_data=json.dumps({"type": "message", "message": "How long should my CV be?"}))
    frames = [await comm.receive_json_from(timeout=5), await comm.receive_json_from(timeout=5)]
    reply = [f for f in frames if f.get("type") == "message"][0]
    assert reply["content"].startswith(KB_LABEL_EN)
    await comm.disconnect()
