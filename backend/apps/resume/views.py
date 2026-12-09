"""
Resume Builder Views

This module contains Django REST Framework views for resume management.
"""

import json
import logging
from django.utils import timezone
from rest_framework import status, serializers as drf_serializers
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.throttling import SimpleRateThrottle
from django.utils.translation import gettext as _
from rest_framework.permissions import IsAuthenticated, AllowAny
from apps.core.flags import FeatureEnabled
from apps.accounts.permissions import IsJobSeekerOrAdmin
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.payments import entitlements

from . import json_resume
from .models import (
    ResumeTemplate,
    Resume,
    ResumeExport,
    ProfileSection,
    SkillVerification,
)
from .serializers import (
    ResumeTemplateSerializer,
    ResumeSerializer,
    ResumeExportSerializer,
    ProfileSectionSerializer,
    SkillVerificationSerializer,
    ResumeCreateSerializer,
    ResumeUpdateSerializer,
    ResumeExportRequestSerializer,
)

logger = logging.getLogger(__name__)


@api_view(['GET'])
@permission_classes([AllowAny, FeatureEnabled("resume_builder")])
def get_resume_templates(request):
    """
    Get available resume templates.
    """
    try:
        templates = ResumeTemplate.objects.filter(is_active=True)
        return Response({
            'success': True,
            'data': ResumeTemplateSerializer(templates, many=True).data,
        })
    except Exception as e:
        logger.error("get_resume_templates_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def resumes_list_create(request):
    """
    GET: Get resumes for the authenticated user.
    POST: Create a new resume.
    """
    if request.method == 'POST':
        # Standing cap on stored CVs; inert while entitlements_enforced is OFF.
        entitlements.check_user(request.user, 'cv_profiles', 1,
                                current=Resume.objects.filter(user=request.user).count())
        return _create_resume(request)
    try:
        resumes = Resume.objects.filter(user=request.user).order_by('-updated_at')
        return Response({
            'success': True,
            'data': ResumeSerializer(resumes, many=True).data,
        })
    except Exception as e:
        logger.error("get_user_resumes_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def get_resume(request, resume_id):
    """
    Get a specific resume by ID.
    """
    try:
        resume = Resume.objects.get(uuid=resume_id, user=request.user)
        resume.last_viewed_at = timezone.now()
        resume.save()
        return Response({
            'success': True,
            'data': ResumeSerializer(resume).data,
        })
    except Resume.DoesNotExist:
        return Response({
            'success': False,
            'error': 'Resume not found',
        }, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        logger.error("get_resume_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def _create_resume(request):
    """Create a resume, within the plan's cap on stored CVs (`cv_profiles`): count, check and create under one lock."""
    from apps.payments import entitlements as ent

    with ent.standing_cap(request.user, "cv_profiles", lambda: Resume.objects.filter(user=request.user).count()):
        return _create_resume_row(request)


def _create_resume_row(request):
    """
    Create a new resume for the authenticated user.
    """
    try:
        serializer = ResumeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        resume = Resume.objects.create(
            user=request.user,
            title=serializer.validated_data.get('title', 'My Resume'),
            personal_info=serializer.validated_data.get('personal_info', {}),
            summary=serializer.validated_data.get('summary', ''),
            experience=serializer.validated_data.get('experience', []),
            education=serializer.validated_data.get('education', []),
            skills=serializer.validated_data.get('skills', []),
            projects=serializer.validated_data.get('projects', []),
            certifications=serializer.validated_data.get('certifications', []),
            languages=serializer.validated_data.get('languages', []),
            interests=serializer.validated_data.get('interests', []),
            is_public=serializer.validated_data.get('is_public', False),
            privacy_settings=serializer.validated_data.get('privacy_settings', {}),
        )
        
        # Set template if provided
        template_id = serializer.validated_data.get('template_id')
        if template_id:
            try:
                from apps.resume.models import ResumeTemplate
                resume.template = ResumeTemplate.objects.get(id=template_id)
                resume.save()
            except ResumeTemplate.DoesNotExist:
                pass
        
        return Response({
            'success': True,
            'data': ResumeSerializer(resume).data,
        }, status=status.HTTP_201_CREATED)
    except drf_serializers.ValidationError as e:
        return Response({'success': False, 'error': 'Invalid input.', 'errors': e.detail},
                        status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error("create_resume_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['PUT'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def update_resume(request, resume_id):
    """
    Update a resume.
    """
    try:
        resume = Resume.objects.get(uuid=resume_id, user=request.user)
        
        serializer = ResumeUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        
        # Update fields
        if 'title' in serializer.validated_data:
            resume.title = serializer.validated_data['title']
        if 'personal_info' in serializer.validated_data:
            resume.personal_info = serializer.validated_data['personal_info']
        if 'summary' in serializer.validated_data:
            resume.summary = serializer.validated_data['summary']
        if 'experience' in serializer.validated_data:
            resume.experience = serializer.validated_data['experience']
        if 'education' in serializer.validated_data:
            resume.education = serializer.validated_data['education']
        if 'skills' in serializer.validated_data:
            resume.skills = serializer.validated_data['skills']
        if 'projects' in serializer.validated_data:
            resume.projects = serializer.validated_data['projects']
        if 'certifications' in serializer.validated_data:
            resume.certifications = serializer.validated_data['certifications']
        if 'languages' in serializer.validated_data:
            resume.languages = serializer.validated_data['languages']
        if 'interests' in serializer.validated_data:
            resume.interests = serializer.validated_data['interests']
        if 'is_public' in serializer.validated_data:
            resume.is_public = serializer.validated_data['is_public']
        if 'privacy_settings' in serializer.validated_data:
            resume.privacy_settings = serializer.validated_data['privacy_settings']
        
        resume.save()
        
        return Response({
            'success': True,
            'data': ResumeSerializer(resume).data,
        })
    except Resume.DoesNotExist:
        return Response({
            'success': False,
            'error': 'Resume not found',
        }, status=status.HTTP_404_NOT_FOUND)
    except drf_serializers.ValidationError as e:
        return Response({'success': False, 'error': 'Invalid input.', 'errors': e.detail},
                        status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error("update_resume_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def delete_resume(request, resume_id):
    """
    Delete a resume.
    """
    try:
        resume = Resume.objects.get(uuid=resume_id, user=request.user)
        resume.delete()
        return Response({
            'success': True,
            'message': 'Resume deleted successfully',
        })
    except Resume.DoesNotExist:
        return Response({
            'success': False,
            'error': 'Resume not found',
        }, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        logger.error("delete_resume_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def export_resume(request):
    """
    Export a resume to a specific format. Returns the file directly.
    """
    from django.http import HttpResponse
    from .export_service import resume_export_service

    try:
        serializer = ResumeExportRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        resume_id = request.data.get('resume_id')
        resume = Resume.objects.get(uuid=resume_id, user=request.user)
        export_format = serializer.validated_data['format']

        format_handlers = {
            'pdf': ('application/pdf', '.pdf', resume_export_service.export_pdf),
            'html': ('text/html', '.html', resume_export_service.export_html),
            'json': ('application/json', '.json', resume_export_service.export_json),
            'docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', '.docx', resume_export_service.export_docx),
        }

        handler = format_handlers.get(export_format)
        if not handler:
            return Response({'success': False, 'error': f'Unsupported format: {export_format}'}, status=400)

        content_type, ext, export_fn = handler
        content = export_fn(resume)

        if content is None:
            return Response({'success': False, 'error': f'{export_format.upper()} generation failed'}, status=500)

        if isinstance(content, str):
            content = content.encode('utf-8')

        ResumeExport.objects.create(
            resume=resume,
            format=export_format,
            status='completed',
            completed_at=timezone.now(),
        )

        response = HttpResponse(content, content_type=content_type)
        response['Content-Disposition'] = f'attachment; filename="{resume.title}{ext}"'
        return response
    except Resume.DoesNotExist:
        return Response({
            'success': False,
            'error': 'Resume not found',
        }, status=status.HTTP_404_NOT_FOUND)
    except drf_serializers.ValidationError as e:
        return Response({
            'success': False,
            'error': str(e.detail if hasattr(e, 'detail') else e),
        }, status=status.HTTP_400_BAD_REQUEST)
    except Exception as e:
        logger.error("export_resume_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def export_json_resume(request, resume_id):
    """Download the user's own resume as a JSON Resume v1.0.0 file (UTF-8, Arabic kept as-is)."""
    from django.http import HttpResponse
    try:
        resume = Resume.objects.get(uuid=resume_id, user=request.user)
    except Resume.DoesNotExist:
        return Response({'success': False, 'error': 'Resume not found'}, status=status.HTTP_404_NOT_FOUND)
    body = json.dumps(json_resume.to_json_resume(resume), ensure_ascii=False, indent=2)
    response = HttpResponse(body.encode('utf-8'), content_type='application/json; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="resume.json"'
    return response


class JsonResumePreviewThrottle(SimpleRateThrottle):
    """Own per-user budget for import previews; rate in DEFAULT_THROTTLE_RATES["json_resume_preview"]."""
    scope = "json_resume_preview"

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': request.user.pk or self.get_ident(request)}


def _json_resume_error(code, message, http_status=status.HTTP_400_BAD_REQUEST):
    return _json_resume_errors([{'path': 'document', 'code': code, 'message': message}], http_status)


def _json_resume_errors(errors, http_status=status.HTTP_400_BAD_REQUEST):
    # Already in the API envelope (success/data/message/errors), so the renderer passes it through unchanged.
    return Response({'success': False, 'data': None, 'message': errors[0]['message'], 'errors': errors},
                    status=http_status)


@api_view(['POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
@throttle_classes([JsonResumePreviewThrottle])
def preview_json_resume_import(request, resume_id):
    """Validate a JSON Resume document and return what an import would change. Writes nothing."""
    # Size first: refuse before the body is read or parsed (we parse it ourselves, below).
    try:
        declared = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        declared = 0
    if declared > json_resume.MAX_BODY_BYTES:
        return _json_resume_error('payload_too_large', _("Request body is too large."),
                                  status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    try:
        resume = Resume.objects.get(uuid=resume_id, user=request.user)
    except Resume.DoesNotExist:
        return Response({'success': False, 'error': 'Resume not found'}, status=status.HTTP_404_NOT_FOUND)
    if len(request.body) > json_resume.MAX_BODY_BYTES:  # chunked uploads carry no Content-Length
        return _json_resume_error('payload_too_large', _("Request body is too large."),
                                  status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    try:
        doc = json.loads(request.body)
    except (ValueError, RecursionError):
        return _json_resume_error('invalid_json', _("Request body is not valid JSON."))
    try:
        updates = json_resume.from_json_resume(doc)
    except json_resume.JsonResumeError as e:
        return _json_resume_errors(e.errors)
    return Response({
        'success': True,
        'data': {
            'diff': json_resume.diff_updates(resume, updates),
            'unmapped_sections': json_resume.unmapped_sections(doc),
        },
    })


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def profile_sections_list_create(request):
    """
    GET: Get profile sections for the authenticated user.
    POST: Create a profile section.
    """
    if request.method == 'POST':
        return _create_profile_section(request)
    try:
        sections = ProfileSection.objects.filter(user=request.user).order_by('order')
        return Response({
            'success': True,
            'data': ProfileSectionSerializer(sections, many=True).data,
        })
    except Exception as e:
        logger.error("get_profile_sections_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def _create_profile_section(request):
    """
    Create a profile section.
    """
    try:
        serializer = ProfileSectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        section = ProfileSection.objects.create(
            user=request.user,
            section_type=serializer.validated_data['section_type'],
            title=serializer.validated_data.get('title', ''),
            content=serializer.validated_data.get('content', {}),
            order=serializer.validated_data.get('order', 0),
            is_visible=serializer.validated_data.get('is_visible', True),
        )
        
        return Response({
            'success': True,
            'data': ProfileSectionSerializer(section).data,
        }, status=status.HTTP_201_CREATED)
    except Exception as e:
        logger.error("create_profile_section_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin])
def skill_verifications_list_create(request):
    """
    GET: Get skill verifications for the authenticated user.
    POST: Create a skill verification.
    """
    if request.method == 'POST':
        return _create_skill_verification(request)
    try:
        verifications = SkillVerification.objects.filter(user=request.user)
        return Response({
            'success': True,
            'data': SkillVerificationSerializer(verifications, many=True).data,
        })
    except Exception as e:
        logger.error("get_skill_verifications_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def _create_skill_verification(request):
    """
    Create a skill verification.
    """
    try:
        serializer = SkillVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        verification = SkillVerification.objects.create(
            user=request.user,
            skill_name=serializer.validated_data['skill_name'],
            skill_category=serializer.validated_data.get('skill_category', ''),
            verification_method=serializer.validated_data.get('verification_method', 'cv'),
            evidence_url=serializer.validated_data.get('evidence_url', ''),
            evidence_text=serializer.validated_data.get('evidence_text', ''),
            score=serializer.validated_data.get('score', 50),
            level=serializer.validated_data.get('level', 'intermediate'),
        )
        
        return Response({
            'success': True,
            'data': SkillVerificationSerializer(verification).data,
        }, status=status.HTTP_201_CREATED)
    except Exception as e:
        logger.error("create_skill_verification_failed: %s", e)
        return Response({
            'success': False,
            'error': str(e),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class ResumeViewSet(APIView):
    """Viewset for Resume model."""
    
    permission_classes = [IsAuthenticated, FeatureEnabled("resume_builder"), IsJobSeekerOrAdmin]
    
    def get(self, request):
        """Get user resumes."""
        try:
            resumes = Resume.objects.filter(user=request.user)
            return Response({
                'success': True,
                'data': ResumeSerializer(resumes, many=True).data,
            })
        except Exception as e:
            logger.error("get_resumes_failed: %s", e)
            return Response({
                'success': False,
                'error': str(e),
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def post(self, request):
        """Create resume."""
        try:
            serializer = ResumeCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            
            resume = Resume.objects.create(
                user=request.user,
                **serializer.validated_data
            )
            
            return Response({
                'success': True,
                'data': ResumeSerializer(resume).data,
            })
        except Exception as e:
            logger.error("create_resume_failed: %s", e)
            return Response({
                'success': False,
                'error': str(e),
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class ResumeTemplateViewSet(APIView):
    """Viewset for ResumeTemplate model."""
    
    def get(self, request):
        """Get resume templates."""
        try:
            templates = ResumeTemplate.objects.filter(is_active=True)
            return Response({
                'success': True,
                'data': ResumeTemplateSerializer(templates, many=True).data,
            })
        except Exception as e:
            logger.error("get_templates_failed: %s", e)
            return Response({
                'success': False,
                'error': str(e),
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)