"""
Profile serializers for API endpoints.

Uses CareerProfile as the canonical model (UserProfile is deprecated).
"""

import logging
from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.career.models import CareerProfile
from apps.users.models import JobMatchScore
from .cv_parser import cv_parser  # module-level instance; extract_text is an instance method
from apps.events.emitter import emit
from apps.events.types import CV_UPLOADED, CV_PARSED

User = get_user_model()
logger = logging.getLogger(__name__)


class UserProfileSerializer(serializers.ModelSerializer):
    """Full user profile serializer (backed by CareerProfile)."""

    email = serializers.EmailField(source='user.email', read_only=True)
    full_name = serializers.CharField(source='user.get_full_name', read_only=True)
    completion_percentage = serializers.SerializerMethodField()
    is_complete = serializers.SerializerMethodField()
    desired_roles = serializers.SerializerMethodField()
    desired_locations = serializers.SerializerMethodField()
    min_salary = serializers.SerializerMethodField()
    salary_currency = serializers.SerializerMethodField()
    cv_parse_status = serializers.SerializerMethodField()

    class Meta:
        model = CareerProfile
        fields = [
            'id', 'email', 'full_name',
            'cv_file', 'cv_uploaded_at', 'cv_parse_status',
            'portfolio_url',
            'skills', 'experience_years', 'education',
            'languages', 'certifications', 'current_role',
            'desired_roles', 'desired_locations',
            'preferred_type', 'open_to_remote',
            'min_salary', 'salary_currency',
            'email_alerts', 'alert_frequency', 'min_match_score',
            'completion_percentage', 'is_complete',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'email', 'full_name',
            'cv_uploaded_at', 'cv_parse_status',
            'skills', 'experience_years', 'education',
            'languages', 'certifications', 'current_role',
            'created_at', 'updated_at'
        ]

    def get_desired_roles(self, obj):
        return obj.desired_roles

    def get_desired_locations(self, obj):
        return obj.desired_locations

    def get_min_salary(self, obj):
        return obj.min_salary

    def get_salary_currency(self, obj):
        return obj.salary_currency

    def get_cv_parse_status(self, obj):
        status = obj.cv_parse_status
        if status == 'completed':
            return 'done'
        return status

    def get_completion_percentage(self, obj):
        from apps.career.completeness_calculator import calculate_profile_completeness
        result = calculate_profile_completeness(obj)
        return min(result['score'], 100)

    def get_is_complete(self, obj):
        return self.get_completion_percentage(obj) >= 60


class UserProfileUpdateSerializer(serializers.Serializer):
    """Serializer for updating user profile fields."""

    portfolio_url = serializers.URLField(required=False, allow_blank=True)
    desired_roles = serializers.ListField(
        child=serializers.CharField(max_length=100), required=False
    )
    desired_locations = serializers.ListField(
        child=serializers.CharField(max_length=100), required=False
    )
    preferred_type = serializers.CharField(max_length=20, required=False, allow_blank=True)
    open_to_remote = serializers.BooleanField(required=False)
    min_salary = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    salary_currency = serializers.CharField(max_length=3, required=False)
    email_alerts = serializers.BooleanField(required=False)
    alert_frequency = serializers.ChoiceField(
        choices=['instant', 'daily', 'weekly'], required=False
    )
    min_match_score = serializers.FloatField(required=False, min_value=0, max_value=1)

    def update(self, instance, validated_data):
        if 'desired_roles' in validated_data:
            instance.desired_roles = validated_data['desired_roles']
        if 'desired_locations' in validated_data:
            instance.desired_locations = validated_data['desired_locations']
        if 'portfolio_url' in validated_data:
            instance.portfolio_url = validated_data['portfolio_url']
        if 'preferred_type' in validated_data:
            instance.preferred_type = validated_data['preferred_type']
        if 'open_to_remote' in validated_data:
            instance.open_to_remote = validated_data['open_to_remote']
        if 'min_salary' in validated_data:
            instance.min_salary = validated_data['min_salary']
        if 'salary_currency' in validated_data:
            instance.salary_currency = validated_data['salary_currency']
        if 'email_alerts' in validated_data:
            instance.email_alerts = validated_data['email_alerts']
        if 'alert_frequency' in validated_data:
            instance.alert_frequency = validated_data['alert_frequency']
        if 'min_match_score' in validated_data:
            instance.min_match_score = validated_data['min_match_score']
        instance.save()
        return instance


