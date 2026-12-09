"""
Admin interface for Rule Engine, Feature Flags, and GitHub Integration.
"""

from django.contrib import admin
from django.utils.html import format_html, format_html_join
from .models import Rule, FeatureFlag, GitHubConnection, PortfolioAnalysis
from django import forms
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin as UnfoldModelAdmin, TabularInline
from unfold.contrib.filters.admin import ChoicesDropdownFilter, FieldTextFilter, RangeDateTimeFilter
from unfold.decorators import action, display

from .models import (
    ActivityLog, AdminNotification, AdminRoleAssignment, ApprovalRequest, AuditEvent, CustomRole, ExportJob,
    FeatureOverride, PipelineHealth, PlatformConfig, AdminUserNote,
)
from .admin_pages_ops import RoleInlineMixin  # also registers the site-level ops pages
from .permission_denies import StaffPermissionDeny


class ReadOnlyAdmin(UnfoldModelAdmin):
    """Records that are never edited in the list or form (changes go through the page or service that owns them)."""

    list_per_page = 50

    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


SEVERITY_LABELS = {"critical": "danger", "high": "danger", "warning": "warning", "info": "info"}
STATUS_LABELS = {
    "open": "danger", "acknowledged": "warning", "snoozed": "info", "resolved": "success",
    "pending": "warning", "approved": "success", "rejected": "danger", "expired": "info",
    "executed": "success", "failed": "danger", "allowed": "success", "denied": "danger", "error": "danger",
    "queued": "info", "running": "warning", "done": "success", "awaiting_approval": "warning",
    "success": "success", "never": "info",
}


# ── Audit and activity (01-4.2): read-only, searchable, filterable, exportable (export is added for every model) ──
@admin.register(AuditEvent)
class AuditEventAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "actor_email", "action", "target", "show_result", "status_code", "ip"]
    search_fields = ["actor_email", "action", "target", "path", "reason", "ip"]
    list_filter = [("created_at", RangeDateTimeFilter), ("result", ChoicesDropdownFilter),
                   ("action", FieldTextFilter), ("actor_email", FieldTextFilter), ("target", FieldTextFilter)]
    list_filter_submit = True
    date_hierarchy = "created_at"
    ordering = ["-created_at", "-id"]
    list_per_page = 100

    @display(description=_("Result"), ordering="result", label=STATUS_LABELS)
    def show_result(self, obj):
        return obj.result


@admin.register(ActivityLog)
class ActivityLogAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "user", "action", "target_type", "target_id"]
    search_fields = ["action", "target_type", "target_id", "user__email"]
    list_filter = [("created_at", RangeDateTimeFilter), ("action", FieldTextFilter), ("target_type", FieldTextFilter)]
    list_filter_submit = True
    list_select_related = ["user"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]
    list_per_page = 100


# ── Approvals (01-3.3). The queue page (/admin/ops/approvals/) decides; this list is the read-only history. ──
@admin.register(ApprovalRequest)
class ApprovalRequestAdmin(ReadOnlyAdmin):
    list_display = ["summary", "action", "show_risk", "show_status", "requested_by", "decided_by", "expires_at",
                    "created_at"]
    search_fields = ["summary", "action", "requested_by__email", "decided_by__email"]
    list_filter = [("status", ChoicesDropdownFilter), ("risk", FieldTextFilter), ("action", FieldTextFilter),
                   ("created_at", RangeDateTimeFilter)]
    list_filter_submit = True
    list_select_related = ["requested_by", "decided_by"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]
    readonly_fields = ["affected_records"]

    @display(description=_("Risk"), ordering="risk", label={"high": "danger", "medium": "warning", "low": "info"})
    def show_risk(self, obj):
        return obj.risk

    @display(description=_("Status"), ordering="status", label=STATUS_LABELS)
    def show_status(self, obj):
        return obj.status

    @admin.display(description=_("Affected records"))
    def affected_records(self, obj):
        from .admin_pages_ops import _affected

        return ", ".join(_affected(obj)) or "-"


# ── Roles (01-2.2): the roles page makes and changes roles; these lists show what exists ──
@admin.register(CustomRole)
class CustomRoleAdmin(ReadOnlyAdmin):
    list_display = ["name", "version", "active", "is_template", "permission_count", "created_by", "updated_at"]
    search_fields = ["name", "description"]
    list_filter = ["active", "is_template"]
    ordering = ["name"]

    @admin.display(description=_("Permissions"))
    def permission_count(self, obj):
        return len(obj.permissions or [])


