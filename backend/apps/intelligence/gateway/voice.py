"""
Voice for the gateway (spec 01b task 5, spec 09 task 6).

Speech to text and text to speech sit behind two small interfaces, so interview voice is not tied to AWS.
The provider is picked through the gateway config that already exists: the active route for the task
`voice_stt` or `voice_tts` (admin: AI gateway routes) names the provider. With no route, or while the
gateway is off, the AWS provider (Transcribe, Polly, S3 hand-off, the server's own AWS access) is used.
A route that names a provider with no registered implementation fails closed with VoiceProviderError;
it never falls back silently to another vendor.

To add a provider, implement the interface and call `register_stt` / `register_tts` at import time.

Audio privacy: with INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION (default True) the raw audio, the transcript
file and the transcription job are deleted as soon as the text is read. False keeps the uploaded audio for
support (still never in the database); the local temp file is always removed.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time
import uuid
from typing import Callable, Optional, Protocol

import boto3
from django.conf import settings

from . import usage
from .providers import ResolvedRoute

logger = logging.getLogger(__name__)

DEFAULT_PROVIDER = "aws"


class VoiceProviderError(Exception):
    """The route names a voice provider that is not installed in this build."""


class SpeechToTextProvider(Protocol):
    def transcribe(self, audio: bytes, language: str = "en") -> Optional[str]:
        """Text for the audio, or None when the provider could not produce one."""


class TextToSpeechProvider(Protocol):
    def synthesize(self, text: str, language: str = "en") -> Optional[bytes]:
        """Audio bytes (mp3) for the text, or None on failure."""


def aws_voice_clients():
    """(polly, transcribe, s3) clients. The only place that builds them."""
    region = getattr(settings, "AWS_REGION", "us-east-1")
    return (boto3.client("polly", region_name=region), boto3.client("transcribe", region_name=region),
            boto3.client("s3", region_name=region))


LANGUAGE_CODES = {"en": "en-US", "ar": "ar-SA"}
POLLY_VOICES = {"en": "Matthew", "ar": "Zeina"}


class AwsTextToSpeech:
    def __init__(self, polly_client):
        self.polly = polly_client

    def synthesize(self, text: str, language: str = "en") -> Optional[bytes]:
        lang = "ar" if language == "ar" else "en"
        response = self.polly.synthesize_speech(
            Text=text, OutputFormat="mp3", VoiceId=POLLY_VOICES[lang], LanguageCode=LANGUAGE_CODES[lang])
        return response["AudioStream"].read()


def delete_after_transcription() -> bool:
    return bool(getattr(settings, "INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION", True))


def available(task: str) -> bool:
    """True when `task` (voice_stt / voice_tts) has a working provider: a registered one picked by the gateway
    route, or the AWS default (speech to text also needs the media bucket for the S3 hand-off)."""
    try:
        name = provider_name(task)
    except Exception:
        return False
    if name != DEFAULT_PROVIDER:
        return name in (_STT if task == "voice_stt" else _TTS)
    if task == "voice_stt":
        return bool(getattr(settings, "AWS_STORAGE_BUCKET_NAME", None))
    return True


class AwsSpeechToText:
    """Transcribe through S3. The raw audio object is deleted on every exit path (directive item 17)."""

    def __init__(self, transcribe_client, s3_client, bucket, prefix: str = "interviews",
                 max_wait: int = 30, poll_interval: int = 2):
        self.transcribe_client, self.s3, self.bucket, self.prefix = transcribe_client, s3_client, bucket, prefix
        self.max_wait, self.poll_interval = max_wait, poll_interval

    def transcribe(self, audio: bytes, language: str = "en") -> Optional[str]:
        s3_key = tmp_path = job_name = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp_file:
                tmp_file.write(audio)
                tmp_path = tmp_file.name
            s3_key = f"{self.prefix}/audio_{uuid.uuid4().hex}.mp3"
            self.s3.upload_file(tmp_path, self.bucket, s3_key)
            job_name = f"interview_{uuid.uuid4().hex[:8]}"
            self.transcribe_client.start_transcription_job(
                TranscriptionJobName=job_name,
                Media={"MediaFileUri": f"s3://{self.bucket}/{s3_key}"},
                MediaFormat="mp3",
                LanguageCode=LANGUAGE_CODES["en" if language == "en" else "ar"],
                OutputBucketName=self.bucket,
                OutputKey=f"{self.prefix}/transcripts/",
            )
            elapsed, job = 0, None
            while elapsed < self.max_wait:
                time.sleep(self.poll_interval)
                elapsed += self.poll_interval
                job = self.transcribe_client.get_transcription_job(TranscriptionJobName=job_name)
                if job["TranscriptionJob"]["TranscriptionJobStatus"] in ("COMPLETED", "FAILED"):
                    break
            if not job or job["TranscriptionJob"]["TranscriptionJobStatus"] != "COMPLETED":
                logger.error("Transcription job %s did not complete in time or failed", job_name)
                return None
            obj = self.s3.get_object(Bucket=self.bucket, Key=f"{self.prefix}/transcripts/{job_name}.json")
            return json.loads(obj["Body"].read())["results"]["transcripts"][0]["transcript"]
        except Exception as e:
            logger.error("Speech-to-text error: %s", e)
            return None
        finally:
            if s3_key and delete_after_transcription():
                # transcript first, raw audio last (the raw audio delete is the one that must always be tried)
                for key in (f"{self.prefix}/transcripts/{job_name}.json" if job_name else None, s3_key):
                    if not key:
                        continue
                    try:
                        self.s3.delete_object(Bucket=self.bucket, Key=key)
                    except Exception as cleanup_err:
                        if key == s3_key:
                            logger.error("Failed to delete raw audio object %s: %s", s3_key, cleanup_err)
                if job_name:
                    try:
                        self.transcribe_client.delete_transcription_job(TranscriptionJobName=job_name)
                    except Exception:
                        pass
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass


_STT: dict[str, Callable[[], SpeechToTextProvider]] = {}
_TTS: dict[str, Callable[[], TextToSpeechProvider]] = {}


def register_stt(name: str, factory: Callable[[], SpeechToTextProvider]) -> None:
    _STT[name] = factory


def register_tts(name: str, factory: Callable[[], TextToSpeechProvider]) -> None:
    _TTS[name] = factory


def provider_name(task: str) -> str:
    """Provider chosen in the gateway config for `task`; AWS when no route is set or the config is unreadable."""
    try:
        from .resolve import resolve

        route = resolve(task)
    except Exception:
        return DEFAULT_PROVIDER
    if route is None or route.provider == "bedrock":  # an AWS credential means the AWS voice services
        return DEFAULT_PROVIDER
    return route.provider


def get_registered(task: str):
    """Registered factory for the provider the gateway config picks for `task`, or None for the AWS default.

    Raises VoiceProviderError when the config names a provider nobody registered."""
    name = provider_name(task)
    if name == DEFAULT_PROVIDER:
        return None
    table = _STT if task == "voice_stt" else _TTS
    if name not in table:
        raise VoiceProviderError(f"No {task} provider registered for '{name}'")
    return table[name]()


def record_voice(task: str, *, ok: bool, user_id: int | None = None, error: str = "") -> None:
    """Count one voice call (no audio, no text). Cost stays 0: the provider bills it, not the gateway."""
    name = provider_name(task)
    route = ResolvedRoute(provider=name, model_id="polly" if task == "voice_tts" else "transcribe", source="env",
                          task=task)
    resp = None if not ok else type("R", (), {"tokens_in": 0, "tokens_out": 0, "cost_usd": 0, "latency_ms": 0})()
    usage.record(route=route, task=task, feature="voice", user_id=user_id, response=resp,
                 error="" if ok else (error or "VoiceError"))
