"""
Monitoring & Observability Admin

Incidents (with their timeline, M-19.5), issues, restore drills, scan and test results, security summaries and
synthetic checks (spec 09 task 1.1, M-18). Machine records (checks, test runs, scan reports, summaries) are
read-only here; the upgrade layer (apps/core/admin_upgrade.py) adds role checks, audit rows and export.
"""
from django.contrib import admin
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.filters.admin import ChoicesDropdownFilter, FieldTextFilter, RangeDateFilter, RangeDateTimeFilter
from unfold.decorators import action, display

from apps.core.admin_pages_ops import RoleInlineMixin

from . import incidents
from .models import (
    ErrorLog, HealthCheck, Incident, IncidentEntry, Issue, PerformanceMetric, RestoreDrill, ScanFinding, ScanReport,
    SecuritySummaryRun, SyntheticCheckResult, TestFailure, TestFlake, TestRun, UptimeRecord,
)

SEVERITY_LABELS = {"critical": "danger", "high": "danger", "warning": "warning", "info": "info"}
STATUS_LABELS = {"open": "danger", "acknowledged": "warning", "resolved": "success", "triaged": "warning",
                 "fixed": "success", "wontfix": "info", "ok": "success", "partial": "warning", "failed": "danger"}


class ReadOnlyModelAdmin(ModelAdmin):
    list_per_page = 50

    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(HealthCheck)
class HealthCheckAdmin(ModelAdmin):
    list_display = ['component', 'status', 'response_time_ms', 'checked_at']
    list_filter = ['component', 'status', 'checked_at']
    search_fields = ['component', 'error_message']
    readonly_fields = ['checked_at']
    date_hierarchy = 'checked_at'


@admin.register(PerformanceMetric)
class PerformanceMetricAdmin(ModelAdmin):
    list_display = ['metric_type', 'value', 'recorded_at']
    list_filter = ['metric_type', 'recorded_at']
    search_fields = ['metric_type']
    readonly_fields = ['recorded_at']
    date_hierarchy = 'recorded_at'


@admin.register(ErrorLog)
class ErrorLogAdmin(ModelAdmin):
    list_display = ['level', 'message', 'created_at']
    list_filter = ['level', 'created_at']
    search_fields = ['message', 'traceback']
    readonly_fields = ['created_at']
    date_hierarchy = 'created_at'


@admin.register(UptimeRecord)
class UptimeRecordAdmin(ModelAdmin):
    list_display = ['status', 'downtime_minutes', 'recorded_at']
    list_filter = ['status', 'recorded_at']
    search_fields = ['error_message']
    readonly_fields = ['recorded_at']
    date_hierarchy = 'recorded_at'


# ── Incidents (M-19.5) ───────────────────────────────────────────────────────
class IncidentEntryInline(RoleInlineMixin, TabularInline):
    """The timeline. Lines already written are never edited; staff add notes."""

    model = IncidentEntry
    extra = 0
    fields = ["kind", "text", "author", "created_at"]
    readonly_fields = ["kind", "author", "created_at"]
    ordering = ["created_at", "id"]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Incident)
class IncidentAdmin(ModelAdmin):
    list_display = ["id", "title", "show_severity", "show_status", "source", "opened_at", "resolved_at"]
    search_fields = ["title", "dedupe_key", "review_summary", "entries__text"]
    list_filter = [("status", ChoicesDropdownFilter), ("severity", ChoicesDropdownFilter),
                   ("source", ChoicesDropdownFilter), ("opened_at", RangeDateTimeFilter)]
    list_filter_submit = True
    date_hierarchy = "opened_at"
    ordering = ["-opened_at"]
    inlines = [IncidentEntryInline]
    actions = ["acknowledge_selected", "resolve_selected"]
    readonly_fields = ["status", "source", "dedupe_key", "opened_at", "acknowledged_at", "acknowledged_by",
                       "resolved_at", "resolved_by", "reviewed_at", "reviewed_by"]
    fieldsets = (
        (None, {"fields": ("title", "severity", "status", "source", "dedupe_key", "opened_at")}),
        (_("Handling"), {"fields": ("acknowledged_at", "acknowledged_by", "resolved_at", "resolved_by")}),
        (_("Post-incident review"), {"fields": ("review_summary", "review_root_cause", "review_follow_ups",
                                                "reviewed_at", "reviewed_by")}),
    )

    @display(description=_("Severity"), ordering="severity", label=SEVERITY_LABELS)
    def show_severity(self, obj):
        return obj.severity

    @display(description=_("Status"), ordering="status", label=STATUS_LABELS)
    def show_status(self, obj):
        return obj.status

    def save_model(self, request, obj, form, change):
        if not change:
            obj.source = "manual"
        if change and any(f in form.changed_data for f in ("review_summary", "review_root_cause", "review_follow_ups")):
            from django.utils import timezone

            obj.reviewed_at, obj.reviewed_by = timezone.now(), request.user
        super().save_model(request, obj, form, change)
        if not change:
            IncidentEntry.objects.create(incident=obj, kind="opened", text=obj.title[:2000], author=request.user)

    def get_readonly_fields(self, request, obj=None):
        base = list(super().get_readonly_fields(request, obj))
        # A review is only written once the incident is resolved.
        if obj is None or obj.status != "resolved":
            base += ["review_summary", "review_root_cause", "review_follow_ups"]
        return base

    def save_formset(self, request, form, formset, change):
        if formset.model is not IncidentEntry:
            return super().save_formset(request, form, formset, change)
        for entry in formset.save(commit=False):
            if entry.pk is None:
                entry.kind, entry.author = "note", request.user
                entry.text = entry.text.strip()[:2000]
                if entry.text:
                    entry.save()
        formset.save_m2m()

    @action(description=_("Acknowledge selected"))
    def acknowledge_selected(self, request, queryset):
        done = 0
        for inc in queryset.filter(status="open"):
            incidents.acknowledge(inc, request.user)
            done += 1
        self.message_user(request, _("Acknowledged %(n)s incident(s).") % {"n": done})

    @action(description=_("Resolve selected"))
    def resolve_selected(self, request, queryset):
        done = 0
        with transaction.atomic():
            for inc in queryset.exclude(status="resolved"):
                incidents.resolve(inc, request.user, "Resolved from the admin list")
                done += 1
        self.message_user(request, _("Resolved %(n)s incident(s).") % {"n": done})


