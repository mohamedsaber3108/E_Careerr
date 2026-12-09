"""
Voice Interview Service

Voice-based interview capabilities. Speech-to-text and text-to-speech go through the provider interfaces
in apps.intelligence.gateway.voice; the provider is picked by the gateway config (routes voice_stt and
voice_tts), and AWS Transcribe/Polly is the default and first provider.
"""

import logging
import base64
from typing import Dict, Any, Optional

from django.conf import settings

logger = logging.getLogger(__name__)


class VoiceInterviewService:
    """
    Service for voice-based interviews.

    Features:
    - Text-to-speech through the configured provider
    - Speech-to-text through the configured provider
    - Audio processing for interview responses
    """

    def __init__(self):
        # Clients come from the AI gateway, the only place that builds AI SDK clients (spec 01b).
        from apps.intelligence.gateway.voice import aws_voice_clients

        self.polly_client, self.transcribe_client, self.s3_client = aws_voice_clients()

        self.aws_bucket = getattr(settings, 'AWS_STORAGE_BUCKET_NAME', None)
        self.aws_media_prefix = getattr(settings, 'AWS_MEDIA_PREFIX', 'interviews')

    @staticmethod
    def _count(task: str, *, ok: bool, error: str = "", user_id: int | None = None) -> None:
        try:
            from apps.intelligence.gateway.voice import record_voice

            record_voice(task, ok=ok, error=error, user_id=user_id)
        except Exception:
            logger.warning("voice_service._count: suppressed error", exc_info=True)

    def _stt_provider(self):
        from apps.intelligence.gateway.voice import AwsSpeechToText, get_registered

        return get_registered("voice_stt") or AwsSpeechToText(
            self.transcribe_client, self.s3_client, self.aws_bucket, self.aws_media_prefix)

    def _tts_provider(self):
        from apps.intelligence.gateway.voice import AwsTextToSpeech, get_registered

        return get_registered("voice_tts") or AwsTextToSpeech(self.polly_client)

    def text_to_speech(self, text: str, language: str = 'en', user_id: Optional[int] = None) -> Optional[bytes]:
        """
        Convert text to speech with the configured provider.

        Args:
            text: Text to convert to speech
            language: Language code ('en' for English, 'ar' for Arabic)

        Returns:
            Audio bytes or None if error
        """
        try:
            audio = self._tts_provider().synthesize(text, language)
            self._count("voice_tts", ok=audio is not None, error="" if audio is not None else "NoAudio",
                        user_id=user_id)
            return audio
        except Exception as e:
            logger.error(f"Text-to-speech error: {e}")
            self._count("voice_tts", ok=False, error=type(e).__name__, user_id=user_id)
            return None

    def speech_to_text(self, audio_bytes: bytes, language: str = 'en') -> Optional[str]:
        """
        Convert speech to text with the configured provider.

        Args:
            audio_bytes: Audio data in bytes
            language: Language code ('en' for English, 'ar' for Arabic)

        Returns:
            Transcribed text or None if error

        The AWS provider deletes the raw S3 audio object on every exit path (directive item 17).
        """
        try:
            text = self._stt_provider().transcribe(audio_bytes, language)
        except Exception as e:
            logger.error(f"Speech-to-text error: {e}")
            self._count("voice_stt", ok=False, error=type(e).__name__)
            return None
        self._count("voice_stt", ok=text is not None, error="" if text is not None else "NoTranscript")
        return text
    
    def process_voice_answer(self, session_id: str, audio_bytes: bytes) -> Dict[str, Any]:
        """
        Process a voice answer in an interview session.

        1. Transcribe audio to text
        2. Feed to existing interview evaluation service
        3. Find next unanswered question
        4. Convert to speech
        5. Return response

        Args:
            session_id: Interview session ID
            audio_bytes: User's audio response

        Returns:
            Response dict with transcript, evaluation, next question audio
        """
        from apps.interviews.service import interview_service
        from apps.interviews.models import InterviewSession
        from django.utils import timezone

        # Step 1: Transcribe audio
        transcript = self.speech_to_text(audio_bytes)

        if not transcript:
            return {
                'success': False,
                'error': 'Failed to transcribe audio',
                'transcript': None,
            }

        # Step 2: Get session and current question
        try:
            session = InterviewSession.objects.get(id=session_id)
        except InterviewSession.DoesNotExist:
            return {
                'success': False,
                'error': 'Session not found',
                'transcript': transcript,
            }

        # Get current unanswered question
        current_question = session.questions.filter(answer_text='').first()
        if not current_question:
            return {
                'success': False,
                'error': 'All questions already answered',
                'transcript': transcript,
            }

        # Save the transcribed answer
        current_question.answer_text = transcript
        current_question.answered_at = timezone.now()
        current_question.save()

        # Evaluate the answer using the correct public method
        evaluation = interview_service.evaluate_answer(
            question=current_question.question_text,
            answer=transcript,
            interview_type=session.interview_type,
            target_role=session.target_role
        )

        # Update question with evaluation scores
        current_question.score = evaluation.get('score', 0)
        current_question.feedback = evaluation.get('feedback', '')
        current_question.score_details = evaluation
        current_question.save()

        # Step 3: Find the next unanswered question
        next_question_obj = session.questions.filter(answer_text='').first()

        next_question = None
        next_question_audio = None

        if next_question_obj:
            next_question = {
                'id': next_question_obj.id,
                'index': next_question_obj.question_index,
                'question': next_question_obj.question_text,
            }

            # Step 4: Convert next question to speech
            audio_bytes_tts = self.text_to_speech(
                next_question_obj.question_text,
                language='en'
            )

            # Convert to base64 for API response
            if audio_bytes_tts:
                next_question_audio = base64.b64encode(audio_bytes_tts).decode('utf-8')

        return {
            'success': True,
            'transcript': transcript,
            'evaluation': evaluation,
            'next_question': next_question,
            'next_question_audio': next_question_audio,
        }
    
    def get_question_audio(self, question_text: str, language: str = 'en') -> Optional[bytes]:
        """
        Get audio for a question.
        
        Args:
            question_text: Question text
            language: Language code
            
        Returns:
            Audio bytes or None
        """
        return self.text_to_speech(question_text, language)


# Singleton instance
voice_interview_service = VoiceInterviewService()