@admin.register(AdminRoleAssignment)
class AdminRoleAssignmentAdmin(ReadOnlyAdmin):
    list_display = ["user", "role", "granted_by", "expires_at", "created_at"]
    search_fields = ["user__email", "role", "reason"]
    list_filter = [("role", FieldTextFilter), ("expires_at", RangeDateTimeFilter)]
    list_select_related = ["user", "granted_by"]


@admin.register(StaffPermissionDeny)
class StaffPermissionDenyAdmin(ReadOnlyAdmin):
    list_display = ["user", "permission", "reason", "expires_at", "created_by", "created_at"]
    search_fields = ["user__email", "permission", "reason"]
    list_select_related = ["user", "created_by"]


# ── Feature flags and overrides (01-5.1) ──
class FeatureOverrideForm(forms.ModelForm):
    class Meta:
        model = FeatureOverride
        fields = ["scope_type", "scope_id", "enabled", "reason", "expires_at"]

    def clean(self):
        from .flag_override_views import AUDIENCES

        data = super().clean()
        if self.cleaned_data.get("DELETE"):
            return data
        if not (data.get("reason") or "").strip():
            self.add_error("reason", _("A reason is required."))
        if data.get("scope_type") == "audience" and data.get("scope_id") not in AUDIENCES:
            self.add_error("scope_id", _("Use one of: %(a)s.") % {"a": ", ".join(sorted(AUDIENCES))})
        return data


class FeatureOverrideInline(RoleInlineMixin, TabularInline):
    model = FeatureOverride
    form = FeatureOverrideForm
    extra = 0
    fields = ["scope_type", "scope_id", "enabled", "reason", "expires_at", "updated_by", "updated_at"]
    readonly_fields = ["updated_by", "updated_at"]
    verbose_name = _("Override (user, company, plan or audience)")
    verbose_name_plural = _("Overrides (the global switch stays the kill switch)")


class FeatureFlagForm(forms.ModelForm):
    """An empty list is a valid value for the user and region lists (the model has no blank=True)."""

    class Meta:
        model = FeatureFlag
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("enabled_for_users", "regions"):
            if name in self.fields:
                self.fields[name].required = False

    def clean_enabled_for_users(self):
        return self.cleaned_data.get("enabled_for_users") or []

    def clean_regions(self):
        return self.cleaned_data.get("regions") or []


