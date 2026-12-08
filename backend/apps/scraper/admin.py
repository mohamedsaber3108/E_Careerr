"""Admin configuration for the Scraper app (§8/§10/§29 of the production-scale directive; admin-cp jobs task)."""
from django.contrib import admin
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin
from unfold.decorators import display

from apps.scraper.models import ScraperDeadLetter, ScraperRun, SourceCredential, SourceProposal

from . import admin_pages


def _source_link(source):
    try:
        url = reverse("admin:jobs_source_change", args=[source.pk])
    except NoReverseMatch:
        return source.slug
    return format_html('<a href="{}">{}</a>', url, source.slug)


@admin.register(ScraperRun)
class ScraperRunAdmin(ModelAdmin):
    """Read-only run history + Direct-Apply resolution metrics per run.

    Answers the directive's two explicit questions directly in admin:
      "Which source produces the most jobs?"               -> sort by fetched
      "Which source produces the most VERIFIED DIRECT APPLY jobs?"
                                                             -> sort by direct_apply_verified
    """
    list_display = [
        "source_link", "provider", "strategy_tier", "started_at",
        "fetched", "created", "direct_apply_candidates",
        "direct_apply_verified", "resolution_rate_display",
        "indexed", "degraded_badge",
    ]
    list_filter = ["provider", "strategy_tier", "degraded", "zero_yield_anomaly"]
    search_fields = ["source__slug", "source__name"]
    ordering = ["-started_at"]
    readonly_fields = [f.name for f in ScraperRun._meta.fields] + ["resolution_rate_display"]
    autocomplete_fields = ["source"]

    def has_add_permission(self, request):
        # ScraperRun rows are produced only by the real ingestion pipeline
        # (orchestrator._process_jobs via ScraperRun.record) - never
        # hand-created in admin, to keep this an honest run history.
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @display(description=_("Source"), ordering="source__name")
    def source_link(self, obj):
        return _source_link(obj.source)

    @display(description=_("Direct-Apply Rate"))
    def resolution_rate_display(self, obj):
        return f"{obj.direct_apply_resolution_rate:.0%}"

    @display(description=_("Health"), label={"True": "danger"})
    def degraded_badge(self, obj):
        return "DEGRADED" if obj.degraded else "OK"


@admin.register(ScraperDeadLetter)
class ScraperDeadLetterAdmin(ModelAdmin):
    """Failed source runs that used up their retries. Retry queues a fresh run (compliance guard applies)."""
    list_display = ["source_link", "short_error", "attempts", "status", "created_at", "resolved_at"]
    list_filter = ["status", "created_at"]
    search_fields = ["source__name", "source__slug", "error"]
    list_select_related = ["source"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]
    readonly_fields = ["uuid", "source", "error", "attempts", "status", "resolved_at", "resolved_note",
                       "created_at", "updated_at"]
    actions = ["retry_selected", "dismiss_selected"]

    def has_add_permission(self, request):
        return False

    @display(description=_("Source"), ordering="source__name")
    def source_link(self, obj):
        return _source_link(obj.source)

    @display(description=_("Error"))
    def short_error(self, obj):
        return (obj.error or "")[:100]

    @admin.action(description=_("Retry selected dead letters (queues a new run)"), permissions=["change"])
    def retry_selected(self, request, queryset):
        return admin_pages.action_redirect(request, "dead_letter_retry", queryset.filter(status="pending"))

    @admin.action(description=_("Dismiss selected dead letters"), permissions=["change"])
    def dismiss_selected(self, request, queryset):
        return admin_pages.action_redirect(request, "dead_letter_dismiss", queryset.filter(status="pending"))


@admin.register(SourceProposal)
class SourceProposalAdmin(ModelAdmin):
    """Employers found by discovery. Never fetched or activated until staff approve (creates a PAUSED source)."""
    list_display = ["name", "domain", "platform", "origin", "region", "seen_count", "status", "created_at"]
    list_filter = ["status", "region", "origin", "platform"]
    search_fields = ["name", "domain", "careers_url", "dedupe_key"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]
    readonly_fields = ["uuid", "dedupe_key", "name", "domain", "careers_url", "platform", "slug", "board_url",
                       "origin", "region", "country", "evidence", "seen_count", "status", "decided_at",
                       "decision_note", "source", "created_at", "updated_at"]
    actions = ["approve_selected", "reject_selected"]

    def has_add_permission(self, request):
        return False

    @admin.action(description=_("Approve selected proposals (creates a paused source)"), permissions=["change"])
    def approve_selected(self, request, queryset):
        return admin_pages.action_redirect(request, "proposal_approve", queryset.filter(status="open"))

    @admin.action(description=_("Reject selected proposals"), permissions=["change"])
    def reject_selected(self, request, queryset):
        return admin_pages.action_redirect(request, "proposal_dismiss", queryset.filter(status="open"))


@admin.register(SourceCredential)
class SourceCredentialAdmin(ModelAdmin):
    """A connector secret per source. The secret value is never shown, exported or audited (core hides the
    `secret` field by name and because it is an encrypted field). It is set through the deployment tooling."""
    list_display = ["source", "has_secret", "created_at", "updated_at"]
    search_fields = ["source__name", "source__slug"]
    list_select_related = ["source"]
    readonly_fields = ["uuid", "source", "has_secret", "created_at", "updated_at"]

    def has_add_permission(self, request):
        return False

    @display(description=_("Secret stored"), boolean=True)
    def has_secret(self, obj):
        return bool(obj.secret)


admin_pages  # noqa: B018 - importing the module registers the pages and routes
