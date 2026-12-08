"""
Career Intelligence Admin

Candidate career data: profiles, skills, learning, scores, goals, cover letters, interview practice.
Records the system builds from a person's own activity (career brain, onboarding progress, cover letters) are
read-only; the learning catalogue and goals can be edited.
"""

from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.accounts.admin_people import RoleInlineMixin

from .models import (
    CareerBrain,
    CareerGoal,
    CareerGoalAction,
    CareerLearning,
    CareerProfile,
    CareerUserSkill,
    CoverLetter,
    InterviewSession,
    LearningResource,
    OnboardingProgress,
    TalentScore,
)


class ReadOnlyAdmin(ModelAdmin):
    """No add, change or delete: the row is a record of what the person or the system did."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class UserEmailMixin:
    @admin.display(description='User Email', ordering='user__email')
    def user_email(self, obj):
        return obj.user.email


@admin.register(CareerProfile)
class CareerProfileAdmin(UserEmailMixin, ModelAdmin):
    list_display = [
        'user_email',
        'completeness_score',
        'experience_years',
        'current_role',
        'open_to_remote',
        'cv_parse_status',
        'last_active_at',
    ]
    list_filter = [
        'cv_parse_status',
        'open_to_remote',
        'is_discoverable',
        'alert_frequency',
        'last_active_at',
    ]
    list_select_related = ['user']
    date_hierarchy = 'created_at'
    ordering = ['-last_active_at']
    search_fields = [
        'user__email',
        'current_role',
        'current_company',
    ]
    readonly_fields = [
        'completeness_score',
        'last_active_at',
        'cv_parsed_at',
    ]
    raw_id_fields = ['user']


@admin.register(CareerUserSkill)
class CareerUserSkillAdmin(UserEmailMixin, ModelAdmin):
    list_display = [
        'user_email',
        'skill_name',
        'proficiency',
        'verified',
        'source',
        'confidence',
    ]
    list_filter = [
        'proficiency',
        'verified',
        'source',
    ]
    list_select_related = ['user', 'skill']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    search_fields = [
        'user__email',
        'skill__name',
    ]
    raw_id_fields = ['user', 'skill']

    @admin.display(description='Skill', ordering='skill__name')
    def skill_name(self, obj):
        return obj.skill.name


@admin.register(CareerLearning)
class CareerLearningAdmin(UserEmailMixin, ModelAdmin):
    list_display = [
        'user_email',
        'title',
        'platform',
        'completed_at',
        'difficulty_level',
    ]
    list_filter = [
        'platform',
        'difficulty_level',
        'completed_at',
    ]
    list_select_related = ['user']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    search_fields = [
        'user__email',
        'title',
        'platform',
    ]
    raw_id_fields = ['user']


@admin.register(TalentScore)
class TalentScoreAdmin(UserEmailMixin, ModelAdmin):
    list_display = [
        'user_email',
        'overall_score',
        'skill_score',
        'experience_score',
        'education_score',
        'portfolio_score',
        'interview_score',
        'growth_score',
        'communication_score',
        'ai_confidence',
        'last_calculated_at',
    ]
    list_filter = [
        'last_calculated_at',
    ]
    list_select_related = ['user']
    date_hierarchy = 'last_calculated_at'
    ordering = ['-last_calculated_at']
    search_fields = [
        'user__email',
    ]
    readonly_fields = ['last_calculated_at']
    raw_id_fields = ['user']


@admin.register(InterviewSession)
class InterviewSessionAdmin(UserEmailMixin, ModelAdmin):
    list_display = [
        'user_email',
        'interview_type',
        'target_role',
        'mode',
        'difficulty',
        'overall_score',
        'duration_seconds',
        'started_at',
    ]
    list_filter = [
        'interview_type',
        'mode',
        'difficulty',
        'started_at',
    ]
    list_select_related = ['user']
    date_hierarchy = 'started_at'
    ordering = ['-started_at']
    search_fields = [
        'user__email',
        'target_role',
        'target_company',
    ]
    raw_id_fields = ['user']


@admin.register(CareerBrain)
class CareerBrainAdmin(UserEmailMixin, ReadOnlyAdmin):
    """What the system has learned about a person. Read-only; fields come from the person's own activity."""

    list_display = ['user_email', 'confidence_score', 'last_updated_at', 'created_at']
    list_filter = ['last_updated_at']
    list_select_related = ['user']
    date_hierarchy = 'last_updated_at'
    ordering = ['-last_updated_at']
    search_fields = ['user__email']


class CareerGoalActionInline(RoleInlineMixin, TabularInline):
    model = CareerGoalAction
    extra = 0
    fields = ('title', 'category', 'priority', 'status', 'due_date', 'completed_at')


@admin.register(CareerGoal)
class CareerGoalAdmin(UserEmailMixin, ModelAdmin):
    list_display = [
        'title', 'user_email', 'goal_type', 'status', 'priority', 'progress', 'target_date', 'created_at',
    ]
    list_filter = ['goal_type', 'status', 'priority', 'target_date', 'created_at']
    list_select_related = ['user']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    search_fields = ['title', 'user__email', 'target_role', 'target_company']
    readonly_fields = ['created_at', 'updated_at']
    raw_id_fields = ['user']
    inlines = [CareerGoalActionInline]


@admin.register(CareerGoalAction)
class CareerGoalActionAdmin(ModelAdmin):
    list_display = ['title', 'goal', 'category', 'priority', 'status', 'due_date', 'completed_at']
    list_filter = ['status', 'priority', 'category', 'due_date']
    list_select_related = ['goal', 'goal__user']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    search_fields = ['title', 'goal__title', 'goal__user__email']
    raw_id_fields = ['goal']


@admin.register(OnboardingProgress)
class OnboardingProgressAdmin(UserEmailMixin, ReadOnlyAdmin):
    """Where each person stopped in first-login onboarding. Read-only."""

    list_display = ['user_email', 'career_stage', 'primary_interest', 'completed_at', 'updated_at']
    list_filter = ['career_stage', 'primary_interest', 'completed_at']
    list_select_related = ['user']
    date_hierarchy = 'created_at'
    ordering = ['-updated_at']
    search_fields = ['user__email']


@admin.register(CoverLetter)
class CoverLetterAdmin(UserEmailMixin, ReadOnlyAdmin):
    """Letters written for candidates. The text is theirs, so it is read-only here."""

    list_display = ['user_email', 'job', 'version', 'tone', 'word_count', 'is_edited', 'created_at']
    list_filter = ['tone', 'is_edited', 'created_at']
    list_select_related = ['user', 'job']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    search_fields = ['user__email', 'job__title']


@admin.register(LearningResource)
class LearningResourceAdmin(ModelAdmin):
    """The learning catalogue offered to candidates."""

    list_display = ['title', 'platform', 'difficulty_level', 'duration_hours', 'is_free', 'rating', 'is_active']
    list_filter = ['platform', 'difficulty_level', 'is_free', 'is_active']
    date_hierarchy = 'created_at'
    ordering = ['title']
    search_fields = ['title', 'url', 'description']
    readonly_fields = ['created_at']