@admin.register(FeatureFlag)
class FeatureFlagAdmin(UnfoldModelAdmin):
    """Admin for FeatureFlag model. The global switch is the kill switch; overrides narrow or widen one scope."""

    form = FeatureFlagForm
    inlines = [FeatureOverrideInline]
    list_display = ['key', 'label', 'is_enabled', 'enabled_percentage', 'employer_only', 'override_count',
                    'expires_at', 'category']
    list_filter = ['is_enabled', 'employer_only', 'category', 'expires_at']
    search_fields = ['key', 'label', 'description']
    readonly_fields = ['uuid', 'created_at', 'updated_at', 'change_history']
    fieldsets = (
        ('Basic Info', {'fields': ('key', 'label', 'description', 'category')}),
        ('Status', {'fields': ('is_enabled', 'maturity')}),
        ('Targeting', {'fields': ('enabled_for_users', 'enabled_percentage', 'regions', 'employer_only')}),
        ('Timing', {'fields': ('expires_at',)}),
        ('Metadata', {'fields': ('metadata', 'uuid', 'created_at', 'updated_at')}),
        (_('Change history'), {'fields': ('change_history',)}),
    )

    HISTORY_ACTIONS = ("flags.flag.change", "flags.global.set", "flags.maturity.set",
                       "flags.override.set", "flags.override.remove")

    @admin.display(description=_("Recent changes"))
    def change_history(self, obj):
        """The last 20 audit rows for this flag (the audit log is insert-only), newest first."""
        from .models import AuditEvent

        if obj is None or not obj.pk:
            return "-"
        from django.db.models import Q

        rows = list(AuditEvent.objects.filter(
            Q(target=f"flag:{obj.key}") | Q(target__startswith=f"flag:{obj.key} "),
            action__in=self.HISTORY_ACTIONS,
        ).order_by("-created_at", "-id")[:20])
        if not rows:
            return _("No changes recorded yet.")
        return format_html_join(
            "", "<div>{} · {} · {} · {} → {} {}</div>",
            ((r.created_at.strftime("%Y-%m-%d %H:%M"), r.actor_email or "-", r.action, r.before, r.after, r.reason)
             for r in rows),
        )

    def save_model(self, request, obj, form, change):
        """A flag edit made on this page leaves one audit row listing the fields that changed."""
        if not change or not form.changed_data:
            return super().save_model(request, obj, form, change)
        from .audit import record_strict

        def _json(v):
            return v if isinstance(v, (bool, int, float, str, list, dict, type(None))) else str(v)

        old = FeatureFlag.objects.get(pk=obj.pk)
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            # form.changed_data also lists JSON fields whose text differs but whose value does not; compare values.
            fields = [f for f in form.changed_data if _json(getattr(old, f, None)) != _json(getattr(obj, f, None))]
            if fields:
                record_strict(request=request, action="flags.flag.change", target=f"flag:{obj.key}",
                              result="allowed", before={f: _json(getattr(old, f, None)) for f in fields},
                              after={f: _json(getattr(obj, f, None)) for f in fields})

    def get_queryset(self, request):
        from django.db.models import Count

        return super().get_queryset(request).annotate(_overrides=Count("overrides"))

    @admin.display(description=_("Overrides"), ordering="_overrides")
    def override_count(self, obj):
        return getattr(obj, "_overrides", 0)

    def save_formset(self, request, form, formset, change):
        """Every override change leaves its own audit row (same ones the API wrote), with the reason."""
        if formset.model is not FeatureOverride:
            return super().save_formset(request, form, formset, change)
        from .audit import record_strict

        flag = form.instance
        with transaction.atomic():
            for obj in formset.save(commit=False):
                existing = FeatureOverride.objects.filter(pk=obj.pk).first() if obj.pk else None
                before = {"enabled": existing.enabled} if existing else None
                obj.updated_by = request.user
                obj.save()
                record_strict(request=request, action="flags.override.set",
                              target=f"flag:{flag.key} {obj.scope_type}:{obj.scope_id}", result="allowed",
                              reason=obj.reason[:500], before=before, after={"enabled": obj.enabled})
            for obj in formset.deleted_objects:
                info = {"enabled": obj.enabled}
                target = f"flag:{flag.key} {obj.scope_type}:{obj.scope_id}"
                reason = obj.reason[:500]
                obj.delete()
                record_strict(request=request, action="flags.override.remove", target=target, result="allowed",
                              reason=reason or "removed", before=info)
            formset.save_m2m()


@admin.register(FeatureOverride)
class FeatureOverrideAdmin(ReadOnlyAdmin):
    list_display = ["flag", "scope_type", "scope_id", "enabled", "reason", "expires_at", "updated_by", "updated_at"]
    search_fields = ["flag__key", "scope_id", "reason"]
    list_filter = [("scope_type", ChoicesDropdownFilter), "enabled"]
    list_select_related = ["flag", "updated_by"]


# ── Platform settings, alerts, exports, pipelines, notes ──
@admin.register(PlatformConfig)
class PlatformConfigAdmin(UnfoldModelAdmin):
    list_display = ["__str__", "scrape_interval_hours", "legitimacy_threshold", "max_job_age_days",
                    "require_admin_job_review", "maintenance_mode", "updated_at", "updated_by"]
    readonly_fields = ["updated_at", "updated_by"]

    def has_add_permission(self, request, *args):
        return not PlatformConfig.objects.exists() and super().has_add_permission(request, *args)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(AdminNotification)
