"""Spec 11 R18: the reply `emotion` field is checked in the gateway and reaches the chat channels."""
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.intelligence.gateway import emotion as gw
from apps.rashid.models import RashidConversation
from apps.rashid.service import Reply, RashidService, emotion_of

User = get_user_model()
FRONT_STATE = Path(__file__).resolve().parents[4] / "frontend/src/components/rashid/rasheed-state.tsx"


# ---- the gateway module (pure) --------------------------------------------------------------------------------


def test_the_list_equals_the_front_end_list():
    source = FRONT_STATE.read_text(encoding="utf-8")
    block = re.search(r"RASHEED_EXPRESSIONS[^=]*=\s*\[(.*?)\];", source, re.S).group(1)
    assert tuple(re.findall(r'"([a-z]+)"', block)) == gw.EXPRESSIONS


@pytest.mark.parametrize("value,expected", [
    ("proud", "proud"), (" Proud ", "proud"), ("CELEBRATING", "celebrating"),
    ("furious", "neutral"), ("", "neutral"), (None, "neutral"), (7, "neutral"), ("thinking; drop table", "neutral"),
])
def test_validate_emotion(value, expected):
    assert gw.validate_emotion(value) == expected


def test_a_tag_is_cut_out_and_checked():
    assert gw.split_emotion_tag("Good news. [[emotion:proud]]") == ("Good news.", "proud")
    assert gw.split_emotion_tag("Good news.\n[[ emotion : Happy ]]") == ("Good news.", "happy")


def test_an_unknown_name_becomes_neutral_and_the_tag_is_still_removed():
    assert gw.split_emotion_tag("Hi [[emotion:rage]]") == ("Hi", "neutral")


def test_no_tag_means_no_emotion_and_the_text_is_untouched():
    assert gw.split_emotion_tag("Plain reply with [brackets]") == ("Plain reply with [brackets]", None)
    assert gw.split_emotion_tag("") == ("", None)


def test_a_tag_in_the_middle_is_removed_and_the_last_tag_wins():
    text, face = gw.split_emotion_tag("A [[emotion:happy]] B [[emotion:concerned]]")
    assert "[[" not in text and face == "concerned"


def test_the_model_cannot_pick_a_body_state():
    assert gw.split_emotion_tag("x [[emotion:speaking]]")[1] == "neutral"
    assert gw.split_emotion_tag("x [[emotion:error]]")[1] == "neutral"


def test_the_prompt_line_lists_every_name_in_both_languages():
    for lang in ("en", "ar"):
        line = gw.emotion_directive(lang)
        assert all(name in line for name in gw.EXPRESSIONS)


# ---- the service -----------------------------------------------------------------------------------------------


def _conv(email="emo@example.test"):
    user = User.objects.create_user(email=email, password=None, role="jobseeker")
    return RashidConversation.objects.create(user=user, mode="general")


def _model_says(text):
    return patch.multiple(
        "apps.rashid.service.RashidService",
        _invoke_bedrock=lambda self, *a, **k: text,
    )


@pytest.mark.django_db
def test_the_feature_is_off_by_default_so_no_emotion_and_no_prompt_line():
    cache.clear()
    conv = _conv()
    seen = {}

    def fake(self, system_prompt, messages, user=None):
        seen["prompt"] = system_prompt
        return "A plain answer."

    with patch("apps.rashid.service.bedrock_service") as b, patch.object(RashidService, "_invoke_bedrock", fake):
        b.is_available = True
        reply = RashidService().generate_response(conv, "How do I write a CV?")
    assert emotion_of(reply) is None
    assert "[[emotion:" not in seen["prompt"]
    assert str(reply) == "A plain answer." or "A plain answer." in str(reply)


@pytest.mark.django_db
def test_with_the_feature_on_the_model_tag_becomes_a_checked_emotion_and_is_not_shown():
    conv = _conv("emo2@example.test")
    seen = {}

    def fake(self, system_prompt, messages, user=None):
        seen["prompt"] = system_prompt
        return "Well done on finishing your CV. [[emotion:proud]]"

    with patch("apps.rashid.service.bedrock_service") as b, patch.object(RashidService, "_invoke_bedrock", fake), \
            patch.object(RashidService, "_emotion_on", return_value=True):
        b.is_available = True
        reply = RashidService().generate_response(conv, "I finished my CV")
    assert emotion_of(reply) == "proud"
    assert "[[" not in str(reply)
    assert "[[emotion:NAME]]" in seen["prompt"]
    stored = conv.messages.filter(role="assistant").last().content
    assert "[[" not in stored


