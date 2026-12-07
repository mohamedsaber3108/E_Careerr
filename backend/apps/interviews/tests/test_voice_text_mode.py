"""Voice interviews: provider interface, text mode when voice is off or unconfigured (EN/AR note, never a 500),
upload size and duration caps, and audio deleted after transcription per INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION.
Every provider is a mock; no network."""
import importlib
import json
import struct
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.intelligence.gateway import voice
from apps.intelligence.gateway.providers import ResolvedRoute
from apps.interviews import views as iv
from apps.interviews.models import InterviewQuestion, InterviewSession

User = get_user_model()
RESOLVE_MODULE = importlib.import_module("apps.intelligence.gateway.resolve")  # the package re-exports the function
MP3 = b"ID3" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _fresh(settings, monkeypatch):
    import types

    from apps.interviews.voice_service import VoiceInterviewService, voice_interview_service

    # conftest replaces the voice service with stubs; these tests drive the real one with mock providers
    for name in ("speech_to_text", "text_to_speech"):
        monkeypatch.setattr(voice_interview_service, name,
                            types.MethodType(getattr(VoiceInterviewService, name), voice_interview_service))
    cache.clear()
    stt, tts = dict(voice._STT), dict(voice._TTS)
    settings.AWS_STORAGE_BUCKET_NAME = "media-bucket"
    yield
    voice._STT.clear(), voice._TTS.clear()
    voice._STT.update(stt), voice._TTS.update(tts)


def _voice(on: bool):
    FeatureFlag.objects.update_or_create(key="voice", defaults={"label": "voice", "is_enabled": on})
    cache.clear()


def _client():
    u = User.objects.create_user(email="voice-user@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _session(user):
    s = InterviewSession.objects.create(user=user, interview_type="technical", target_role="Dev", mode="voice",
                                        status="in_progress")
    InterviewQuestion.objects.create(session=s, question_index=1, question_text="Tell me about Python")
    InterviewQuestion.objects.create(session=s, question_index=2, question_text="Second question")
    return s


def _wav(seconds: float, rate: int = 8000) -> bytes:
    data = b"\x00" * int(seconds * rate)  # 8-bit mono
    header = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate, 1, 8)
    return header + b"data" + struct.pack("<I", len(data)) + data


class _FakeStt:
    def __init__(self, text="I use Python daily"):
        self.text, self.calls = text, 0

    def transcribe(self, audio, language="en"):
        self.calls += 1
        return self.text


def _use_provider(monkeypatch, stt=None, tts=None):
    """A mock provider picked by the gateway's voice routes."""
    if stt is not None:
        voice.register_stt("mockvoice", lambda: stt)
    if tts is not None:
        voice.register_tts("mockvoice", lambda: tts)
    monkeypatch.setattr(RESOLVE_MODULE, "resolve",
                        lambda task: ResolvedRoute(provider="mockvoice", model_id="m", source="db", task=task)
                        if task in ("voice_stt", "voice_tts") else None)


@pytest.mark.django_db
def test_voice_off_or_no_provider_starts_in_text_mode_with_an_en_ar_note(settings):
    c, _ = _client()
    body = {"interview_type": "technical", "target_role": "Dev", "difficulty": "medium", "mode": "voice"}
    _voice(False)
    r = c.post("/api/v1/interviews/start/", body, format="json")
    assert r.status_code == 201, r.content
    data = r.json()["data"]
    assert data["mode"] == "text" and data["voice_note"] == iv.VOICE_NOTE
    assert data["voice_note"]["ar"] and data["voice_note"]["en"] and data["current_question"]["question"]
    _voice(True)
    settings.AWS_STORAGE_BUCKET_NAME = None  # AWS is the provider but has no media bucket: no transcription
    r = c.post("/api/v1/interviews/start/", body, format="json")
    assert r.json()["data"]["mode"] == "text" and r.json()["data"]["voice_note"]
    settings.AWS_STORAGE_BUCKET_NAME = "media-bucket"
    r = c.post("/api/v1/interviews/start/", body, format="json")
    assert r.json()["data"]["mode"] == "voice" and r.json()["data"]["voice_note"] is None


@pytest.mark.django_db
def test_voice_answer_through_the_routed_provider(monkeypatch):
    _voice(True)
    stt = _FakeStt()
    _use_provider(monkeypatch, stt=stt, tts=mock.Mock(synthesize=lambda text, language="en": b"mp3"))
    c, u = _client()
    s = _session(u)
    r = c.post(f"/api/v1/interviews/{s.pk}/voice-answer/",
               {"audio": SimpleUploadedFile("a.mp3", MP3, content_type="audio/mpeg")}, format="multipart")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["transcript"] == "I use Python daily" and stt.calls == 1
    assert r.json()["data"]["next_question_audio"]  # TTS from the same routed provider


@pytest.mark.django_db
def test_failed_or_unavailable_transcription_is_text_mode_not_a_500(monkeypatch, settings):
    _voice(True)
    _use_provider(monkeypatch, stt=_FakeStt(text=None))
    c, u = _client()
    s = _session(u)
    r = c.post(f"/api/v1/interviews/{s.pk}/voice-answer/",
               {"audio": SimpleUploadedFile("a.mp3", MP3, content_type="audio/mpeg")}, format="multipart")
    assert r.status_code == 422
    err = r.json()["errors"]
    assert err["code"] == "voice_unavailable" and err["text_mode"] is True and err["note"] == iv.VOICE_NOTE
    # the text answer still works for the same question
    ok = c.post(f"/api/v1/interviews/{s.pk}/answer/", {"question_index": 1, "answer": "Typed instead"}, format="json")
    assert ok.status_code == 200, ok.content
    # no provider at all (AWS without a bucket, no route)
    monkeypatch.setattr(RESOLVE_MODULE, "resolve", lambda task: None)
    settings.AWS_STORAGE_BUCKET_NAME = None
    r = c.post(f"/api/v1/interviews/{s.pk}/voice-answer/",
               {"audio": SimpleUploadedFile("a.mp3", MP3, content_type="audio/mpeg")}, format="multipart")
    assert r.status_code == 422 and r.json()["errors"]["text_mode"] is True


