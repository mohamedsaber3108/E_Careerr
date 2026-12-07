"""
Admin configuration for Users app using django-unfold.
People area: saved jobs, alerts, in-app notifications, match scores, candidate profiles, recommendation feedback.
"""
from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display
from unfold.admin import ModelAdmin

try:
    from unfold.enums import Color
except ImportError:
    class Color:
        GREEN = "green"
        GRAY = "gray"
        RED = "red"
        YELLOW = "yellow"
        BLUE = "blue"
        PURPLE = "purple"

from apps.users.models import (
    SavedJob, Alert, Notification, JobMatchScore, UserProfile, RecommendationFeedback,
)


@admin.register(SavedJob)
class SavedJobAdmin(ModelAdmin):
    """
    Enhanced SavedJob admin with unfold styling.
    """
    list_display = ["user", "job", "saved_at"]
    list_filter = ["saved_at"]
    list_select_related = ["user", "job"]
    date_hierarchy = "saved_at"
    search_fields = ["user__email", "job__title"]
    ordering = ["-saved_at"]
    readonly_fields = ["saved_at"]
    raw_id_fields = ["user", "job"]

    def has_add_permission(self, request):
        return False


@admin.register(Alert)
class AlertAdmin(ModelAdmin):
    """
    Enhanced Alert admin with unfold styling.
    """
    list_display = ["user", "keyword", "work_mode", "industry", "frequency", "is_active_badge", "created_at"]
    list_filter = ["frequency", "is_active", "work_mode", "industry"]
    list_select_related = ["user"]
    date_hierarchy = "created_at"
    search_fields = ["user__email", "keyword"]
    ordering = ["-created_at"]
    readonly_fields = ["uuid", "created_at", "updated_at"]
    raw_id_fields = ["user"]

    @display(
        description=_("Active"),
        label={
            True: Color.GREEN,
            False: Color.GRAY,
        }
    )
    def is_active_badge(self, obj):
        return _("Active") if obj.is_active else _("Inactive")


@admin.register(Notification)
class NotificationAdmin(ModelAdmin):
    """
    Enhanced Notification admin with unfold styling.
    """
    list_display = ["user", "title", "type", "is_read_badge", "created_at"]
    list_filter = ["type", "is_read", "created_at"]
    list_select_related = ["user"]
    date_hierarchy = "created_at"
    search_fields = ["user__email", "title"]
    ordering = ["-created_at"]
    readonly_fields = ["uuid", "created_at", "updated_at"]
    raw_id_fields = ["user"]

    @display(
        description=_("Read"),
        label={
            True: Color.GRAY,
            False: Color.BLUE,
        }
    )
    def is_read_badge(self, obj):
        return _("Read") if obj.is_read else _("Unread")


@admin.register(JobMatchScore)
class JobMatchScoreAdmin(ModelAdmin):
    """
    Enhanced JobMatchScore admin with unfold styling.
    """
    list_display = ["user", "job", "score_display", "calculated_at"]
    list_filter = ["calculated_at"]
    list_select_related = ["user", "job"]
    date_hierarchy = "calculated_at"
    search_fields = ["user__email", "job__title"]
    ordering = ["-calculated_at"]
    readonly_fields = ["calculated_at"]
    raw_id_fields = ["user", "job"]

    @display(description=_("Score"), ordering="score")
    def score_display(self, obj):
        return f"{obj.score:.1f}%"


@admin.register(UserProfile)
class UserProfileAdmin(ModelAdmin):
    """Candidate profile: CV state, preferences and alert settings. The CV file itself is opened from here."""
    list_display = [
        "user", "current_role", "experience_years", "cv_parse_status", "cv_uploaded_at",
        "open_to_remote", "email_alerts", "alert_frequency", "updated_at",
    ]
    list_filter = ["cv_parse_status", "open_to_remote", "email_alerts", "alert_frequency", "preferred_type"]
    list_select_related = ["user"]
    date_hierarchy = "created_at"
    search_fields = ["user__email", "user__first_name", "user__last_name", "current_role"]
    ordering = ["-updated_at"]
    readonly_fields = ["created_at", "updated_at", "cv_uploaded_at", "cv_parsed_at"]
    raw_id_fields = ["user"]


@admin.register(RecommendationFeedback)
class RecommendationFeedbackAdmin(ModelAdmin):
    """Like, skip and hide signals from candidates. A record of behaviour, so it is read-only."""
    list_display = ["user", "job", "signal", "reason", "count", "updated_at"]
    list_filter = ["signal", "created_at"]
    list_select_related = ["user", "job"]
    date_hierarchy = "created_at"
    search_fields = ["user__email", "job__title", "reason"]
    ordering = ["-updated_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
