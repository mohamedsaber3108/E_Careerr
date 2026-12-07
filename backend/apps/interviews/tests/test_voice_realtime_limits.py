"""Review P08 findings 2 to 5 for the real-time voice socket: usage rows and budget, charge, timeouts, question_audio."""
import json

import pytest

from apps.interviews import voice_stream
from apps.interviews.tests.test_voice_realtime import _json, _open, anyio_backend, fake  # noqa: F401


@pytest.mark.anyio
async def test_a_used_up_ai_budget_stops_a_voice_turn_before_the_provider(fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(voice_stream, "_budget_reached", lambda: True)
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))
    assert (await _json(comm))["type"] == "fallback"
    await comm.send_to(bytes_data=b"\x00" * 10)
    assert fake.heard == []
    await comm.disconnect()


@pytest.mark.django_db
def test_voice_usage_rows_carry_the_user():
    from django.contrib.auth import get_user_model

    from apps.intelligence.models import AIUsage

    user = get_user_model().objects.create_user(email="voice-row@example.test", password=None, role="jobseeker")
    voice_stream._count("voice_stt", True, "", user.pk)
    assert AIUsage.objects.filter(task="voice_stt", user_id=user.pk, ok=True).count() == 1


@pytest.mark.anyio
async def test_a_silent_client_ends_the_turn_after_the_idle_timeout(fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(voice_stream, "IDLE_SECONDS", 0.05)
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))  # then nothing: no audio, no "end"
    assert (await _json(comm))["type"] == "final"
    assert (await _json(comm))["type"] == "transcript"
    await comm.disconnect()


@pytest.mark.anyio
async def test_a_stuck_provider_is_cut_by_the_wall_clock_cap(fake, monkeypatch):  # noqa: F811
    import asyncio

    from apps.intelligence.gateway import voice

    class Stuck:
        async def stream(self, chunks, language="en"):
            await asyncio.sleep(30)
            yield "x", True

    voice._STT_STREAM["fake"] = Stuck
    monkeypatch.setattr(voice_stream, "_caps", lambda: (100, 0.05))
    monkeypatch.setattr(voice_stream, "WALL_MARGIN_SECONDS", 0.05)
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))
    assert (await _json(comm))["type"] == "fallback"
    await comm.disconnect()


@pytest.mark.anyio
async def test_question_audio_is_capped_per_session(fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(voice_stream, "MAX_QUESTION_AUDIO", 2)
    monkeypatch.setattr(voice_stream, "_current_question", lambda user, sid: "Q")
    calls = []
    monkeypatch.setattr(voice_stream, "_text_to_speech", lambda text, lang, *a: calls.append(1) or b"mp3")
    comm, _, _ = await _open()
    for _ in range(2):
        await comm.send_to(text_data=json.dumps({"type": "question_audio"}))
        assert (await _json(comm))["type"] == "audio"
    await comm.send_to(text_data=json.dumps({"type": "question_audio"}))
    assert await _json(comm) == {"type": "error", "code": "question_audio_limit"}
    assert len(calls) == 2
    await comm.disconnect()


@pytest.mark.anyio
async def test_question_audio_checks_credits_and_budget_before_the_provider(fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(voice_stream, "_current_question", lambda user, sid: "Q")
    calls = []
    monkeypatch.setattr(voice_stream, "_text_to_speech", lambda text, lang, *a: calls.append(1) or b"mp3")
    monkeypatch.setattr(voice_stream, "_consume", lambda user: {"code": "upgrade_required"})
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "question_audio"}))
    assert (await _json(comm))["type"] == "upgrade_required"
    monkeypatch.setattr(voice_stream, "_consume", lambda user: None)
    monkeypatch.setattr(voice_stream, "_budget_reached", lambda: True)
    await comm.send_to(text_data=json.dumps({"type": "question_audio"}))
    assert (await _json(comm))["type"] == "fallback"
    assert calls == []
    await comm.disconnect()