@pytest.mark.django_db
def test_voice_switched_off_refuses_voice_actions_with_the_kill_switch_code():
    _voice(False)
    c, u = _client()
    s = _session(u)
    r = c.post(f"/api/v1/interviews/{s.pk}/voice-answer/",
               {"audio": SimpleUploadedFile("a.mp3", MP3, content_type="audio/mpeg")}, format="multipart")
    assert r.status_code == 403 and r.json()["errors"]["code"] == "feature_disabled"


@pytest.mark.django_db
def test_question_audio_failure_returns_the_text_not_a_500(monkeypatch):
    _voice(True)
    _use_provider(monkeypatch, tts=mock.Mock(synthesize=lambda text, language="en": None))
    c, u = _client()
    s = _session(u)
    r = c.get(f"/api/v1/interviews/{s.pk}/question-audio/1/")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["text_mode"] is True and data["question"] == "Tell me about Python" and data["note"]["ar"]


@pytest.mark.django_db
def test_upload_size_and_duration_caps(monkeypatch, settings):
    _voice(True)
    stt = _FakeStt()
    _use_provider(monkeypatch, stt=stt)
    c, u = _client()
    s = _session(u)
    url = f"/api/v1/interviews/{s.pk}/voice-answer/"
    settings.INTERVIEW_AUDIO_MAX_BYTES = 1024
    big = SimpleUploadedFile("a.mp3", MP3 + b"\x00" * 2048, content_type="audio/mpeg")
    assert c.post(url, {"audio": big}, format="multipart").status_code == 400
    settings.INTERVIEW_AUDIO_MAX_BYTES = 10 * 1024 * 1024
    settings.INTERVIEW_AUDIO_MAX_SECONDS = 60
    long_wav = SimpleUploadedFile("a.wav", _wav(61), content_type="audio/wav")
    r = c.post(url, {"audio": long_wav}, format="multipart")
    assert r.status_code == 400 and "too long" in r.content.decode(), r.content
    claimed = SimpleUploadedFile("a.mp3", MP3, content_type="audio/mpeg")
    assert c.post(url, {"audio": claimed, "duration_seconds": "75"}, format="multipart").status_code == 400
    assert stt.calls == 0  # nothing over a cap reached the provider
    ok = SimpleUploadedFile("a.wav", _wav(5), content_type="audio/wav")
    assert c.post(url, {"audio": ok}, format="multipart").status_code == 200 and stt.calls == 1


def test_wav_duration_is_read_from_the_header():
    assert abs(iv.audio_duration_seconds(_wav(3)) - 3) < 0.01
    assert iv.audio_duration_seconds(MP3) is None
    assert iv.audio_duration_seconds(MP3, "12.5") == 12.5


def _aws(settings, delete: bool):
    settings.INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION = delete
    s3, tr = mock.MagicMock(), mock.MagicMock()
    tr.get_transcription_job.return_value = {"TranscriptionJob": {"TranscriptionJobStatus": "COMPLETED"}}
    body = mock.MagicMock()
    body.read.return_value = json.dumps({"results": {"transcripts": [{"transcript": "hi"}]}}).encode()
    s3.get_object.return_value = {"Body": body}
    return voice.AwsSpeechToText(tr, s3, "b", "interviews", poll_interval=0), s3, tr


def test_aws_provider_deletes_audio_transcript_and_job_after_transcription(settings):
    stt, s3, tr = _aws(settings, True)
    with mock.patch("time.sleep"):
        assert stt.transcribe(b"audio") == "hi"
    keys = [c.kwargs["Key"] for c in s3.delete_object.call_args_list]
    assert any(k.startswith("interviews/audio_") for k in keys)
    assert any(k.startswith("interviews/transcripts/") and k.endswith(".json") for k in keys)
    assert tr.delete_transcription_job.called


def test_the_false_setting_is_refused_outside_debug(settings):
    settings.DEBUG = False
    stt, s3, tr = _aws(settings, False)
    with mock.patch("time.sleep"):
        assert stt.transcribe(b"audio") == "hi"
    assert any(c.kwargs["Key"].startswith("interviews/audio_") for c in s3.delete_object.call_args_list)
    assert tr.delete_transcription_job.called


def test_the_setting_can_keep_the_uploaded_audio_only_in_debug(settings):
    settings.DEBUG = True
    stt, s3, tr = _aws(settings, False)
    with mock.patch("time.sleep"):
        assert stt.transcribe(b"audio") == "hi"
    assert not s3.delete_object.called and not tr.delete_transcription_job.called


def test_an_aws_credential_route_means_the_aws_voice_provider(monkeypatch):
    monkeypatch.setattr(RESOLVE_MODULE, "resolve",
                        lambda task: ResolvedRoute(provider="bedrock", model_id="m", source="db", task=task))
    assert voice.provider_name("voice_stt") == "aws" and voice.get_registered("voice_stt") is None


def test_default_upload_cap_matches_the_proxy_limit():
    assert iv.DEFAULT_AUDIO_MAX_BYTES == 10 * 1024 * 1024 and iv.DEFAULT_AUDIO_MAX_SECONDS == 300
