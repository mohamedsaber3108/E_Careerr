"""
Real-time voice interview socket (spec 09 task 6, docs/decisions/0005-voice-realtime.md).

    ws/interviews/<session_id>/voice/

Client protocol (JSON text frames plus binary audio frames):
  {"type": "start", "language": "en"|"ar"}   begin one answer; then send binary frames of 16 kHz 16-bit mono PCM
  {"type": "end"}                            the answer is finished
  {"type": "question_audio"}                 ask for the current question read aloud (mp3, base64)
Server frames:
  {"type": "partial"|"final", "text": ...}   live transcript
  {"type": "transcript", "text": ...}        the whole answer; the client submits it through the normal text
                                             answer route, so scoring and drafts work exactly as today
  {"type": "audio", "format": "mp3", "data": <base64>}
  {"type": "fallback", "text_mode": true, "note": {"en", "ar"}}   voice cannot run: type the answer instead
  {"type": "error", "code": ...}, {"type": "upgrade_required", ...}

Switches: `voice` (existing) and `voice_realtime` (default OFF). Providers come from the gateway voice route
(apps.intelligence.gateway.voice); there is no other AI client here. Audio is only ever held in memory for the
turn: nothing is written to disk, S3 or the database, so there is nothing to delete afterwards.
Size and length caps are the same settings as the upload route (INTERVIEW_AUDIO_MAX_BYTES / _MAX_SECONDS).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import math

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

logger = logging.getLogger(__name__)

CLOSE_UNAUTHENTICATED, CLOSE_OFF, CLOSE_NOT_FOUND = 4401, 4403, 4404
IDLE_SECONDS = 15  # no audio frame and no "end" for this long: the answer is finished
MAX_QUESTION_AUDIO = 20  # read-aloud requests per socket (one socket is one interview session)
WALL_MARGIN_SECONDS = 10  # a turn lasts at most the audio cap plus this, whatever the client or provider does


def _caps() -> tuple[int, int]:
    """(max bytes, max seconds) for one answer: the upload settings, and the byte cap also covers the seconds cap."""
    from apps.intelligence.gateway.voice import STREAM_BYTES_PER_SECOND
    from .views import _audio_limits

    max_bytes, max_seconds = _audio_limits()
    return min(max_bytes, max_seconds * STREAM_BYTES_PER_SECOND), max_seconds


def _gate(user, session_id: int) -> str:
    """'off' (a switch is off), 'missing' (not this user's open voice session), 'fallback' (no streaming
    provider), or 'ok'."""
    from apps.core.flags import is_enabled
    from .models import InterviewSession

    if not (is_enabled("voice", user=user) and is_enabled("voice_realtime", user=user, default=False)):
        return "off"
    if not InterviewSession.objects.filter(pk=session_id, user=user, status="in_progress", mode="voice").exists():
        return "missing"
    from apps.intelligence.gateway.voice import stream_available

    try:
        return "ok" if stream_available() else "fallback"
    except Exception:
        return "fallback"


def _consume(user):
    """None when the plan allows another voice minute, else the upgrade payload."""
    from apps.payments.entitlements import EntitlementDenied, consume_user

    try:
        consume_user(user, "ai_credits", action="voice_interview_minute")
    except EntitlementDenied as denied:
        return denied.errors_payload
    return None


def voice_minutes(seconds: float) -> int:
    """Billable minutes for real audio seconds: every started minute counts, at least one."""
    return max(1, math.ceil(seconds / 60))


def _charge(user, seconds: float) -> None:
    """Charge the voice minutes once, after a non-empty transcript. The socket is not a gateway call, so the plan
    check in _consume only checks; the charge is made here (never raises)."""
    from apps.payments import ai_credits

    ai_credits.charge(user.pk, "voice_interview_minute", units=voice_minutes(seconds))


def _current_question(user, session_id: int):
    from .models import InterviewSession

    session = InterviewSession.objects.filter(pk=session_id, user=user).first()
    question = session.questions.filter(answer_text="").first() if session else None
    return question.question_text if question else None


def _count(task: str, ok: bool, error: str = "", user_id: int | None = None) -> None:
    """One AIUsage row for a voice call, carrying the user (cost stays 0: the provider bills it)."""
    from .voice_service import VoiceInterviewService

    VoiceInterviewService._count(task, ok=ok, error=error, user_id=user_id)


def _budget_reached() -> bool:
    """True when a hard-stop AI budget covering voice (global or the `voice` feature) is used up."""
    from apps.intelligence.gateway import budget

    return budget.reached("voice")


def _text_to_speech(text: str, language: str, user_id: int | None = None):
    from .voice_service import voice_interview_service

    return voice_interview_service.text_to_speech(text, language=language, user_id=user_id)


def _note() -> dict:
    from .views import VOICE_NOTE

    return VOICE_NOTE


class InterviewVoiceConsumer(AsyncWebsocketConsumer):
    turn = None  # (queue, task) while an answer is being streamed

    async def connect(self):
        self.user = self.scope["user"]
        if not getattr(self.user, "is_authenticated", False):
            return await self.close(code=CLOSE_UNAUTHENTICATED)
        self.session_id = int(self.scope["url_route"]["kwargs"]["session_id"])
        self.sent = 0
        self.capped = False
        self.question_audio_calls = 0
        state = await database_sync_to_async(_gate)(self.user, self.session_id)
        if state == "off":
            return await self.close(code=CLOSE_OFF)
        if state == "missing":
            return await self.close(code=CLOSE_NOT_FOUND)
        await self.accept()
        if state == "fallback":
            await self._fallback()
            await self.close()

    async def disconnect(self, close_code):
        if self.turn:
            self.turn[1].cancel()
            self.turn = None

    async def _send(self, **frame):
        await self.send(text_data=json.dumps(frame))

    async def _fallback(self):
        await self._send(type="fallback", text_mode=True, note=_note())

    async def receive(self, text_data=None, bytes_data=None):
        if bytes_data is not None:
            return await self._audio(bytes_data)
        try:
            frame = json.loads(text_data or "")
            kind = frame.get("type")
        except (ValueError, AttributeError):
            return await self._send(type="error", code="bad_frame")
        if kind == "start":
            await self._start(frame)
        elif kind == "end":
            if self.turn:
                await self.turn[0].put(None)
        elif kind == "question_audio":
            await self._question_audio(frame)
        else:
            await self._send(type="error", code="bad_frame")

    async def _audio(self, chunk: bytes):
        if not self.turn or self.capped:
            return
        queue = self.turn[0]
        self.sent += len(chunk)
        max_bytes, max_seconds = _caps()
        if self.sent > max_bytes:
            self.capped = True  # keep what fits, finish the answer, drop the rest
            await self._send(type="error", code="audio_too_long", max_seconds=max_seconds)
            await queue.put(None)
            return
        await queue.put(chunk)

    async def _start(self, frame):
        if self.turn:
            return await self._send(type="error", code="turn_in_progress")
        state = await database_sync_to_async(_gate)(self.user, self.session_id)
        if state == "off":
            return await self.close(code=CLOSE_OFF)  # the kill switch also cuts sockets that are already open
        if state != "ok":
            return await self._fallback()
        if await database_sync_to_async(_budget_reached)():  # a used-up AI budget also stops voice
            return await self._fallback()
        denied = await database_sync_to_async(_consume)(self.user)
        if denied is not None:
            return await self._send(type="upgrade_required", **denied)
        self.sent, self.capped = 0, False
        queue: asyncio.Queue = asyncio.Queue()
        language = "ar" if frame.get("language") == "ar" else "en"
        self.turn = (queue, asyncio.ensure_future(self._run_turn(queue, language)))

    async def _run_turn(self, queue: asyncio.Queue, language: str):
        from apps.intelligence.gateway.voice import get_stream_provider

        async def chunks():
            while True:
                try:  # a client that goes quiet without "end" must not hold the provider stream open
                    chunk = await asyncio.wait_for(queue.get(), IDLE_SECONDS)
                except asyncio.TimeoutError:
                    return
                if chunk is None:
                    return
                yield chunk

        finals = []

        async def run_stream():
            async for text, is_final in get_stream_provider().stream(chunks(), language):
                if is_final:
                    finals.append(text)
                await self._send(type="final" if is_final else "partial", text=text)

        try:
            await asyncio.wait_for(run_stream(), _caps()[1] + WALL_MARGIN_SECONDS)  # wall-clock cap for the turn
            transcript = " ".join(finals).strip()
            await database_sync_to_async(_count)("voice_stt", bool(transcript), "" if transcript else "NoTranscript",
                                                 self.user.pk)
            if transcript:
                from apps.intelligence.gateway.voice import STREAM_BYTES_PER_SECOND

                await database_sync_to_async(_charge)(self.user, self.sent / STREAM_BYTES_PER_SECOND)
                await self._send(type="transcript", text=transcript)
            else:
                await self._fallback()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a provider failure never becomes a 500: the user types the answer
            logger.error("Real-time speech to text failed: %s", type(exc).__name__)
            await database_sync_to_async(_count)("voice_stt", False, type(exc).__name__, self.user.pk)
            await self._fallback()
        finally:
            self.turn = None

    async def _question_audio(self, frame):
        if self.question_audio_calls >= MAX_QUESTION_AUDIO:  # a client cannot loop the speech provider
            return await self._send(type="error", code="question_audio_limit")
        if await database_sync_to_async(_budget_reached)():
            return await self._fallback()
        denied = await database_sync_to_async(_consume)(self.user)
        if denied is not None:
            return await self._send(type="upgrade_required", **denied)
        self.question_audio_calls += 1
        language = "ar" if frame.get("language") == "ar" else "en"
        text = await database_sync_to_async(_current_question)(self.user, self.session_id)
        audio = await database_sync_to_async(_text_to_speech)(text, language, self.user.pk) if text else None
        if audio:
            await self._send(type="audio", format="mp3", data=base64.b64encode(audio).decode("ascii"))
        else:  # no speech provider: the browser reads the question aloud itself, as today
            await self._send(type="error", code="no_audio", question=text)
