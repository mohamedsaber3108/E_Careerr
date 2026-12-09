"""
Interviews API Views
"""
import base64
import logging
from rest_framework import viewsets, status
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from apps.core.flags import FeatureEnabled
from apps.payments.entitlements import RequiresFeature, RequiresFeatureFor
from django.db import models
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import InterviewSession, InterviewQuestion
from .serializers import (
    InterviewSessionSerializer,
    StartInterviewSerializer,
    AnswerQuestionSerializer,
    CompleteInterviewSerializer,
    InterviewHistorySerializer,
    InterviewQuestionSerializer
)
from .service import interview_service
from .voice_service import voice_interview_service

logger = logging.getLogger(__name__)


VOICE_NOTE = {
    "en": "Voice is not available right now, so this interview runs in text mode. Type your answers.",
    "ar": "الصوت غير متاح الآن، لذا تعمل هذه المقابلة بالنص. اكتب إجاباتك.",
}
DEFAULT_AUDIO_MAX_BYTES = 10 * 1024 * 1024  # nginx refuses bodies over 10 MB (client_max_body_size 10m)
DEFAULT_AUDIO_MAX_SECONDS = 300


def voice_ready(user=None) -> bool:
    """Voice interviews can run: the `voice` switch is on and a speech-to-text provider is set up
    (the gateway's voice_stt route, or AWS Transcribe with its media bucket). Text to speech is optional:
    the browser reads questions aloud when it is missing."""
    from apps.core.flags import is_enabled

    try:
        from apps.intelligence.gateway.voice import available

        return bool(is_enabled("voice", user=user)) and available("voice_stt")
    except Exception:
        return False


def _audio_limits():
    from django.conf import settings

    return (int(getattr(settings, "INTERVIEW_AUDIO_MAX_BYTES", DEFAULT_AUDIO_MAX_BYTES)),
            int(getattr(settings, "INTERVIEW_AUDIO_MAX_SECONDS", DEFAULT_AUDIO_MAX_SECONDS)))


def audio_duration_seconds(audio: bytes, claimed=None):
    """Length of the recording: exact for WAV (from its header), else the duration the browser sent.
    None when unknown."""
    import struct

    if audio[:4] == b"RIFF" and audio[8:12] == b"WAVE" and len(audio) >= 44:
        try:
            byte_rate = struct.unpack("<I", audio[28:32])[0]
            if byte_rate:
                return (len(audio) - 44) / byte_rate
        except struct.error:
            pass
    try:
        return float(claimed) if claimed not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _text_mode_reply(message: str, http_status, question=None):
    data = {"text_mode": True, "note": VOICE_NOTE}
    if question is not None:
        data["question"] = question
    return Response({"success": http_status < 400, "data": data if http_status < 400 else None, "message": message,
                     "errors": None if http_status < 400 else {"code": "voice_unavailable", **data}},
                    status=http_status)


def _envelope(data, success=True, message=''):
    """Wrap data in the project's standard response envelope."""
    if isinstance(data, dict) and 'success' in data and 'data' in data:
        return data
    return {'success': success, 'data': data, 'message': message, 'errors': None}


class InterviewViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing interview sessions.

    list: Get all user's interview sessions
    retrieve: Get a specific interview session with questions
    create: Start a new interview session
    destroy: Delete an interview session
    """

    permission_classes = [IsAuthenticated]
    serializer_class = InterviewSessionSerializer
    throttle_scope = 'burst'

    # Voice kill switch (spec 01 task 4). Not an @action kwarg: some routes map the
    # action by hand with as_view({...}), which would skip it.
    VOICE_ACTIONS = {"voice_answer", "question_audio"}

    @staticmethod
    def _start_specs(request):
        """Spec 07 task 3: a text session uses interview_practice_text, a voice session uses voice_interviews."""
        voice = str((request.data or {}).get("mode", "text")).lower() == "voice"
        if voice and not voice_ready(getattr(request, "user", None)):
            voice = False  # the session will run in text mode, so it is counted as a text session
        return [("voice_interviews", 1)] if voice else [("interview_practice_text", 1)]

    def get_permissions(self):
        perms = super().get_permissions()
        action_name = getattr(self, "action", None)
        if action_name in self.VOICE_ACTIONS:
            perms.append(FeatureEnabled("voice")())
        else:
            perms.append(FeatureEnabled("interview_practice_text")())
        if action_name == "start":
            perms.append(RequiresFeatureFor(self._start_specs)())
        elif action_name == "voice_answer":
            perms.append(RequiresFeature("ai_credits", action="voice_interview_minute")())
        return perms

    def get_queryset(self):
        return InterviewSession.objects.filter(
            user=self.request.user
        ).order_by('-started_at')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response.data = _envelope(response.data)
        return response

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        response.data = _envelope(response.data)
        return response

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        response.data = _envelope(response.data)
        return response

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        response.data = _envelope(response.data)
        return response

    def partial_update(self, request, *args, **kwargs):
        response = super().partial_update(request, *args, **kwargs)
        response.data = _envelope(response.data)
        return response

    def destroy(self, request, *args, **kwargs):
        super().destroy(request, *args, **kwargs)
        return Response(_envelope(None, message='Deleted.'), status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['post'])
    def start(self, request):
        """
        Start a new interview session.

        POST /api/v1/interviews/start/
        {
            "interview_type": "technical",
            "target_role": "Software Engineer",
            "difficulty": "medium",
            "mode": "text"
        }
        """
        serializer = StartInterviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        interview_type = serializer.validated_data['interview_type']
        target_role = serializer.validated_data['target_role']
        difficulty = serializer.validated_data.get('difficulty', 'medium')
        mode = serializer.validated_data.get('mode', 'text')
        voice_note = None
        if mode == 'voice' and not voice_ready(request.user):
            mode, voice_note = 'text', VOICE_NOTE  # voice off or no provider: practice still runs, in text
        job_id = serializer.validated_data.get('job_id')
        language = request.data.get('language', 'en')

        # Build user context
        user_context = self._build_user_context(request.user)

        # If job_id provided, add job context (F5)
        job_context = None
        if job_id:
            from apps.jobs.models import Job
            job = get_object_or_404(Job, id=job_id)
            job_context = f"Job: {job.title} at {job.company.name}\nRequirements: {job.requirements[:300] if job.requirements else job.description[:300]}"

        # Generate questions
        questions = interview_service.generate_questions(
            interview_type=interview_type,
            target_role=target_role,
            difficulty=difficulty,
            user_context=user_context,
            job_context=job_context,
            language=language,
        )
        
        # Create session
        session = InterviewSession.objects.create(
            user=request.user,
            interview_type=interview_type,
            target_role=target_role,
            difficulty=difficulty,
            mode=mode,
            status='in_progress'
        )
        
        # Create questions
        for idx, q_data in enumerate(questions, start=1):
            InterviewQuestion.objects.create(
                session=session,
                question_index=idx,
                question_text=q_data.get('question', ''),
                score_details={'evaluation_criteria': q_data.get('evaluation_criteria', '')}
            )
        
        # Notify user that their interview session has started
        try:
            from apps.notifications.service import create_and_deliver_notification
            create_and_deliver_notification(
                user=request.user,
                notification_type='system',
                title='Interview Session Started',
                message=f'Your {interview_type} interview for {target_role} ({difficulty}) has started. Good luck!',
                related_id=str(session.id),
                related_type='interview_session',
                priority='medium',
            )
        except Exception as notif_err:
            logger.warning(f"Failed to create interview start notification: {notif_err}")

        # Get first question
        first_question = session.questions.first()
        if not first_question:
            session.delete()
            return Response({
                'success': False,
                'data': None,
                'message': 'Failed to generate interview questions. Please try again.',
                'errors': {'detail': 'No questions generated.'},
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        from apps.analytics import product_events

        product_events.interview_started(request.user, session, request)
        return Response({
            'success': True,
            'data': {
                'id': session.id,
                'session_id': session.id,
                'interview_type': session.interview_type,
                'target_role': session.target_role,
                'difficulty': session.difficulty,
                'question_count': session.questions.count(),
                'mode': session.mode,
                'voice_note': voice_note,
                'current_question': {
                    'id': first_question.id,
                    'index': first_question.question_index,
                    'question': first_question.question_text
                },
            },
            'message': '',
            'errors': None,
        }, status=status.HTTP_201_CREATED)
    
    @action(detail=True, methods=['post'])
    def answer(self, request, pk=None):
        """
        Submit an answer for the current question.
        
        POST /api/v1/interviews/{id}/answer/
        {
            "answer": "My answer text here..."
        }
        """
        session = self.get_object()
        
        # Get current question (first unanswered or first question)
        current_question = session.questions.filter(answer_text='').first()
        if not current_question:
            return Response({
                'success': False,
                'data': None,
                'message': 'All questions answered. Complete the session.',
                'errors': {'detail': 'All questions answered.'},
            }, status=status.HTTP_400_BAD_REQUEST)

        serializer = AnswerQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        answer = serializer.validated_data['answer']
        
        # Save answer
        current_question.answer_text = answer
        current_question.answered_at = timezone.now()
        current_question.save()
        
        # Evaluate answer
        evaluation = interview_service.evaluate_answer(
            question=current_question.question_text,
            answer=answer,
            interview_type=session.interview_type,
            target_role=session.target_role
        )
        
        # Update question with score
        current_question.score = evaluation.get('score', 0)
        current_question.feedback = evaluation.get('feedback', '')
        current_question.score_details = evaluation
        current_question.save()
        
        # Get next question
        next_question = session.questions.filter(answer_text='').first()
        
        return Response({
            'success': True,
            'data': {
                'session_id': session.id,
                'question_index': current_question.question_index,
                'score': evaluation.get('score', 0),
                'feedback': evaluation.get('feedback', ''),
                'dimensions': evaluation.get('dimensions', {}),
                'next_question': {
                    'id': next_question.id,
                    'index': next_question.question_index,
                    'question': next_question.question_text
                } if next_question else None,
            },
            'message': '',
            'errors': None,
        })
    
    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        """
        Complete the interview session.
        
        POST /api/v1/interviews/{id}/complete/
        """
        session = self.get_object()
        
        # Check if all questions are answered
        unanswered = session.questions.filter(answer_text='').count()
        if unanswered > 0:
            return Response({
                'success': False,
                'data': None,
                'message': f'{unanswered} questions still unanswered.',
                'errors': {'detail': f'{unanswered} questions still unanswered.'},
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Complete session
        result = interview_service.complete_session(session)

        from apps.analytics import product_events

        product_events.interview_completed(request.user, session, result.get('overall_score'), request)
        return Response({
            'success': True,
            'data': {
                'session_id': session.id,
                'overall_score': result['overall_score'],
                'score_breakdown': result['score_breakdown'],
                'feedback_summary': result['feedback_summary'],
            },
            'message': '',
            'errors': None,
        })
    
    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser], url_path='voice-answer')
    def voice_answer(self, request, pk=None):
        """
        Submit a voice answer for the current question.

        POST /api/v1/interviews/{id}/voice-answer/
        Multipart form with 'audio' file field.
        """
        session = self.get_object()

        audio_file = request.FILES.get('audio')
        if not audio_file:
            return Response(
                {'error': 'No audio file provided. Send as "audio" in multipart form.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        max_bytes, max_seconds = _audio_limits()
        if audio_file.size > max_bytes:
            return Response(
                {'error': f'Audio file too large. Maximum {max_bytes // (1024 * 1024)} MB.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        ALLOWED_AUDIO_TYPES = {
            'audio/webm', 'audio/wav', 'audio/wave', 'audio/x-wav',
            'audio/mpeg', 'audio/mp3', 'audio/ogg', 'audio/flac',
            'audio/mp4', 'audio/x-m4a', 'video/webm',
        }
        content_type = getattr(audio_file, 'content_type', '')
        if content_type and content_type not in ALLOWED_AUDIO_TYPES:
            return Response(
                {'error': f'Unsupported audio format: {content_type}. Use webm, wav, mp3, or ogg.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        audio_bytes = audio_file.read()

        AUDIO_MAGIC = {
            b'RIFF': 'wav', b'ID3': 'mp3', b'\xff\xfb': 'mp3',
            b'\xff\xf3': 'mp3', b'OggS': 'ogg', b'fLaC': 'flac',
            b'\x1aE\xdf\xa3': 'webm',
        }
        detected = False
        for magic in AUDIO_MAGIC:
            if audio_bytes[:len(magic)] == magic:
                detected = True
                break
        if not detected and len(audio_bytes) > 4:
            return Response(
                {'error': 'File does not appear to be a valid audio format.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        seconds = audio_duration_seconds(audio_bytes, request.data.get('duration_seconds'))
        if seconds is not None and seconds > max_seconds:
            return Response(
                {'error': f'Recording too long. Maximum {max_seconds // 60} minutes.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Transcribe audio. No provider or a failed transcription: the user answers in text instead.
        language = request.data.get('language', 'en')
        if not voice_ready(request.user):
            return _text_mode_reply('Voice is not available right now. Please type your answer.',
                                    status.HTTP_422_UNPROCESSABLE_ENTITY)
        transcript = voice_interview_service.speech_to_text(audio_bytes, language=language)
        del audio_bytes  # nothing keeps the raw audio after this point
        if not transcript:
            return _text_mode_reply('Failed to transcribe audio. Please try again or type your answer.',
                                    status.HTTP_422_UNPROCESSABLE_ENTITY)

        # Get current unanswered question
        current_question = session.questions.filter(answer_text='').first()
        if not current_question:
            return Response({
                'error': 'All questions answered. Complete the session.',
                'session_id': session.id
            }, status=status.HTTP_400_BAD_REQUEST)

        # Save transcribed answer
        current_question.answer_text = transcript
        current_question.answered_at = timezone.now()
        current_question.save()

        # Evaluate answer (same logic as text answer action)
        evaluation = interview_service.evaluate_answer(
            question=current_question.question_text,
            answer=transcript,
            interview_type=session.interview_type,
            target_role=session.target_role
        )

        # Update question with score
        current_question.score = evaluation.get('score', 0)
        current_question.feedback = evaluation.get('feedback', '')
        current_question.score_details = evaluation
        current_question.save()

        # Get next question
        next_question = session.questions.filter(answer_text='').first()

        # Generate TTS for next question
        next_question_audio = None
        if next_question:
            audio_data = voice_interview_service.text_to_speech(next_question.question_text, language=language)
            if audio_data:
                next_question_audio = base64.b64encode(audio_data).decode('utf-8')

        return Response({
            'success': True,
            'data': {
                'session_id': session.id,
                'question_index': current_question.question_index,
                'transcript': transcript,
                'score': evaluation.get('score', 0),
                'feedback': evaluation.get('feedback', ''),
                'dimensions': evaluation.get('dimensions', {}),
                'next_question': {
                    'id': next_question.id,
                    'index': next_question.question_index,
                    'question': next_question.question_text
                } if next_question else None,
                'next_question_audio': next_question_audio,
            },
            'message': '',
            'errors': None,
        })

    @action(detail=True, methods=['get'], url_path='question-audio/(?P<question_index>[0-9]+)')
    def question_audio(self, request, pk=None, question_index=None):
        """
        Get TTS audio for a specific question.

        GET /api/v1/interviews/{id}/question-audio/{question_index}/
        Returns audio/mpeg content.
        """
        session = self.get_object()

        # Find the question
        question = session.questions.filter(question_index=int(question_index)).first()
        if not question:
            return Response(
                {'error': f'Question {question_index} not found in session.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Generate TTS audio
        language = request.query_params.get('language', 'en')
        audio_data = voice_interview_service.text_to_speech(question.question_text, language=language)
        if not audio_data:
            # Never a 500: the question text comes back so the page can show (or read) it instead.
            return _text_mode_reply('Audio is not available right now.', status.HTTP_200_OK,
                                    question=question.question_text)

        return HttpResponse(audio_data, content_type='audio/mpeg')

    @action(detail=False, methods=['get'])
    def history(self, request):
        """
        Get user's interview history.

        GET /api/v1/interviews/history/
        """
        sessions = self.get_queryset()
        serializer = InterviewHistorySerializer(sessions, many=True)
        return Response({
            'success': True,
            'data': serializer.data,
            'message': '',
            'errors': None,
        })
    
    def _build_user_context(self, user):
        """Build user context from profile and career data."""
        context_parts = []
        
        try:
            # Get Rashid profile
            profile = getattr(user, 'rashid_profile', None)
            if profile:
                if profile.current_role:
                    context_parts.append(f"Current role: {profile.current_role}")
                if profile.target_role:
                    context_parts.append(f"Target role: {profile.target_role}")
                if profile.skills:
                    skills = profile.skills[:5] if isinstance(profile.skills, list) else []
                    if skills:
                        context_parts.append(f"Skills: {', '.join(skills)}")
        except Exception:
            logger.warning("views._build_user_context: suppressed error", exc_info=True)
        
        return '; '.join(context_parts) if context_parts else None


@api_view(['GET'])
@permission_classes([IsAuthenticated, FeatureEnabled("interview_practice_text")])
def get_interview_stats(request):
    """
    Get interview statistics for the user.
    
    GET /api/v1/interviews/stats/
    """
    user = request.user
    
    total_sessions = InterviewSession.objects.filter(user=user).count()
    completed_sessions = InterviewSession.objects.filter(user=user, status='completed').count()
    avg_score = InterviewSession.objects.filter(user=user, overall_score__isnull=False).aggregate(
        avg_score=models.Avg('overall_score')
    )['avg_score'] or 0
    
    # By type
    by_type = InterviewSession.objects.filter(user=user, status='completed').values(
        'interview_type'
    ).annotate(
        count=models.Count('id'),
        avg_score=models.Avg('overall_score')
    )
    
    return Response({
        'success': True,
        'data': {
            'total_sessions': total_sessions,
            'completed_sessions': completed_sessions,
            'avg_score': round(avg_score, 1),
            'by_type': list(by_type),
        },
        'message': '',
        'errors': None,
    })


# ── Coding Interview endpoints ──

@api_view(['POST'])
@permission_classes([IsAuthenticated, RequiresFeature("coding_practice", cost=1), FeatureEnabled("coding_practice")])
def generate_coding_problem(request):
    """Generate a coding interview problem."""
    from .coding_service import CodingInterviewService

    svc = CodingInterviewService()
    difficulty = request.data.get('difficulty', 'medium')
    topic = request.data.get('topic', 'arrays')
    language = request.data.get('language', 'python')

    problem = svc.generate_problem(difficulty=difficulty, topic=topic, language=language)
    return Response({
        'success': True,
        'data': problem,
        'message': '',
        'errors': None,
    }, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("coding_practice")])
def execute_coding_solution(request):
    """Execute user code and return results."""
    from .coding_service import CodingInterviewService

    svc = CodingInterviewService()
    code = request.data.get('code', '')
    language = request.data.get('language', 'python')
    test_cases = request.data.get('test_cases', [])

    if not code:
        return Response({'error': 'code is required'}, status=status.HTTP_400_BAD_REQUEST)

    from apps.core.code_execution import DISABLED_MESSAGE, code_execution_enabled

    if not code_execution_enabled():
        # OD-01: user code does not run until an isolated runner exists.
        return Response({
            'success': False,
            'data': None,
            'message': DISABLED_MESSAGE,
            'errors': {'code': 'code_execution_disabled'},
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    result = svc.execute_code(code=code, language=language, test_cases=test_cases)
    return Response({
        'success': True,
        'data': result,
        'message': '',
        'errors': None,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("coding_practice")])
def evaluate_coding_solution(request):
    """Evaluate a coding solution with AI feedback."""
    from .coding_service import CodingInterviewService

    svc = CodingInterviewService()
    code = request.data.get('code', '')
    problem = request.data.get('problem', {})
    language = request.data.get('language', 'python')
    execution_result = request.data.get('execution_result', {})

    if not code or not problem:
        return Response({'error': 'code and problem are required'}, status=status.HTTP_400_BAD_REQUEST)

    evaluation = svc.evaluate_solution(
        code=code, problem=problem, language=language,
        execution_result=execution_result
    )
    return Response({
        'success': True,
        'data': evaluation,
        'message': '',
        'errors': None,
    })