"""CV Tailoring API"""
from rest_framework.decorators import api_view, permission_classes
from apps.core.flags import FeatureEnabled
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from apps.jobs.models import Job
from apps.payments.entitlements import RequiresFeatures
from .cv_tailor_service import cv_tailor_service

@api_view(['POST'])
@permission_classes([IsAuthenticated, RequiresFeatures(("cv_tailor", 1), ("ai_credits", 0, "cv_tailor")), FeatureEnabled("cv_tailor")])
def cv_tailor_suggestions(request, job_id):
    job = get_object_or_404(Job, uuid=job_id)
    result = cv_tailor_service.analyze(request.user, job)
    from apps.analytics import product_events

    product_events.cv_tailored(request.user, job, request)
    return Response(result)