class AdminNotificationAdmin(ReadOnlyAdmin):
    """Staff alerts. Acknowledge here; assign, snooze, resolve and notes are on /admin/ops/notifications/."""

    list_display = ["title", "show_severity", "category", "show_status", "count", "assignee", "delivery_status",
                    "first_seen", "last_seen"]
    search_fields = ["title", "body", "dedupe_key", "entity_ref", "assignee__email"]
    list_filter = [("category", ChoicesDropdownFilter), ("severity", ChoicesDropdownFilter),
                   ("status", ChoicesDropdownFilter), ("last_seen", RangeDateTimeFilter)]
    list_filter_submit = True
    list_select_related = ["assignee"]
    ordering = ["-last_seen"]
    actions = ["acknowledge_selected", "reopen_selected"]

    @display(description=_("Severity"), ordering="severity", label=SEVERITY_LABELS)
    def show_severity(self, obj):
        return obj.severity

    @display(description=_("Status"), ordering="status", label=STATUS_LABELS)
    def show_status(self, obj):
        return obj.status

    @action(description=_("Reopen selected"))
    def reopen_selected(self, request, queryset):
        from .admin_ops_views import NotificationActionView
        from .admin_pages_ops import _outcome, _wrap

        done = 0
        for pk in list(queryset.filter(status="resolved").values_list("pk", flat=True)[:200]):
            ok, _msg = _outcome(NotificationActionView().post(_wrap(request, {"action": "reopen"}), pk))
            done += 1 if ok else 0
        self.message_user(request, _("Reopened %(n)s alert(s).") % {"n": done})

    @action(description=_("Acknowledge selected"))
    def acknowledge_selected(self, request, queryset):
        from .admin_ops_views import NotificationActionView
        from .admin_pages_ops import _outcome, _wrap

        done = 0
        for pk in list(queryset.exclude(status="resolved").values_list("pk", flat=True)[:200]):
            ok, _msg = _outcome(NotificationActionView().post(_wrap(request, {"action": "ack"}), pk))
            done += 1 if ok else 0
        self.message_user(request, _("Acknowledged %(n)s alert(s).") % {"n": done})


@admin.register(ExportJob)
class ExportJobAdmin(ReadOnlyAdmin):
    list_display = ["kind", "show_status", "row_count", "requested_by", "reason", "created_at", "expires_at"]
    search_fields = ["kind", "reason", "requested_by__email"]
    list_filter = [("status", ChoicesDropdownFilter), ("kind", FieldTextFilter), ("created_at", RangeDateTimeFilter)]
    list_select_related = ["requested_by"]
    exclude = ["file_path"]

    @display(description=_("Status"), ordering="status", label=STATUS_LABELS)
    def show_status(self, obj):
        return obj.status


@admin.register(PipelineHealth)
class PipelineHealthAdmin(ReadOnlyAdmin):
    list_display = ["task_name", "show_status", "last_run_at", "last_duration", "run_count"]
    search_fields = ["task_name", "last_error"]
    list_filter = [("last_status", ChoicesDropdownFilter)]

    @display(description=_("Last status"), ordering="last_status", label=STATUS_LABELS)
    def show_status(self, obj):
        return obj.last_status


@admin.register(AdminUserNote)
class AdminUserNoteAdmin(UnfoldModelAdmin):
    """Internal notes on users. Add only: a note is never edited or deleted."""

    list_display = ["user", "author", "short_text", "created_at"]
    search_fields = ["user__email", "text", "author__email"]
    list_select_related = ["user", "author"]
    raw_id_fields = ["user"]
    readonly_fields = ["author", "created_at"]
    ordering = ["-created_at"]

    def has_change_permission(self, request, obj=None):
        return False if obj is not None else super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description=_("Note"))
    def short_text(self, obj):
        return (obj.text or "")[:80]

    def save_model(self, request, obj, form, change):
        obj.author = request.user
        super().save_model(request, obj, form, change)


