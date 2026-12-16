"""
Intelligence App Admin
"""
from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.decorators import display

from .models import (
    AIBatchJob, AIBudget, AICostDaily, AIGatewayConfig, AIModelPrice, AIModelRoute, AIProviderCredential, AIUsage,
    PromptUsage, PromptVersion,
)


@admin.register(PromptVersion)
class PromptVersionAdmin(ModelAdmin):
    list_display = ['feature_badge', 'name', 'version', 'model_target', 'is_active', 'is_test', 'created_at', 'created_by']
    list_filter = ['feature', 'model_target', 'is_active', 'is_test', 'created_at']
    search_fields = ['name', 'content', 'notes']
    readonly_fields = ['created_at', 'created_by']

    fieldsets = (
        ('Identification', {
            'fields': ('name', 'feature', 'version', 'is_active', 'is_test')
        }),
        ('Prompt Content', {
            'fields': ('content', 'system_prompt')
        }),
        ('Model Configuration', {
            'fields': ('model_target', 'max_tokens', 'temperature')
        }),
        ('Metadata', {
            'fields': ('notes', 'created_by', 'created_at'),
            'classes': ('collapse',)
        }),
    )

    actions = ['activate_selected', 'deactivate_selected', 'duplicate_prompt']

    def feature_badge(self, obj):
        colors = {
            'cover_letter': '#10b981',
            'cv_tailor': '#3b82f6',
            'match_explanation': '#8b5cf6',
            'interview_questions': '#f59e0b',
            'interview_evaluation': '#ef4444',
            'skill_extraction': '#06b6d4',
            'rashid_career_advice': '#ec4899',
            'rashid_interview_prep': '#f43f5e',
            'weekly_digest_tip': '#14b8a6',
        }
        color = colors.get(obj.feature, '#6b7280')
        return format_html(
            '<span style="background:{}; color:white; padding:3px 8px; border-radius:4px; font-size:11px; font-weight:600;">{}</span>',
            color,
            obj.get_feature_display()
        )
    feature_badge.short_description = 'Feature'

    def activate_selected(self, request, queryset):
        from apps.core.models import ActivityLog
        for prompt in queryset:
            PromptVersion.objects.filter(name=prompt.name, is_active=True).update(is_active=False)
            prompt.is_active = True
            prompt.save()
            ActivityLog.objects.create(
                user=request.user,
                action="activate_prompt",
                target_type="PromptVersion",
                target_id=str(prompt.pk),
                metadata={"name": prompt.name, "version": prompt.version},
            )
        self.message_user(request, f"{queryset.count()} prompts activated")
    activate_selected.short_description = "✅ Activate selected prompts"

    def deactivate_selected(self, request, queryset):
        from apps.core.models import ActivityLog
        queryset.update(is_active=False)
        for prompt in queryset:
            ActivityLog.objects.create(
                user=request.user,
                action="deactivate_prompt",
                target_type="PromptVersion",
                target_id=str(prompt.pk),
                metadata={"name": prompt.name, "version": prompt.version},
            )
        self.message_user(request, f"{queryset.count()} prompts deactivated")
    deactivate_selected.short_description = "❌ Deactivate selected prompts"

    def duplicate_prompt(self, request, queryset):
        for prompt in queryset:
            prompt.pk = None
            prompt.id = None
            prompt.is_active = False
            prompt.version += 1
            prompt.notes = f"Duplicated from v{prompt.version - 1}"
            prompt.save()
        self.message_user(request, f"{queryset.count()} prompts duplicated")
    duplicate_prompt.short_description = "📋 Duplicate as new version"

    def save_model(self, request, obj, form, change):
        if not obj.created_by:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(PromptUsage)
class PromptUsageAdmin(ModelAdmin):
    list_display = ['prompt_version', 'user', 'tokens_used', 'latency_ms', 'cost_usd', 'success', 'created_at']
    list_filter = ['success', 'created_at', 'prompt_version__feature']
    search_fields = ['prompt_version__name', 'user__email', 'error_message']
    readonly_fields = ['prompt_version', 'user', 'tokens_used', 'latency_ms', 'cost_usd', 'success', 'error_message', 'created_at']

    def has_add_permission(self, request):
        return False  # Read-only (created by system)

    def has_change_permission(self, request, obj=None):
        return False  # Read-only


