"""Review P08 finding 2: real-time voice is charged once, after a non-empty transcript, by real seconds."""
import json
from unittest.mock import patch

import pytest

from apps.intelligence.gateway.voice import STREAM_BYTES_PER_SECOND
from apps.interviews import voice_stream
from apps.interviews.tests.test_voice_realtime import _json, _open, anyio_backend, fake  # noqa: F401


def test_every_started_minute_counts_and_at_least_one():
    assert [voice_stream.voice_minutes(s) for s in (0, 1, 60, 61, 125)] == [1, 1, 1, 2, 3]


@pytest.mark.anyio
async def test_a_transcript_is_charged_once_with_the_real_seconds(fake, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(voice_stream, "_charge", lambda user, seconds: calls.append(seconds))
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))
    await comm.send_to(bytes_data=b"\x00" * 64)
    await _json(comm)
    await comm.send_to(text_data=json.dumps({"type": "end"}))
    assert (await _json(comm))["type"] == "final"
    assert (await _json(comm))["type"] == "transcript"
    assert calls == [64 / STREAM_BYTES_PER_SECOND]
    await comm.disconnect()


@pytest.mark.anyio
async def test_an_empty_transcript_is_not_charged(fake, monkeypatch):  # noqa: F811
    class Silent:
        async def stream(self, chunks, language="en"):
            async for _ in chunks:
                pass
            return
            yield  # pragma: no cover

    from apps.intelligence.gateway import voice

    voice._STT_STREAM["fake"] = Silent
    calls = []
    monkeypatch.setattr(voice_stream, "_charge", lambda user, seconds: calls.append(seconds))
    comm, _, _ = await _open()
    await comm.send_to(text_data=json.dumps({"type": "start"}))
    await comm.send_to(text_data=json.dumps({"type": "end"}))
    assert (await _json(comm))["type"] == "fallback"
    assert calls == []
    await comm.disconnect()


def test_ai_credits_charge_multiplies_the_weight_by_units():
    with patch("apps.payments.ai_credits._active", return_value=True), \
            patch("apps.payments.ai_credits._user", return_value=object()), \
            patch("apps.payments.ai_credits.cost_of", return_value=2), \
            patch("apps.payments.ai_credits.ent.pick_subject", return_value="s"), \
            patch("apps.payments.ai_credits.ent.consume") as consume:
        from apps.payments import ai_credits

        ai_credits.charge(1, "voice_interview_minute", units=3)
    assert consume.call_args.args[2] == 6