# ── Issues ───────────────────────────────────────────────────────────────────
@admin.register(Issue)
class IssueAdmin(ModelAdmin):
    list_display = ["id", "title", "show_severity", "show_status", "source", "assignee", "incident", "created_at"]
    search_fields = ["title", "notes_en", "notes_ar", "report_text", "page_url"]
    list_filter = [("status", ChoicesDropdownFilter), ("severity", ChoicesDropdownFilter),
                   ("source", ChoicesDropdownFilter), ("created_at", RangeDateTimeFilter)]
    list_filter_submit = True
    list_select_related = ["assignee", "incident"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]
    raw_id_fields = ["assignee", "incident"]
    readonly_fields = ["source", "reporter", "page_url", "report_text", "created_at", "updated_at"]

    @display(description=_("Severity"), ordering="severity", label=SEVERITY_LABELS)
    def show_severity(self, obj):
        return obj.severity

    @display(description=_("Status"), ordering="status", label=STATUS_LABELS)
    def show_status(self, obj):
        return obj.status

    def save_model(self, request, obj, form, change):
        if not change:
            obj.source = "admin"
        super().save_model(request, obj, form, change)


@admin.register(RestoreDrill)
class RestoreDrillAdmin(ModelAdmin):
    list_display = ["performed_on", "duration_minutes", "show_result", "recorded_by", "created_at"]
    list_filter = [("result", ChoicesDropdownFilter), ("performed_on", RangeDateFilter)]
    search_fields = ["notes"]
    readonly_fields = ["recorded_by", "created_at"]
    ordering = ["-performed_on", "-id"]

    @display(description=_("Result"), ordering="result", label=STATUS_LABELS)
    def show_result(self, obj):
        return obj.result

    def save_model(self, request, obj, form, change):
        if not change:
            obj.recorded_by = request.user
        super().save_model(request, obj, form, change)


# ── Scan, test and check results: machine records, read-only ─────────────────
class ScanFindingInline(RoleInlineMixin, TabularInline):
    model = ScanFinding
    extra = 0
    fields = ["severity", "identifier", "location", "detail"]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ScanReport)
class ScanReportAdmin(ReadOnlyModelAdmin):
    list_display = ["kind", "label", "imported_at", "total", "critical", "high", "moderate", "low"]
    list_filter = [("kind", ChoicesDropdownFilter), ("imported_at", RangeDateTimeFilter)]
    search_fields = ["label", "findings__identifier", "findings__location"]
    inlines = [ScanFindingInline]
    ordering = ["-imported_at", "-id"]


@admin.register(ScanFinding)
class ScanFindingAdmin(ReadOnlyModelAdmin):
    list_display = ["identifier", "severity", "location", "detail", "report"]
    list_filter = [("severity", ChoicesDropdownFilter)]
    search_fields = ["identifier", "location", "detail"]
    list_select_related = ["report"]


@admin.register(SecuritySummaryRun)
class SecuritySummaryRunAdmin(ReadOnlyModelAdmin):
    list_display = ["created_at", "severity", "window_start", "window_end", "finding_count"]
    list_filter = [("severity", ChoicesDropdownFilter), ("created_at", RangeDateTimeFilter)]
    ordering = ["-created_at", "-id"]

    @admin.display(description=_("Findings"))
    def finding_count(self, obj):
        return len(obj.findings or [])


@admin.register(SyntheticCheckResult)
class SyntheticCheckResultAdmin(ReadOnlyModelAdmin):
    list_display = ["name", "passed", "status_code", "latency_ms", "checked_at"]
    list_filter = ["passed", ("name", FieldTextFilter), ("checked_at", RangeDateTimeFilter)]
    search_fields = ["name"]
    date_hierarchy = "checked_at"
    ordering = ["-checked_at", "-id"]


class TestFailureInline(RoleInlineMixin, TabularInline):
    model = TestFailure
    extra = 0
    fields = ["test_id", "kind", "message"]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TestRun)
class TestRunAdmin(ReadOnlyModelAdmin):
    list_display = ["sha", "label", "passed", "failed", "skipped", "duration_seconds", "imported_at"]
    list_filter = [("imported_at", RangeDateTimeFilter)]
    search_fields = ["sha", "label", "failures__test_id"]
    inlines = [TestFailureInline]
    ordering = ["-imported_at", "-id"]


@admin.register(TestFailure)
class TestFailureAdmin(ReadOnlyModelAdmin):
    list_display = ["test_id", "kind", "message", "run"]
    list_filter = [("kind", ChoicesDropdownFilter)]
    search_fields = ["test_id", "message"]
    list_select_related = ["run"]


@admin.register(TestFlake)
class TestFlakeAdmin(ReadOnlyModelAdmin):
    list_display = ["test_id", "sha", "detected_at"]
    search_fields = ["test_id", "sha"]
    list_filter = [("detected_at", RangeDateTimeFilter)]
    ordering = ["-detected_at"]
