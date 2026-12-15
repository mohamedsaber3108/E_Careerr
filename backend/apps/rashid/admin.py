"""
Admin configuration for Rashid AI Assistant using django-unfold.
Phase 3C: Admin Dashboard Extensions
"""

from django import forms
from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import display
try:
    from unfold.enums import Color
except ImportError:
    class Color:
        GREEN = "green"
        GRAY = "gray"
        RED = "red"
        YELLOW = "yellow"
        BLUE = "blue"

from .models import (
    RashidConfig,
    RashidProfile,
    RashidConversation,
    RashidMessage,
    RashidStoryBank,
    RashidUsage,
    KnowledgeChunk,
    KnowledgeCollection,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    RashidMemory,
    RashidRule,
)


@admin.register(RashidConfig)
class RashidConfigAdmin(ModelAdmin):
    """
    Admin for Rashid configuration (singleton).
    Enhanced with unfold styling.
    """
    list_display = ['ai_provider', 'bedrock_model_id', 'temperature', 'max_tokens', 'is_active', 'updated_at']
    list_filter = ['ai_provider', 'is_active']
    readonly_fields = ['updated_at']
    
    fieldsets = (
        ('AI Provider', {
            'fields': ('ai_provider', 'bedrock_region', 'bedrock_model_id', 'anthropic_model')
        }),
        ('Generation Parameters', {
            'fields': ('temperature', 'max_tokens')
        }),
        ('Prompts', {
            'fields': ('system_prompt', 'dialect_config', 'onboarding_questions'),
            'classes': ('collapse',)
        }),
        ('Limits', {
            'fields': ('daily_token_limit', 'max_conversation_len', 'auto_delete_after_days')
        }),
        ('Status', {
            'fields': ('is_active', 'updated_at')
        }),
    )
    
    def has_add_permission(self, request):
        # Only allow one config
        from .models import RashidConfig
        if RashidConfig.objects.exists():
            return False
        return super().has_add_permission(request)
    
    def has_delete_permission(self, request, obj=None):
        # Don't allow deleting the config
        return False


@admin.register(RashidProfile)
class RashidProfileAdmin(ModelAdmin):
    """
    Admin for Rashid user profiles.
    Enhanced with unfold styling.
    """
    list_display = ['user', 'experience_level', 'current_role', 'target_role', 'onboarding_complete', 'last_updated']
    list_filter = ['onboarding_complete', 'experience_level']
    search_fields = ['user__email', 'current_role', 'target_role']
    list_select_related = ['user']
    ordering = ['-last_updated']
    readonly_fields = ['last_updated']
    
    fieldsets = (
        ('User', {
            'fields': ('user',)
        }),
        ('Career Information', {
            'fields': ('experience_level', 'current_role', 'current_situation', 'target_role')
        }),
        ('Skills', {
            'fields': ('skills', 'skill_gaps')
        }),
        ('Constraints', {
            'fields': ('constraints',)
        }),
        ('Generated Plans', {
            'fields': ('career_path', 'action_plan'),
            'classes': ('collapse',)
        }),
        ('Onboarding', {
            'fields': ('onboarding_complete', 'onboarding_step', 'last_updated')
        }),
    )


class RashidMessageInline(TabularInline):
    """
    Inline admin for messages (read-only).
    """
    model = RashidMessage
    extra = 0
    readonly_fields = ['role', 'content_preview', 'tokens_used', 'created_at']
    fields = ['role', 'content_preview', 'tokens_used', 'created_at']
    
    def content_preview(self, obj):
        """Show truncated content (encrypted, so we can't show actual content)"""
        return f"[{obj.role} message - {obj.tokens_used} tokens]"
    content_preview.short_description = 'Content'
    
    def has_add_permission(self, request, obj=None):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False
    
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RashidConversation)
class RashidConversationAdmin(ModelAdmin):
    """
    Admin for Rashid conversations.
    Enhanced with unfold styling.
    """
    list_display = ['id', 'user', 'mode', 'title', 'is_active', 'started_at', 'updated_at']
    list_filter = ['mode', 'is_active']
    search_fields = ['user__email', 'title']
    list_select_related = ['user']
    date_hierarchy = 'started_at'
    readonly_fields = ['id', 'started_at', 'updated_at']
    inlines = [RashidMessageInline]
    
    fieldsets = (
        ('Conversation Info', {
            'fields': ('id', 'user', 'mode', 'title', 'job')
        }),
        ('Status', {
            'fields': ('is_active', 'started_at', 'updated_at')
        }),
    )


