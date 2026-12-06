"""
Onboarding Views
"""
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.flags import FeatureEnabled
from apps.payments.entitlements import RequiresMinLevel

from .models import OnboardingProgress
from . import onboarding_service
from .serializers_onboarding import (
    OnboardingGoalsSerializer,
    OnboardingProgressSerializer,
    OnboardingStepSerializer,
)


@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated, FeatureEnabled("career_report")])
def onboarding_progress(request):
    """
    GET: Retrieve user's onboarding progress
    PATCH: Update onboarding progress (mark step complete)

    Endpoint: /api/v1/career/onboarding/
    """
    # Get or create onboarding progress
    progress, created = OnboardingProgress.objects.get_or_create(
        user=request.user
    )

    if request.method == 'GET':
        serializer = OnboardingProgressSerializer(progress)
        return Response(serializer.data)

    elif request.method == 'PATCH':
        step_serializer = OnboardingStepSerializer(data=request.data)
        step_serializer.is_valid(raise_exception=True)

        step_id = step_serializer.validated_data['step_id']

        # Update onboarding data if provided
        if 'career_stage' in step_serializer.validated_data:
            progress.career_stage = step_serializer.validated_data['career_stage']
        if 'primary_interest' in step_serializer.validated_data:
            progress.primary_interest = step_serializer.validated_data['primary_interest']

        # Mark step complete
        progress.mark_step_complete(step_id)

        # Return updated progress
        serializer = OnboardingProgressSerializer(progress)
        return Response(serializer.data)


# Spec 08 task 1: wizard + instant report. Off until the "onboarding_wizard"
# flag row exists and is on (admin switch); the old endpoint above is untouched.
WizardEnabled = FeatureEnabled(onboarding_service.WIZARD_FLAG, default=False)


@api_view(['GET'])
@permission_classes([IsAuthenticated, WizardEnabled, FeatureEnabled("career_report")])
def onboarding_wizard_state(request):
    """GET /api/v1/career/onboarding/wizard/ - CV status, parsed skills, saved goals, steps done."""
    progress, _ = OnboardingProgress.objects.get_or_create(user=request.user)
    return Response({'success': True, 'data': onboarding_service.wizard_state(request.user, progress)})


@api_view(['PUT'])
@permission_classes([IsAuthenticated, WizardEnabled, FeatureEnabled("career_report")])
def onboarding_wizard_goals(request):
    """PUT /api/v1/career/onboarding/goals/ - save goals and optional portfolio link."""
    serializer = OnboardingGoalsSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    profile = onboarding_service.save_goals(request.user, serializer.validated_data)
    progress, _ = OnboardingProgress.objects.get_or_create(user=request.user)
    progress.mark_step_complete('goals')
    if profile.portfolio_url:
        progress.mark_step_complete('portfolio')
    return Response({'success': True, 'data': onboarding_service.goals_snapshot(profile)})


@api_view(['GET'])
@permission_classes([IsAuthenticated, WizardEnabled, RequiresMinLevel("career_report", "basic"), FeatureEnabled("career_report")])
def onboarding_report(request):
    """GET /api/v1/career/onboarding/report/ - strengths, gaps and up to 10 direct-apply jobs."""
    return Response({'success': True, 'data': onboarding_service.build_report(request.user)})
