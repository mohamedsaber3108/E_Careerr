"""
Monitoring & Observability Admin

Incidents (with their timeline, M-19.5), issues, restore drills, scan and test results, security summaries and
synthetic checks (spec 09 task 1.1, M-18). Machine records (checks, test runs, scan reports, summaries) are
read-only here; the upgrade layer (apps/core/admin_upgrade.py) adds role checks, audit rows and export.
"""
from datetime import timedelta

from django.contrib import admin
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.filters.admin import ChoicesDropdownFilter, FieldTextFilter, RangeDateFilter, RangeDateTimeFilter
from unfold.decorators import action, display

from apps.core.admin_pages_ops import RoleInlineMixin
from apps.core.admin_upgrade import _role_ok

from . import incidents
from .models import (
    ErrorLog, HealthCheck, Incident, IncidentEntry, Issue, MaintenanceWindow, OnCallContact, PerformanceMetric,
    RestoreDrill, ScanFinding, ScanReport, SecuritySummaryRun, SyntheticCheckResult, TestFailure, TestFlake, TestRun, UptimeRecord,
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
    list_display = ["id", "title", "show_severity", "show_status", "source", "error_code", "affected_users",
                    "show_known", "assignee", "incident_link", "last_seen_at"]
    search_fields = ["title", "notes_en", "notes_ar", "report_text", "page_url", "error_code", "build_commit",
                     "alert_key"]
    list_filter = [("status", ChoicesDropdownFilter), ("severity", ChoicesDropdownFilter),
                   ("source", ChoicesDropdownFilter), "known_issue", ("created_at", RangeDateTimeFilter),
                   ("last_seen_at", RangeDateTimeFilter)]
    list_filter_submit = True
    list_select_related = ["assignee", "incident"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]
    raw_id_fields = ["assignee", "incident"]
    readonly_fields = ["source", "reporter", "page_url", "report_text", "created_at", "updated_at", "first_seen_at",
                       "incident_link"]
    actions = ["mark_known_issue", "end_known_issue"]
    fieldsets = (
        (None, {"fields": ("title", "severity", "status", "source", "assignee", "incident", "incident_link")}),
        (_("Where and when"), {"fields": ("page_url", "first_seen_at", "last_seen_at", "error_code", "build_commit")}),
        (_("Impact"), {"fields": ("affected_users", "impact")}),
        (_("Known issue"), {"fields": ("known_issue", "known_until", "alert_key")}),
        (_("Notes and report"), {"fields": ("notes_en", "notes_ar", "reporter", "report_text", "created_at",
                                            "updated_at")}),
    )

    @display(description=_("Severity"), ordering="severity", label=SEVERITY_LABELS)
    def show_severity(self, obj):
        return obj.severity

    @display(description=_("Status"), ordering="status", label=STATUS_LABELS)
    def show_status(self, obj):
        return obj.status

    @display(description=_("Known issue"), boolean=True, ordering="known_issue")
    def show_known(self, obj):
        return obj.known_active

    @display(description=_("Incident"))
    def incident_link(self, obj):
        if not obj.incident_id:
            return "-"
        try:
            url = reverse("admin:monitoring_incident_change", args=[obj.incident_id])
        except NoReverseMatch:
            return str(obj.incident)
        return format_html('<a href="{}">{}</a>', url, obj.incident)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.source = "admin"
        super().save_model(request, obj, form, change)

    @action(description=_("Mark as known issue (7 days, quiets its alerts)"))
    def mark_known_issue(self, request, queryset):
        until = timezone.now() + timedelta(days=7)
        done = queryset.update(known_issue=True, known_until=until)
        self.message_user(request, _("%(n)s issue(s) marked as known until %(d)s. An issue without an alert key "
                                     "quiets nothing.") % {"n": done, "d": until.strftime("%Y-%m-%d")})

    @action(description=_("End known issue"))
    def end_known_issue(self, request, queryset):
        done = queryset.update(known_issue=False, known_until=None)
        self.message_user(request, _("%(n)s issue(s) are no longer known issues.") % {"n": done})


@admin.register(MaintenanceWindow)
class MaintenanceWindowAdmin(ModelAdmin):
    """Planned maintenance. Alerts raised inside an active window are recorded but not e-mailed."""

    list_display = ["name", "starts_at", "ends_at", "categories", "is_active", "show_now", "created_by"]
    list_filter = ["is_active", ("starts_at", RangeDateTimeFilter)]
    search_fields = ["name", "reason", "categories"]
    readonly_fields = ["created_by", "created_at"]
    ordering = ["-starts_at"]

    @display(description=_("Running now"), boolean=True)
    def show_now(self, obj):
        now = timezone.now()
        return bool(obj.is_active and obj.starts_at <= now < obj.ends_at)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(OnCallContact)
class OnCallContactAdmin(ModelAdmin):
    """Who is e-mailed for a high or critical staff alert (besides its assignee)."""

    list_display = ["name", "email", "is_active", "created_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "email"]
    readonly_fields = ["created_at"]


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
    actions_list = ["run_now"]

    def has_run_permission(self, request):
        return _role_ok(request, "system.flags")

    @action(description=_("Run the synthetic checks now"), permissions=["run"], url_path="run-now")
    def run_now(self, request):
        """M18.4: queue the existing synthetic-check task once, even while the schedule switch is off. Audited."""
        from apps.core.audit import record_strict

        from .tasks import run_synthetic_checks

        try:
            with transaction.atomic():
                record_strict(request=request, action="monitoring.synthetic_run_now", target="synthetic:all",
                              status_code=202, reason="admin run now")
                run_synthetic_checks.delay(force=True)
        except Exception:
            self.message_user(request, _("The checks could not be queued."), level="error")
        else:
            self.message_user(request, _("The synthetic checks were queued. Refresh this list in a minute."))
        return HttpResponseRedirect(reverse("admin:monitoring_syntheticcheckresult_changelist"))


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