@admin.register(RashidMessage)
class RashidMessageAdmin(ModelAdmin):
    """
    Admin for Rashid messages (limited - content is encrypted).
    Enhanced with unfold styling.
    """
    list_display = ['id', 'conversation', 'role', 'tokens_used', 'created_at']
    list_filter = ['role']
    search_fields = ['conversation__user__email']
    list_select_related = ['conversation__user']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    readonly_fields = ['conversation', 'role', 'tokens_used', 'created_at']
    
    # Don't show content in admin (it's encrypted)
    fields = ['conversation', 'role', 'tokens_used', 'created_at']
    
    def has_add_permission(self, request):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False


@admin.register(RashidStoryBank)
class RashidStoryBankAdmin(ModelAdmin):
    """
    Admin for STAR stories.
    Enhanced with unfold styling.
    """
    list_display = ['user', 'situation_preview', 'created_at', 'updated_at']
    list_select_related = ['user']
    date_hierarchy = 'created_at'
    search_fields = ['user__email', 'situation', 'task', 'action', 'result']
    readonly_fields = ['created_at', 'updated_at']
    
    def situation_preview(self, obj):
        return obj.situation[:50] + '...' if len(obj.situation) > 50 else obj.situation
    situation_preview.short_description = 'Situation'
    
    fieldsets = (
        ('User', {
            'fields': ('user',)
        }),
        ('STAR Components', {
            'fields': ('situation', 'task', 'action', 'result', 'reflection')
        }),
        ('Tags', {
            'fields': ('tags',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at')
        }),
    )


@admin.register(RashidUsage)
class RashidUsageAdmin(ModelAdmin):
    """
    Admin for token usage tracking.
    Enhanced with unfold styling.
    """
    list_display = ['user', 'date', 'tokens_used']
    list_filter = ['date']
    search_fields = ['user__email']
    list_select_related = ['user']
    date_hierarchy = 'date'
    ordering = ['-date']
    readonly_fields = ['user', 'date', 'tokens_used']
    
    def has_add_permission(self, request):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False
    
    def has_delete_permission(self, request, obj=None):
        return False


def get_active_conversations_count():
    """Badge count for active conversations"""
    return RashidConversation.objects.filter(is_active=True).count()


# ── Rashid knowledge base, rules and memory (spec 05) ─────────────────────────
class _ReadOnlyAdmin(ModelAdmin):
    """List and detail only. These rows are made by the system (versions, passages, memory)."""

    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class RashidRuleForm(forms.ModelForm):
    class Meta:
        model = RashidRule
        fields = ['name', 'instruction', 'condition', 'priority', 'audience', 'language', 'is_active']

    def clean_condition(self):
        from .brain import rules

        cond = self.cleaned_data.get('condition') or {}
        message = rules.validate_condition(cond)
        if message:
            raise forms.ValidationError(message)
        return cond


@admin.register(RashidRule)
class RashidRuleAdmin(ModelAdmin):
    """Rules Rashid must follow. Every change is audited by the admin upgrade layer."""

    form = RashidRuleForm
    list_display = ['name', 'priority', 'audience', 'language', 'is_active', 'updated_by', 'updated_at']
    list_filter = ['is_active', 'audience', 'language']
    list_editable = ['is_active']
    search_fields = ['name', 'instruction']
    list_select_related = ['updated_by']
    ordering = ['-priority', 'name']
    readonly_fields = ['created_by', 'updated_by', 'created_at', 'updated_at']

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(KnowledgeCollection)
class KnowledgeCollectionAdmin(ModelAdmin):
    list_display = ['kind', 'title_en', 'title_ar', 'is_active', 'document_count', 'created_at']
    list_filter = ['is_active']
    search_fields = ['kind', 'title_en', 'title_ar']
    readonly_fields = ['created_at']

    @admin.display(description=_('Documents'))
    def document_count(self, obj):
        return obj.documents.count()


@admin.register(KnowledgeDocument)
class KnowledgeDocumentAdmin(ModelAdmin):
    """Knowledge documents. Saves go through the knowledge service, so a text change makes a new version
    and the passages are rebuilt."""

    list_display = ['title', 'collection', 'language', 'version', 'is_active', 'as_of', 'source_label', 'updated_at']
    list_filter = ['collection', 'language', 'is_active']
    search_fields = ['title', 'content', 'source_label', 'source_key']
    list_select_related = ['collection']
    date_hierarchy = 'updated_at'
    ordering = ['collection__kind', 'title']
    readonly_fields = ['version', 'source_key', 'source_hash', 'created_by', 'updated_by', 'created_at', 'updated_at']
    fieldsets = (
        (None, {'fields': ('collection', 'title', 'language', 'is_active')}),
        (_('Text'), {'fields': ('content',)}),
        (_('Source'), {'fields': ('source_label', 'source_url', 'as_of')}),
        (_('Record'), {'fields': ('version', 'source_key', 'source_hash', 'created_by', 'updated_by',
                                  'created_at', 'updated_at')}),
    )
    _EDITABLE = ('collection', 'title', 'language', 'content', 'source_label', 'source_url', 'as_of', 'is_active')

    def save_model(self, request, obj, form, change):
        from .brain import knowledge

        fields = {k: form.cleaned_data[k] for k in self._EDITABLE if k in form.cleaned_data and k != 'collection'}
        if change:
            current = KnowledgeDocument.objects.get(pk=obj.pk)
            if 'collection' in form.cleaned_data:
                fields['collection'] = form.cleaned_data['collection']
            saved = knowledge.update_document(current, user=request.user, **fields)
        else:
            saved = knowledge.create_document(collection=form.cleaned_data['collection'], user=request.user, **fields)
        obj.__dict__.update(saved.__dict__)


@admin.register(KnowledgeDocumentVersion)
class KnowledgeDocumentVersionAdmin(_ReadOnlyAdmin):
    list_display = ['document', 'version', 'title', 'changed_by', 'created_at']
    list_filter = ['document__collection']
    search_fields = ['title', 'document__title']
    list_select_related = ['document', 'changed_by']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']


@admin.register(KnowledgeChunk)
class KnowledgeChunkAdmin(_ReadOnlyAdmin):
    """Passages used for search. The vector itself is not shown."""

    list_display = ['document', 'position', 'text_preview', 'embedding_model']
    list_filter = ['document__collection', 'embedding_model']
    search_fields = ['text', 'document__title']
    list_select_related = ['document']
    exclude = ['embedding']

    @admin.display(description=_('Text'))
    def text_preview(self, obj):
        return (obj.text[:80] + '...') if len(obj.text) > 80 else obj.text


@admin.register(RashidMemory)
class RashidMemoryAdmin(_ReadOnlyAdmin):
    """What Rashid remembers about a user. The text is private and is never shown here."""

    list_display = ['user', 'kind', 'created_at']
    list_filter = ['kind']
    search_fields = ['user__email']
    list_select_related = ['user']
    date_hierarchy = 'created_at'
    fields = ['user', 'kind', 'created_at']
    readonly_fields = fields


# ── Spec 11 task 3: reactions (R2, R4, R7, R8). Changes are audited by the upgraded admin (admin.change). ──
from .models_reactions import (  # noqa: E402
    RashidReactionConfig, RashidReactionLog, RashidReactionMessage, RashidReactionPrefs, RashidReactionRule,
    RashidSeason,
)


@admin.register(RashidReactionRule)
class RashidReactionRuleAdmin(ModelAdmin):
    list_display = ["name", "event", "expression", "body_state", "message_key", "priority", "cooldown_seconds",
                    "is_celebration", "variant_percent", "is_active"]
    list_filter = ["is_active", "event", "expression", "is_celebration"]
    search_fields = ["name", "event", "message_key"]
    readonly_fields = ["updated_by", "created_at", "updated_at"]

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(RashidReactionMessage)
class RashidReactionMessageAdmin(ModelAdmin):
    list_display = ["key", "language", "dialect", "text", "updated_at"]
    list_filter = ["language", "dialect"]
    search_fields = ["key", "text"]


@admin.register(RashidSeason)
class RashidSeasonAdmin(ModelAdmin):
    list_display = ["key", "name_en", "name_ar", "starts_on", "ends_on", "theme", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["key", "name_en", "name_ar"]


@admin.register(RashidReactionConfig)
class RashidReactionConfigAdmin(ModelAdmin):
    list_display = ["min_gap_seconds", "daily_cap", "struggle_seconds", "updated_at"]

    def has_add_permission(self, request, *args):
        return not RashidReactionConfig.objects.exists()  # one row

    def has_delete_permission(self, request, obj=None):
        return False


class _ReadOnlyAdmin(ModelAdmin):
    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RashidReactionPrefs)
class RashidReactionPrefsAdmin(_ReadOnlyAdmin):
    """Set by each user; the admin only reads them."""

    list_display = ["user", "enabled", "talkativeness", "dialect", "voice", "cosmetic_theme", "updated_at"]
    list_filter = ["enabled", "talkativeness", "dialect"]
    search_fields = ["user__email"]
    list_select_related = ["user"]


@admin.register(RashidReactionLog)
class RashidReactionLogAdmin(_ReadOnlyAdmin):
    list_display = ["created_at", "user", "event", "expression", "message_key", "variant", "channel"]
    list_filter = ["channel", "event", "variant"]
    search_fields = ["user__email", "event"]
    list_select_related = ["user"]
    date_hierarchy = "created_at"
