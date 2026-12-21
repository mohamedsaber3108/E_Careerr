"""
Voice provider interface and Arabic evaluation (spec 09 task 6). No network: providers are mocks and the
AWS clients are MagicMocks.
"""
import json
from pathlib import Path
from unittest import mock

import pytest

from apps.intelligence.gateway import voice, voice_eval
from apps.intelligence.gateway.providers import ResolvedRoute
from apps.interviews.voice_service import VoiceInterviewService

FIXTURE = Path(__file__).parent / "fixtures" / "arabic_voice_eval.json"


def _service():
    svc = VoiceInterviewService.__new__(VoiceInterviewService)
    svc.s3_client, svc.transcribe_client, svc.polly_client = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()
    svc.aws_bucket, svc.aws_media_prefix = "b", "interviews"
    return svc


def _route(provider, task):
    return ResolvedRoute(provider=provider, model_id="m", source="db", task=task)


class _FakeStt:
    def transcribe(self, audio, language="en"):
        return f"heard:{language}"


class _FakeTts:
    def synthesize(self, text, language="en"):
        return b"audio:" + text.encode()


@pytest.fixture(autouse=True)
def _clean_registry():
    stt, tts = dict(voice._STT), dict(voice._TTS)
    yield
    voice._STT.clear(), voice._TTS.clear()
    voice._STT.update(stt), voice._TTS.update(tts)


def test_default_provider_is_aws_without_a_route():
    with mock.patch("apps.intelligence.gateway.resolve.resolve", return_value=None):
        assert voice.provider_name("voice_stt") == "aws"
        assert voice.get_registered("voice_stt") is None


def test_default_aws_tts_still_uses_polly():
    svc = _service()
    svc.polly_client.synthesize_speech.return_value = {"AudioStream": mock.MagicMock(read=lambda: b"mp3")}
    with mock.patch("apps.intelligence.gateway.resolve.resolve", return_value=None):
        assert svc.text_to_speech("مرحبا", "ar") == b"mp3"
    kw = svc.polly_client.synthesize_speech.call_args.kwargs
    assert kw["VoiceId"] == "Zeina" and kw["LanguageCode"] == "ar-SA"


def test_gateway_route_picks_registered_provider():
    voice.register_stt("acme", _FakeStt)
    voice.register_tts("acme", _FakeTts)
    svc = _service()
    with mock.patch("apps.intelligence.gateway.resolve.resolve", side_effect=lambda t: _route("acme", t)):
        assert svc.speech_to_text(b"x", "ar") == "heard:ar"
        assert svc.text_to_speech("hi") == b"audio:hi"
    svc.transcribe_client.start_transcription_job.assert_not_called()
    svc.polly_client.synthesize_speech.assert_not_called()


def test_unknown_provider_fails_closed_without_falling_back_to_aws():
    svc = _service()
    with mock.patch("apps.intelligence.gateway.resolve.resolve", side_effect=lambda t: _route("nope", t)):
        with pytest.raises(voice.VoiceProviderError):
            voice.get_registered("voice_stt")
        assert svc.speech_to_text(b"x") is None
        assert svc.text_to_speech("hi") is None
    svc.s3_client.upload_file.assert_not_called()
    svc.polly_client.synthesize_speech.assert_not_called()


def test_wer_ignores_diacritics_and_spelling_variants():
    assert voice_eval.wer("أنا مهندس", "انا مهندس") == 0
    assert voice_eval.wer("الْعَمَلُ مُهِمٌّ", "العمل مهم") == 0
    assert voice_eval.wer("a b c d", "a x c") == pytest.approx(0.5)
    assert voice_eval.wer("", "") == 0
    assert voice_eval.cer("كتاب", "كتب") == pytest.approx(0.25)


def test_arabic_eval_set_with_mock_provider():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    by_audio = {f"audio-{d['id']}".encode(): d["mock_hypothesis"] for d in data}

    class Mock:
        calls = 0

        def transcribe(self, audio, language="en"):
            Mock.calls += 1
            assert language == "ar"
            return by_audio[audio]

    cases = [{"id": d["id"], "audio": f"audio-{d['id']}".encode(), "reference": d["reference"]} for d in data]
    result = voice_eval.evaluate(Mock(), cases, max_wer=0.10)
    assert result["count"] == 5 and Mock.calls == 5
    assert result["wer"] == pytest.approx(2 / 36, abs=1e-4)
    assert result["passed"] is True
    rows = {r["id"]: r["wer"] for r in result["cases"]}
    assert rows["ar-intro"] == 0 and rows["ar-diacritics"] == 0 and rows["ar-strength"] > 0
    assert voice_eval.evaluate(Mock(), cases, max_wer=0.01)["passed"] is False


def test_eval_counts_missing_transcript_as_full_error():
    class Empty:
        def transcribe(self, audio, language="en"):
            return None

    r = voice_eval.evaluate(Empty(), [{"id": "x", "audio": b"", "reference": "واحد اثنان"}])
    assert r["wer"] == 1.0
