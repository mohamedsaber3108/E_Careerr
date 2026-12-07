"""
Real-time voice socket (spec 09 task 6). No network, no database: the gate, plan check, question lookup and
providers are stubbed, and the AWS streaming SDK is a fake.
"""
import asyncio
import base64
import json
from types import SimpleNamespace

import pytest
from channels.testing import WebsocketCommunicator

from apps.intelligence.gateway import voice
from apps.interviews import voice_stream


@pytest.fixture
def anyio_backend():
    return "asyncio"


class _User:
    pk = 1
    is_authenticated = True


class _FakeStream:
    """Echoes one partial per chunk and one final when the audio ends. Records the audio it was given."""

    def __init__(self):
        self.heard = []

    async def stream(self, chunks, language="en"):
        async for chunk in chunks:
            self.heard.append(chunk)
            yield f"p{len(self.heard)}", False
        yield f"final:{language}:{len(self.heard)}", True


@pytest.fixture
def fake(monkeypatch):
    stream = _FakeStream()
    monkeypatch.setattr(voice, "provider_name", lambda task: "fake")
    voice._STT_STREAM["fake"] = lambda: stream
    monkeypatch.setattr(voice_stream, "_gate", lambda user, sid: "ok")
    monkeypatch.setattr(voice_stream, "_consume", lambda user: None)
    monkeypatch.setattr(voice_stream, "_count", lambda task, ok, error="", user_id=None: None)
    monkeypatch.setattr(voice_stream, "_budget_reached", lambda: False)
    monkeypatch.setattr(voice_stream, "_charge", lambda user, seconds: None)
    monkeypatch.setattr(voice_stream, "_note", lambda: {"en": "text", "ar": "نص"})
    monkeypatch.setattr(voice_stream, "_caps", lambda: (100, 300))
    monkeypatch.setattr("channels.consumer.get_channel_layer", lambda alias=None: None)  # no Redis in tests
    yield stream
    voice._STT_STREAM.pop("fake", None)


async def _open(path="/ws/interviews/5/voice/"):
    comm = WebsocketCommunicator(voice_stream.InterviewVoiceConsumer.as_asgi(), path)
    comm.scope["user"] = _User()
    comm.scope["url_route"] = {"kwargs": {"session_id": "5"}}
    ok, code = await comm.connect()
    return comm, ok, code


async def _json(comm):
    return json.loads(await comm.receive_from(timeout=2))


@pytest.mark.anyio
async def test_streams_partials_and_returns_the_whole_answer(fake):
    comm, ok, _ = await _open()
    assert ok
    await comm.send_to(text_data=json.dumps({"type": "start", "language": "ar"}))
    await comm.send_to(bytes_data=b"\x00" * 10)
    assert await _json(comm) == {"type": "partial", "text": "p1"}
    await comm.send_to(text_data=json.dumps({"type": "end"}))
    assert await _json(comm) == {"type": "final", "text": "final:ar:1"}
    assert await _json(comm) == {"type": "transcript", "text": "final:ar:1"}
    assert fake.heard == [b"\x00" * 10]
    await comm.disconnect()


@pytest.mark.anyio
async def test_audio_over_the_cap_ends_the_answer_and_drops_the_rest(fake):
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))
    await comm.send_to(bytes_data=b"\x00" * 60)
    assert (await _json(comm))["type"] == "partial"
    await comm.send_to(bytes_data=b"\x00" * 60)  # 120 > 100
    assert (await _json(comm))["code"] == "audio_too_long"
    assert (await _json(comm))["type"] == "final"
    assert (await _json(comm))["type"] == "transcript"
    assert len(fake.heard) == 1
    await comm.disconnect()


@pytest.mark.anyio
async def test_switch_off_refuses_and_missing_session_is_404(fake, monkeypatch):
    monkeypatch.setattr(voice_stream, "_gate", lambda user, sid: "off")
    _, ok, code = await _open()
    assert not ok and code == 4403
    monkeypatch.setattr(voice_stream, "_gate", lambda user, sid: "missing")
    _, ok, code = await _open()
    assert not ok and code == 4404


@pytest.mark.anyio
async def test_no_streaming_provider_sends_the_text_mode_note_and_closes(fake, monkeypatch):
    monkeypatch.setattr(voice_stream, "_gate", lambda user, sid: "fallback")
    comm, ok, _ = await _open()
    assert ok
    frame = await _json(comm)
    assert frame["type"] == "fallback" and frame["text_mode"] is True and frame["note"]["ar"] == "نص"
    assert (await comm.receive_output(timeout=2))["type"] == "websocket.close"


@pytest.mark.anyio
async def test_provider_failure_falls_back_to_text_never_crashes(fake, monkeypatch):
    class Boom:
        async def stream(self, chunks, language="en"):
            raise RuntimeError("provider down")
            yield  # pragma: no cover

    voice._STT_STREAM["fake"] = Boom
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))
    assert (await _json(comm))["type"] == "fallback"
    await comm.disconnect()


