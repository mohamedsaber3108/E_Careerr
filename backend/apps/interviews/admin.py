"""Interview practice admin: sessions and their questions.

A session is a record of what a person did and what the system scored, so both models are read-only here.
The answer text is the person's own words: open a session only when supporting that person.
"""
from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.accounts.admin_people import RoleInlineMixin

from .models import InterviewQuestion, InterviewSession


class ReadOnlyMixin:
    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class InterviewQuestionInline(RoleInlineMixin, TabularInline):
    model = InterviewQuestion
    can_edit = False
    extra = 0
    fields = ("question_index", "question_text", "score", "answered_at")
    readonly_fields = fields
    ordering = ("question_index",)


@admin.register(InterviewSession)
class InterviewSessionAdmin(ReadOnlyMixin, ModelAdmin):
    list_display = [
        "id", "user", "interview_type", "target_role", "difficulty", "mode", "status", "overall_score",
        "started_at", "completed_at",
    ]
    list_filter = ["interview_type", "difficulty", "mode", "status", "started_at"]
    list_select_related = ["user"]
    date_hierarchy = "started_at"
    ordering = ["-started_at"]
    search_fields = ["user__email", "target_role"]
    inlines = [InterviewQuestionInline]


@admin.register(InterviewQuestion)
class InterviewQuestionAdmin(ReadOnlyMixin, ModelAdmin):
    list_display = ["id", "session", "question_index", "score", "answered_at"]
    list_filter = ["answered_at"]
    list_select_related = ["session", "session__user"]
    date_hierarchy = "answered_at"
    ordering = ["-answered_at"]
    search_fields = ["session__user__email", "question_text"]
