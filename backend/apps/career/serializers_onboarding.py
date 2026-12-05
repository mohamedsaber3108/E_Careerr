"""
Onboarding Serializers
"""
from decimal import Decimal

from rest_framework import serializers
from .models import OnboardingProgress


class OnboardingProgressSerializer(serializers.ModelSerializer):
    """Serializer for onboarding progress."""

    is_complete = serializers.ReadOnlyField()

    class Meta:
        model = OnboardingProgress
        fields = [
            'id',
            'steps_completed',
            'career_stage',
            'primary_interest',
            'completed_at',
            'is_complete',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'completed_at', 'created_at', 'updated_at']


class OnboardingStepSerializer(serializers.Serializer):
    """Serializer for marking a step complete."""

    step_id = serializers.ChoiceField(
        choices=['role', 'basic_info', 'career_stage', 'cv_upload', 'skills', 'preferences', 'goals', 'portfolio', 'report']
    )

    # Optional data for specific steps
    career_stage = serializers.ChoiceField(
        choices=['student', 'junior', 'mid', 'senior', 'exec', 'career_change'],
        required=False,
        allow_blank=True
    )
    primary_interest = serializers.ChoiceField(
        choices=['find_job', 'explore', 'improve_skills', 'prepare_interviews'],
        required=False,
        allow_blank=True
    )


class OnboardingGoalsSerializer(serializers.Serializer):
    """Wizard goals step: role, country, salary, remote, optional portfolio link."""

    role = serializers.CharField(max_length=200)
    country = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    salary_min = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal('0'), required=False, allow_null=True, default=None
    )
    open_to_remote = serializers.BooleanField(required=False, default=True)
    portfolio_url = serializers.URLField(max_length=200, required=False, allow_blank=True, default='')

    def validate_role(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('This field may not be blank.')
        return value

    def validate_portfolio_url(self, value):
        if value and not value.lower().startswith(('http://', 'https://')):
            raise serializers.ValidationError('Use an http or https link.')
        return value