@admin.register(Rule)
class RuleAdmin(admin.ModelAdmin):
    """Admin for Rule model."""
    
    list_display = [
        'name',
        'category',
        'action_type',
        'is_active',
        'priority',
        'created_at',
    ]
    
    list_filter = [
        'category',
        'action_type',
        'is_active',
        'created_at',
    ]
    
    search_fields = [
        'name',
        'description',
    ]
    
    readonly_fields = [
        'uuid',
        'created_at',
        'updated_at',
    ]
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('name', 'description', 'category')
        }),
        ('Conditions', {
            'fields': ('conditions',),
            'description': 'Define conditions using JSON format. Example: {"operator": "ALL", "conditions": [{"field": "job.trust_score", "operator": "lt", "value": 0.4}]}'
        }),
        ('Action', {
            'fields': ('action_type', 'action_params')
        }),
        ('Settings', {
            'fields': ('is_active', 'priority', 'uuid', 'created_at', 'updated_at')
        }),
    )
    
    actions = ['activate_rules', 'deactivate_rules']
    
    def activate_rules(self, request, queryset):
        from apps.core.models import ActivityLog
        queryset.update(is_active=True)
        for rule in queryset:
            ActivityLog.objects.create(
                user=request.user,
                action="activate_rule",
                target_type="Rule",
                target_id=str(rule.pk),
                metadata={"name": rule.name},
            )
        self.message_user(request, f"Activated {queryset.count()} rules")
    activate_rules.short_description = "Activate selected rules"

    def deactivate_rules(self, request, queryset):
        from apps.core.models import ActivityLog
        queryset.update(is_active=False)
        for rule in queryset:
            ActivityLog.objects.create(
                user=request.user,
                action="deactivate_rule",
                target_type="Rule",
                target_id=str(rule.pk),
                metadata={"name": rule.name},
            )
        self.message_user(request, f"Deactivated {queryset.count()} rules")
    deactivate_rules.short_description = "Deactivate selected rules"


@admin.register(GitHubConnection)
class GitHubConnectionAdmin(admin.ModelAdmin):
    """Admin for GitHubConnection model."""
    
    list_display = [
        'username',
        'user_email',
        'last_sync_status',
        'last_synced_at',
        'created_at',
    ]
    
    list_filter = [
        'last_sync_status',
        'created_at',
    ]
    
    search_fields = [
        'username',
        'user__email',
        'github_id',
    ]
    
    readonly_fields = [
        'uuid',
        'github_id',
        'username',
        'last_synced_at',
        'last_sync_status',
        'last_sync_error',
        'created_at',
        'updated_at',
    ]
    
    fieldsets = (
        ('Connection', {
            'fields': ('user', 'github_id', 'username', 'access_token', 'refresh_token', 'expires_at')
        }),
        ('Profile', {
            'fields': ('avatar_url', 'profile_url', 'email', 'name', 'company', 'location')
        }),
        ('Sync Status', {
            'fields': ('last_synced_at', 'last_sync_status', 'last_sync_error')
        }),
        ('Metadata', {
            'fields': ('uuid', 'created_at', 'updated_at')
        }),
    )
    
    def user_email(self, obj):
        return obj.user.email
    user_email.short_description = 'User Email'


@admin.register(PortfolioAnalysis)
class PortfolioAnalysisAdmin(admin.ModelAdmin):
    """Admin for PortfolioAnalysis model."""
    
    list_display = [
        'url',
        'user_email',
        'status',
        'quality_score',
        'completeness_score',
        'project_count',
        'created_at',
    ]
    
    list_filter = [
        'status',
        'created_at',
    ]
    
    search_fields = [
        'url',
        'user__email',
    ]
    
    readonly_fields = [
        'uuid',
        'domain',
        'status',
        'error_message',
        'created_at',
        'updated_at',
    ]
    
    fieldsets = (
        ('Portfolio', {
            'fields': ('user', 'url', 'domain')
        }),
        ('Analysis Results', {
            'fields': (
                'technologies', 'projects', 'quality_score', 'completeness_score',
                'tech_stack', 'project_count', 'star_count', 'contribution_count'
            )
        }),
        ('AI Observations', {
            'fields': ('observations',)
        }),
        ('Status', {
            'fields': ('status', 'error_message')
        }),
        ('Metadata', {
            'fields': ('uuid', 'created_at', 'updated_at')
        }),
    )
    
    def user_email(self, obj):
        return obj.user.email
    user_email.short_description = 'User Email'
    
    actions = ['resync_analyses']
    
    def resync_analyses(self, request, queryset):
        # Trigger resync for selected analyses
        for analysis in queryset.filter(status='completed'):
            analysis.status = 'analyzing'
            analysis.save()
        self.message_user(request, f"Resynced {queryset.count()} analyses")
    resync_analyses.short_description = "Resync selected analyses"

# Admin pages from other modules (CMS, shell: bell, approvals, AI drawer, step-up, security, go-live).
from . import admin_cms  # noqa: E402,F401
from . import admin_shell  # noqa: E402,F401
from . import admin_360, admin_exports  # noqa: E402,F401