class CVUploadSerializer(serializers.Serializer):
    """Handles CV file upload and parsing."""

    cv_file = serializers.FileField()

    def validate_cv_file(self, value):
        from apps.core.upload_security import upload_validator, scan_stream_for_malware

        is_valid, error_msg = upload_validator.validate(value)
        if not is_valid:
            raise serializers.ValidationError(error_msg)

        scan_result = scan_stream_for_malware(value)
        if not scan_result.clean:
            detail = scan_result.threat or scan_result.error or "scan failed"
            raise serializers.ValidationError(f"File rejected by malware scanner: {detail}")

        try:
            cv_parser.extract_text(value)
            value.seek(0)
            return value
        except ValueError as e:
            raise serializers.ValidationError(str(e))
        except Exception as e:
            raise serializers.ValidationError(f"Invalid file: {str(e)}")

    def save(self, user):
        cv_file = self.validated_data['cv_file']

        profile, created = CareerProfile.objects.get_or_create(user=user)

        try:
            emit(
                event_type=CV_UPLOADED,
                category="user",
                user=user,
                target_type="cv",
                target_id=str(profile.uuid),
                data={"filename": cv_file.name, "size": cv_file.size},
                request=None,
            )
        except Exception:
            logger.warning("serializers.save: suppressed error", exc_info=True)

        try:
            cv_text = cv_parser.extract_text(cv_file)
            cv_file.seek(0)
        except Exception as e:
            raise serializers.ValidationError(f"Failed to extract text from CV: {str(e)}")

        parsed_data = None
        try:
            from apps.intelligence.career_ai import career_ai_service as bedrock_service
            if bedrock_service.is_available:
                parsed_data = bedrock_service.parse_cv(cv_text)
        except Exception as e:
            logger.warning(f"Bedrock parsing failed, using basic extraction: {e}")

        try:
            emit(
                event_type=CV_PARSED,
                category="user",
                user=user,
                target_type="cv",
                target_id=str(profile.uuid),
                data={
                    "has_parsed_data": parsed_data is not None,
                    "skills_extracted": len(parsed_data.get('skills', {}).get('technical', [])) if parsed_data else 0,
                },
                request=None,
            )
        except Exception:
            logger.warning("serializers.save: suppressed error", exc_info=True)

        profile.cv_file = cv_file
        profile.cv_uploaded_at = timezone.now()
        profile.cv_parse_status = 'completed' if parsed_data else 'pending'

        if parsed_data:
            # §20: enrich empty fields, never silently overwrite; flag conflicts.
            from apps.profiles.cv_sync import sync_cv_to_profile
            report = sync_cv_to_profile(profile, parsed_data, apply=True)
            profile.cv_parsed_data = parsed_data
            # Persist the conflict report inside parsed data so the UI can prompt
            # the user to resolve contradictions instead of losing their data.
            if isinstance(profile.cv_parsed_data, dict):
                profile.cv_parsed_data["_sync_report"] = report.to_dict()

        profile.save()
        return profile

    def _update_from_parsed_data(self, profile, parsed_data):
        if parsed_data.get('personal'):
            personal = parsed_data['personal']
            if personal.get('portfolio'):
                profile.portfolio_url = personal['portfolio']

        if parsed_data.get('skills'):
            skills_data = parsed_data['skills']
            all_skills = []
            if skills_data.get('technical'):
                all_skills.extend(skills_data['technical'])
            if skills_data.get('soft_skills'):
                all_skills.extend(skills_data['soft_skills'])
            profile.skills = all_skills
            if skills_data.get('languages'):
                profile.languages = skills_data['languages']

        if parsed_data.get('experience'):
            from datetime import datetime
            total_months = 0
            for exp in parsed_data['experience']:
                try:
                    start_str = exp.get('start_date')
                    if not start_str:
                        continue
                    start = datetime.strptime(start_str, '%Y-%m')
                    end_str = exp.get('end_date')
                    if end_str == 'Present' or not end_str:
                        end = datetime.now()
                    else:
                        end = datetime.strptime(end_str, '%Y-%m')
                    delta_months = (end.year - start.year) * 12 + (end.month - start.month)
                    total_months += max(0, delta_months)
                except Exception as e:
                    logger.warning(f"Failed to parse experience dates: {e}")

            profile.experience_years = total_months // 12

            if parsed_data['experience']:
                current_exp = next(
                    (e for e in parsed_data['experience'] if e.get('end_date') == 'Present'),
                    parsed_data['experience'][0]
                )
                profile.current_role = current_exp.get('title', '')

        if parsed_data.get('education'):
            profile.education = parsed_data['education']

        if parsed_data.get('certifications'):
            profile.certifications = parsed_data['certifications']


class JobMatchScoreSerializer(serializers.ModelSerializer):
    """Serializer for job match scores."""

    job_title = serializers.CharField(source='job.title', read_only=True)
    company_name = serializers.CharField(source='job.company.name', read_only=True)
    job_slug = serializers.CharField(source='job.slug', read_only=True)

    class Meta:
        model = JobMatchScore
        fields = [
            'id', 'job', 'job_title', 'company_name', 'job_slug',
            'score', 'breakdown', 'calculated_at'
        ]


class ProfileCompletionSerializer(serializers.Serializer):
    total_score = serializers.IntegerField()
    is_complete = serializers.BooleanField()
    sections = serializers.DictField(child=serializers.DictField())


class SkillsUpdateSerializer(serializers.Serializer):
    skills = serializers.ListField(
        child=serializers.CharField(max_length=100),
        allow_empty=False
    )

    def validate_skills(self, value):
        if len(value) > 50:
            raise serializers.ValidationError("Maximum 50 skills allowed")
        return [skill.strip() for skill in value if skill.strip()]


class PreferencesUpdateSerializer(serializers.Serializer):
    desired_roles = serializers.ListField(
        child=serializers.CharField(max_length=100),
        required=False,
        allow_null=True
    )
    desired_locations = serializers.ListField(
        child=serializers.CharField(max_length=100),
        required=False,
        allow_null=True
    )
    preferred_type = serializers.CharField(max_length=20, required=False, allow_null=True)
    open_to_remote = serializers.BooleanField(required=False)
    min_salary = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    salary_currency = serializers.CharField(max_length=3, required=False)