@pytest.mark.anyio
async def test_plan_limit_blocks_a_new_answer(fake, monkeypatch):
    monkeypatch.setattr(voice_stream, "_consume", lambda user: {"code": "upgrade_required"})
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))
    assert (await _json(comm))["type"] == "upgrade_required"
    await comm.disconnect()


@pytest.mark.anyio
async def test_question_audio_uses_the_voice_provider_and_falls_back_to_text(fake, monkeypatch):
    monkeypatch.setattr(voice_stream, "_current_question", lambda user, sid: "Tell me about yourself")
    monkeypatch.setattr(voice_stream, "_text_to_speech", lambda text, lang, *a: b"mp3:" + text.encode())
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "question_audio"}))
    frame = await _json(comm)
    assert base64.b64decode(frame["data"]) == b"mp3:Tell me about yourself"
    monkeypatch.setattr(voice_stream, "_text_to_speech", lambda text, lang, *a: None)
    await comm.send_to(text_data=json.dumps({"type": "question_audio"}))
    assert await _json(comm) == {"type": "error", "code": "no_audio", "question": "Tell me about yourself"}
    await comm.disconnect()


def test_unavailable_when_the_optional_sdk_is_missing(monkeypatch):
    monkeypatch.setattr(voice, "provider_name", lambda task: "aws")
    monkeypatch.setattr(voice, "_aws_streaming_sdk", lambda: None)
    assert voice.stream_available() is False
    monkeypatch.setattr(voice, "_aws_streaming_sdk", lambda: object)
    assert voice.stream_available() is True


def test_route_naming_an_unregistered_provider_fails_closed(monkeypatch):
    monkeypatch.setattr(voice, "provider_name", lambda task: "nowhere")
    assert voice.stream_available() is False
    with pytest.raises(voice.VoiceProviderError):
        voice.get_stream_provider()


@pytest.mark.anyio
async def test_aws_provider_sends_pcm_and_maps_partial_and_final_results(monkeypatch):
    sent, ended = [], []

    class _Input:
        async def send_audio_event(self, audio_chunk):
            sent.append(audio_chunk)

        async def end_stream(self):
            ended.append(True)

    def _event(text, partial):
        return SimpleNamespace(transcript=SimpleNamespace(
            results=[SimpleNamespace(alternatives=[SimpleNamespace(transcript=text)], is_partial=partial)]))

    class _Output:
        def __init__(self, inp):
            self.inp = inp

        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            while not ended:
                await asyncio.sleep(0.01)
            yield _event("مرحبا", True)
            yield _event("مرحبا بك", False)

    class _Client:
        def __init__(self, region):
            self.region = region

        async def start_stream_transcription(self, **kwargs):
            _Client.kwargs = kwargs
            inp = _Input()
            return SimpleNamespace(input_stream=inp, output_stream=_Output(inp))

    monkeypatch.setattr(voice, "_aws_streaming_sdk", lambda: _Client)

    async def chunks():
        yield b"a"
        yield b"b"

    out = [item async for item in voice.AwsStreamingSpeechToText().stream(chunks(), "ar")]
    assert out == [("مرحبا", False), ("مرحبا بك", True)]
    assert sent == [b"a", b"b"] and ended == [True]
    assert _Client.kwargs == {"language_code": "ar-SA", "media_sample_rate_hz": 16000, "media_encoding": "pcm"}


@pytest.mark.django_db
def test_gate_is_off_without_the_voice_realtime_row_and_needs_an_open_voice_session(monkeypatch):
    from django.contrib.auth import get_user_model
    from django.core.cache import cache

    from apps.core.models import FeatureFlag
    from apps.interviews.models import InterviewSession

    user = get_user_model().objects.create_user(email="rt@example.test", password=None, role="jobseeker")
    FeatureFlag.objects.update_or_create(key="voice", defaults={"label": "v", "is_enabled": True})
    FeatureFlag.objects.filter(key="voice_realtime").delete()
    cache.clear()
    assert voice_stream._gate(user, 1) == "off"  # a missing row means OFF for this switch
    FeatureFlag.objects.create(key="voice_realtime", label="rt", is_enabled=True)
    cache.clear()
    assert voice_stream._gate(user, 1) == "missing"
    session = InterviewSession.objects.create(user=user, interview_type="behavioral", target_role="QA", mode="voice")
    monkeypatch.setattr(voice, "stream_available", lambda: True)
    assert voice_stream._gate(user, session.pk) == "ok"
    monkeypatch.setattr(voice, "stream_available", lambda: False)
    assert voice_stream._gate(user, session.pk) == "fallback"