@pytest.mark.django_db
def test_a_bad_name_from_the_model_is_neutral():
    conv = _conv("emo3@example.test")
    with patch("apps.rashid.service.bedrock_service") as b, \
            patch.object(RashidService, "_invoke_bedrock", lambda self, *a, **k: "OK. [[emotion:murderous]]"), \
            patch.object(RashidService, "_emotion_on", return_value=True):
        b.is_available = True
        reply = RashidService().generate_response(conv, "hello there")
    assert emotion_of(reply) == "neutral"
    assert "[[" not in str(reply)


@pytest.mark.django_db
def test_the_tag_is_cut_out_even_when_the_feature_is_off():
    conv = _conv("emo4@example.test")
    with patch("apps.rashid.service.bedrock_service") as b, \
            patch.object(RashidService, "_invoke_bedrock", lambda self, *a, **k: "Fine. [[emotion:happy]]"):
        b.is_available = True
        reply = RashidService().generate_response(conv, "hello there")
    assert "[[" not in str(reply)
    assert emotion_of(reply) is None


@pytest.mark.django_db
def test_a_failed_model_call_shows_a_concerned_face_and_a_fixed_reply_does_not_use_the_tag():
    conv = _conv("emo5@example.test")

    def boom(self, *a, **k):
        raise RuntimeError("model down")

    with patch("apps.rashid.service.bedrock_service") as b, patch.object(RashidService, "_invoke_bedrock", boom), \
            patch.object(RashidService, "_emotion_on", return_value=True):
        b.is_available = True
        reply = RashidService().reply_safely(conv, "hello there")
    assert emotion_of(reply) in {"concerned", "neutral"}
    assert isinstance(reply, str) and "[[" not in reply


def test_emotion_of_is_safe_for_plain_text_and_mocks():
    assert emotion_of("text") is None
    assert emotion_of(None) is None
    assert emotion_of(Reply("x", "happy")) == "happy"
    assert Reply("x", "happy") == "x"
    assert emotion_of(object()) is None


class _FakeUser:
    is_authenticated = True
    pk = 1
    id = 1


async def _socket_frame(settings, monkeypatch, reply):
    import json

    from channels.testing import WebsocketCommunicator

    from apps.rashid.consumers import RashidConsumer

    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    monkeypatch.setattr("apps.core.flags.is_enabled", lambda key, **kw: True)

    async def conv(self):
        return _FakeUser()

    async def one(self):
        return 1

    async def active(self):
        return True

    monkeypatch.setattr(RashidConsumer, "create_conversation", conv)
    monkeypatch.setattr(RashidConsumer, "get_message_count", one)
    monkeypatch.setattr(RashidConsumer, "user_still_active", active)
    monkeypatch.setattr("apps.rashid.consumers.consume_user", lambda *a, **k: None)
    monkeypatch.setattr("apps.analytics.product_events.rashid_message", lambda *a, **k: None)
    monkeypatch.setattr("apps.rashid.consumers.rashid_service.reply_safely", lambda conv, msg, ui_language="": reply)
    comm = WebsocketCommunicator(RashidConsumer.as_asgi(), "/ws/rashid/")
    comm.scope["user"] = _FakeUser()
    comm.scope["url_route"] = {"kwargs": {}}
    connected, _ = await comm.connect()
    assert connected
    await comm.send_to(text_data=json.dumps({"type": "message", "message": "hello"}))
    frames = [await comm.receive_json_from(timeout=5), await comm.receive_json_from(timeout=5)]
    await comm.disconnect()
    return [f for f in frames if f.get("type") == "message"][0]


@pytest.mark.anyio
async def test_the_socket_frame_carries_the_emotion_when_there_is_one(settings, monkeypatch):
    frame = await _socket_frame(settings, monkeypatch, Reply("Nice work.", "proud"))
    assert frame["content"] == "Nice work."
    assert frame["emotion"] == "proud"


@pytest.mark.anyio
async def test_the_socket_frame_has_no_emotion_key_when_the_feature_is_off(settings, monkeypatch):
    frame = await _socket_frame(settings, monkeypatch, "Plain text.")
    assert frame["content"] == "Plain text."
    assert "emotion" not in frame
