"""
Voice Interview Service

This module provides voice-based interview capabilities using AWS Polly
for text-to-speech and AWS Transcribe for speech-to-text.
"""

import logging
import base64
from typing import Dict, Any, Optional
from io import BytesIO

from django.conf import settings

logger = logging.getLogger(__name__)


class VoiceInterviewService:
    """
    Service for voice-based interviews.
    
    Features:
    - Text-to-speech using AWS Polly
    - Speech-to-text using AWS Transcribe
    - Audio processing for interview responses
    """
    
    def __init__(self):
        # Clients come from the AI gateway, the only place that builds AI SDK clients (spec 01b).
        from apps.intelligence.gateway.voice import aws_voice_clients

        self.polly_client, self.transcribe_client, self.s3_client = aws_voice_clients()

        self.aws_bucket = getattr(settings, 'AWS_STORAGE_BUCKET_NAME', None)
        self.aws_media_prefix = getattr(settings, 'AWS_MEDIA_PREFIX', 'interviews')
    
    @staticmethod
    def _count(task: str, *, ok: bool, error: str = "") -> None:
        try:
            from apps.intelligence.gateway.voice import record_voice

            record_voice(task, ok=ok, error=error)
        except Exception:
            pass

    def text_to_speech(self, text: str, language: str = 'en') -> Optional[bytes]:
        """
        Convert text to speech using AWS Polly.
        
        Args:
            text: Text to convert to speech
            language: Language code ('en' for English, 'ar' for Arabic)
            
        Returns:
            Audio bytes or None if error
        """
        try:
            # Select voice based on language
            if language == 'ar':
                voice_id = 'Zeina'  # Arabic voice
            else:
                voice_id = 'Matthew'  # English voice
            
            response = self.polly_client.synthesize_speech(
                Text=text,
                OutputFormat='mp3',
                VoiceId=voice_id,
                LanguageCode='en-US' if language == 'en' else 'ar-SA'
            )
            
            audio = response['AudioStream'].read()
            self._count("voice_tts", ok=True)
            return audio

        except Exception as e:
            logger.error(f"Text-to-speech error: {e}")
            self._count("voice_tts", ok=False, error=type(e).__name__)
            return None
    
    def speech_to_text(self, audio_bytes: bytes, language: str = 'en') -> Optional[str]:
        """
        Convert speech to text using AWS Transcribe.

        Args:
            audio_bytes: Audio data in bytes
            language: Language code ('en' for English, 'ar' for Arabic)

        Returns:
            Transcribed text or None if error

        Directive item 17 fix: the raw S3 audio object is now cleaned up on
        EVERY exit path — success, a transcription job that times out or
        reports FAILED, and any exception — not just the happy path. The
        local temp file is also always removed. Previously, any
        non-COMPLETED job status or exception returned early WITHOUT
        deleting the uploaded object, permanently orphaning it in S3 with
        no persisted key anywhere to later reconcile it.
        """
        import uuid
        import tempfile
        import os

        s3_key = None
        tmp_path = None
        try:
            # Create temporary file
            with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as tmp_file:
                tmp_file.write(audio_bytes)
                tmp_path = tmp_file.name

            # Upload to S3
            s3_key = f"{self.aws_media_prefix}/audio_{uuid.uuid4().hex}.mp3"
            self.s3_client.upload_file(tmp_path, self.aws_bucket, s3_key)

            # Start transcription job
            job_name = f"interview_{uuid.uuid4().hex[:8]}"

            self.transcribe_client.start_transcription_job(
                TranscriptionJobName=job_name,
                Media={'MediaFileUri': f"s3://{self.aws_bucket}/{s3_key}"},
                MediaFormat='mp3',
                LanguageCode='en-US' if language == 'en' else 'ar-SA',
                OutputBucketName=self.aws_bucket,
                OutputKey=f"{self.aws_media_prefix}/transcripts/"
            )

            # Poll for job completion (max 30s, check every 2s)
            import time
            max_wait = 30
            poll_interval = 2
            elapsed = 0
            job_response = None

            while elapsed < max_wait:
                time.sleep(poll_interval)
                elapsed += poll_interval
                job_response = self.transcribe_client.get_transcription_job(
                    TranscriptionJobName=job_name
                )
                job_status = job_response['TranscriptionJob']['TranscriptionJobStatus']
                if job_status in ('COMPLETED', 'FAILED'):
                    break

            if not job_response or job_response['TranscriptionJob']['TranscriptionJobStatus'] != 'COMPLETED':
                # Terminal failure (timed out or AWS reported FAILED) — the
                # finally block below still deletes the raw audio object;
                # we just have no transcript to return.
                logger.error(f"Transcription job {job_name} did not complete in time or failed")
                return None

            # Download transcript from S3
            transcript_key = f"{self.aws_media_prefix}/transcripts/{job_name}.json"
            transcript_obj = self.s3_client.get_object(
                Bucket=self.aws_bucket,
                Key=transcript_key
            )

            import json
            transcript_data = json.loads(transcript_obj['Body'].read())

            text = transcript_data['results']['transcripts'][0]['transcript']
            self._count("voice_stt", ok=True)
            return text

        except Exception as e:
            logger.error(f"Speech-to-text error: {e}")
            return None
        finally:
            # Always attempt raw-audio cleanup, regardless of how the try
            # block exited (success, terminal transcription failure, or an
            # exception) — a cleanup failure here is logged but never masks
            # whatever the real transcript/None result already determined.
            if s3_key:
                try:
                    self.s3_client.delete_object(Bucket=self.aws_bucket, Key=s3_key)
                except Exception as cleanup_err:
                    logger.error(f"Failed to delete raw audio object {s3_key}: {cleanup_err}")
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    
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