class _PageOnlyAdmin(ModelAdmin):
    """AI configuration is changed on the "AI Model & API Key" page (reason, step-up, connection test).

    The model admin only lists and shows rows, so no change here can skip the step-up code.
    """

    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AIGatewayConfig)
class AIGatewayConfigAdmin(_PageOnlyAdmin):
    list_display = ["id", "enabled", "updated_by", "updated_at"]
    list_select_related = ["updated_by"]


@admin.register(AIProviderCredential)
class AIProviderCredentialAdmin(_PageOnlyAdmin):
    """Provider, label, last 4 characters, rotation. The key itself is never a field here."""

    list_display = ["provider", "label", "base_url", "key_last4", "is_active", "rotated_at", "updated_at"]
    list_filter = ["provider", "is_active"]
    search_fields = ["label", "base_url"]
    list_select_related = ["created_by"]
    ordering = ["provider", "label"]
    fields = ["provider", "label", "base_url", "key_last4", "is_active", "rotation_history", "created_by",
              "created_at", "rotated_at", "updated_at"]
    readonly_fields = fields


@admin.register(AIModelRoute)
class AIModelRouteAdmin(_PageOnlyAdmin):
    list_display = ["task", "credential", "model_id", "timeout_s", "retries", "fallback_route", "is_active",
                    "updated_at"]
    list_filter = ["task", "is_active", "credential__provider"]
    search_fields = ["model_id", "credential__label"]
    list_select_related = ["credential", "fallback_route"]
    ordering = ["task", "-is_active"]


@admin.register(AIModelPrice)
class AIModelPriceAdmin(_PageOnlyAdmin):
    """Spec 13 R3: prices are changed on the AI page (reason, step-up, audit); this list only shows them."""

    list_display = ["provider", "model_id", "input_per_1m", "output_per_1m", "cache_read_per_1m",
                    "cache_write_per_1m", "batch_discount", "effective_from", "owner_to_confirm"]
    list_filter = ["provider", "owner_to_confirm"]
    search_fields = ["model_id"]
    ordering = ["provider", "model_id", "-effective_from"]


@admin.register(AIBatchJob)
class AIBatchJobAdmin(_PageOnlyAdmin):
    """Spec 13 R6: batch ids and status only. No prompt or answer is stored."""

    list_display = ["created_at", "provider", "task", "feature", "user", "status", "batch_id", "completed_at"]
    list_filter = ["status", "provider", "task"]
    search_fields = ["batch_id", "feature", "user__email"]
    list_select_related = ["user"]


@admin.register(AICostDaily)
class AICostDailyAdmin(_PageOnlyAdmin):
    """Spec 13 R2: built each night from AIUsage; read-only (see the AI cost centre page)."""

    list_display = ["day", "user", "plan", "feature", "task", "model_id", "calls", "cost_usd"]
    list_filter = ["day", "plan", "feature", "task"]
    search_fields = ["model_id", "feature", "user__email"]
    list_select_related = ["user"]
    date_hierarchy = "day"


@admin.register(AIBudget)
class AIBudgetAdmin(_PageOnlyAdmin):
    list_display = ["scope", "feature_key", "monthly_limit_usd", "daily_limit_usd", "hard_stop", "updated_at"]
    list_filter = ["scope", "hard_stop"]
    search_fields = ["feature_key"]
    ordering = ["scope", "feature_key"]


@admin.register(AIUsage)
class AIUsageAdmin(ModelAdmin):
    """Every AI call: read-only. No prompt, no answer, no key."""

    list_display = ["created_at", "feature", "task", "user", "provider", "model_id", "tokens_in", "tokens_out",
                    "cost_usd", "latency_ms", "result_badge"]
    list_filter = ["ok", "provider", "task", "source", "feature"]
    search_fields = ["feature", "model_id", "user__email", "error_class"]
    date_hierarchy = "created_at"
    list_select_related = ["user", "staff"]
    ordering = ["-created_at"]

    @display(description=_("Result"), label={"ok": "success", "error": "danger"})
    def result_badge(self, obj):
        return ("ok", _("OK")) if obj.ok else ("error", _("Error"))

    def has_add_permission(self, request, *args):
        return False


from . import admin_pages  # noqa: E402,F401  (registers the AI pages in the admin)
