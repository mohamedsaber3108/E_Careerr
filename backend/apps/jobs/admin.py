"""
Admin configuration for the Jobs app using django-unfold (admin-cp jobs task, master spec 13.2).

Sensitive writes (enable/disable/run a source, resolve a company conflict, approve a claim, publish/archive/scam a
job) go through the reason form in apps/scraper/admin_pages.py, which calls the same code the old console used.
"""
from django import forms
from django.contrib import admin
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.filters.admin import RangeDateFilter, RangeDateTimeFilter
from unfold.decorators import display
from import_export.admin import ImportExportModelAdmin

from apps.jobs.models import (
    ApplyClick, BusinessContact, Company, CompanyAlias, CompanyClaim, CompanyEnrichment, CompanyIdentityConflict,
    CompanyResolutionIdentity, Job, JobAISummary, JobAlsoOnSource, JobTag, Source, Tag,
)
from apps.core.admin_resource_limits import ResourceLimitedAdminMixin
from apps.scraper.admin_pages import action_redirect


def company_link_html(company):
    """Link to a company's admin page, built with reverse() (never a hard-coded path)."""
    try:
        url = reverse("admin:jobs_company_change", args=[company.pk])
    except NoReverseMatch:
        return company.name
    return format_html('<a href="{}">{}</a>', url, company.name)


class CompanyAliasForm(forms.ModelForm):
    """Stores the alias normalized, exactly like the console API (name key or bare lowercase host)."""

    class Meta:
        model = CompanyAlias
        fields = ["company", "kind", "value", "note"]

    def clean(self):
        from apps.jobs.company_resolution import normalize_domain, normalize_name_key

        data = super().clean()
        kind, raw = data.get("kind"), data.get("value") or ""
        value = normalize_domain(raw) if kind == "domain" else normalize_name_key(raw) if kind == "name" else ""
        if not value:
            raise forms.ValidationError(_("Choose a kind (name or domain) and a value."))
        data["value"] = value
        exists = CompanyAlias.objects.filter(kind=kind, value=value)
        if self.instance.pk:
            exists = exists.exclude(pk=self.instance.pk)
        if exists.exists():
            raise forms.ValidationError(_("This alias already exists."))
        return data


class JobTagInline(TabularInline):
    model = JobTag
    extra = 1
    autocomplete_fields = ["tag"]


class CompanyAliasInline(TabularInline):
    model = CompanyAlias
    form = CompanyAliasForm
    extra = 0
    fields = ["kind", "value", "note"]


@admin.register(Company)
class CompanyAdmin(ResourceLimitedAdminMixin, ModelAdmin):
    """
    Enhanced Company admin with unfold styling. A role assignment limited to companies sees only those rows.
    """
    resource_kind = "companies"
    list_display = ["name", "industry", "is_active", "is_verified", "job_count", "created_at", "company_360"]

    @admin.display(description="360")
    def company_360(self, obj):
        from django.urls import reverse
        from django.utils.html import format_html

        return format_html("<a href=\"{}\">360</a>", reverse("admin:company_360", args=[obj.pk]))
    list_filter = ["industry", "is_active", "is_verified"]
    search_fields = ["name", "slug", "website", "domain"]
    ordering = ["name"]
    readonly_fields = ["uuid", "created_at", "updated_at", "merged_into"]
    prepopulated_fields = {"slug": ("name",)}
    inlines = [CompanyAliasInline]

    @display(description=_("Active Jobs"))
    def job_count(self, obj):
        return obj.jobs.filter(status='active').count()


@admin.register(CompanyAlias)
class CompanyAliasAdmin(ModelAdmin):
    form = CompanyAliasForm
    list_display = ["kind", "value", "company", "note", "created_at"]
    list_filter = ["kind"]
    search_fields = ["value", "company__name", "note"]
    list_select_related = ["company"]
    autocomplete_fields = ["company"]
    readonly_fields = ["uuid", "created_at", "updated_at"]


@admin.register(CompanyIdentityConflict)
class CompanyIdentityConflictAdmin(ModelAdmin):
    """Two company rows that look like one employer. Resolve with a reason; no company row is ever deleted."""
    list_display = ["company_link", "other_company_link", "platform", "tenant_slug", "reason", "status",
                    "created_at"]
    list_filter = ["status", "platform"]
    search_fields = ["company__name", "other_company__name", "tenant_slug", "reason"]
    list_select_related = ["company", "other_company"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]
    readonly_fields = ["uuid", "company", "other_company", "platform", "tenant_slug", "reason", "evidence",
                       "status", "resolved_at", "resolved_note", "created_at", "updated_at"]
    actions = ["link_conflicts", "reassign_conflicts", "dismiss_conflicts", "unlink_conflicts"]

    def has_add_permission(self, request):
        return False

    @display(description=_("Kept company"), ordering="company__name")
    def company_link(self, obj):
        return company_link_html(obj.company)

    @display(description=_("Rival company"), ordering="other_company__name")
    def other_company_link(self, obj):
        return company_link_html(obj.other_company)

    @admin.action(description=_("Link: merge the rival into the kept company (jobs and aliases move)"),
                  permissions=["change"])
    def link_conflicts(self, request, queryset):
        return action_redirect(request, "conflict_link", queryset.filter(status="open"))

    @admin.action(description=_("Reassign the ATS tenant to the rival company"), permissions=["change"])
    def reassign_conflicts(self, request, queryset):
        return action_redirect(request, "conflict_reassign", queryset.filter(status="open"))

    @admin.action(description=_("Dismiss (no change)"), permissions=["change"])
    def dismiss_conflicts(self, request, queryset):
        return action_redirect(request, "conflict_dismiss", queryset.filter(status="open"))

    @admin.action(description=_("Undo a link"), permissions=["change"])
    def unlink_conflicts(self, request, queryset):
        return action_redirect(request, "conflict_unlink", queryset.filter(status="linked"))


@admin.register(CompanyResolutionIdentity)
class CompanyResolutionIdentityAdmin(ModelAdmin):
    """
    Read-mostly admin for inspecting Company Resolution Service evidence:
    which (ATS platform, tenant slug) pairs resolved to which canonical
    Company, how (identity/domain/slug/created), and with what confidence.
    Useful for auditing before a future Company Claim decision.
    """
    list_display = ["platform", "tenant_slug", "company_link", "matched_by",
                     "confidence", "created_at"]
    list_filter = ["platform", "matched_by"]
    search_fields = ["tenant_slug", "company__name", "company__slug", "domain"]
    ordering = ["-created_at"]
    readonly_fields = ["uuid", "created_at", "updated_at", "evidence"]
    autocomplete_fields = ["company", "source"]

    @display(description=_("Company"), ordering="company__name")
    def company_link(self, obj):
        return company_link_html(obj.company)


@admin.register(CompanyClaim)
class CompanyClaimAdmin(ModelAdmin):
    """
    Admin review queue for Company Claims (Task #12). Approve, reject and revoke ask for a reason and go through
    CompanyClaimService, so the EmployerProfile/EmployerTeamMember side effects happen consistently. The status
    is never changed by a bulk `.update()`.
    """
    list_display = [
        "claimant_email", "company_link", "status_badge", "evidence_type",
        "confidence", "is_free_mail_domain", "created_at",
    ]
    list_filter = ["status", "evidence_type", "is_free_mail_domain"]
    search_fields = ["claimant__email", "company__name", "company__slug", "claimant_email_domain"]
    list_select_related = ["company", "claimant"]
    ordering = ["-created_at"]
    readonly_fields = [
        "uuid", "created_at", "updated_at", "evidence", "confidence", "status",
        "claimant_email_domain", "is_free_mail_domain", "dns_challenge_token",
        "dns_verified_at", "reviewed_by", "reviewed_at", "review_note",
    ]
    autocomplete_fields = ["company", "claimant"]
    actions = ["approve_claims", "reject_claims", "revoke_claims"]

    @display(description=_("Claimant"), ordering="claimant__email")
    def claimant_email(self, obj):
        return obj.claimant.email

    @display(description=_("Company"), ordering="company__name")
    def company_link(self, obj):
        return company_link_html(obj.company)

    @display(
        description=_("Status"),
        label={
            "pending": "gray",
            "verification_required": "warning",
            "under_review": "blue",
            "approved": "success",
            "rejected": "danger",
            "revoked": "danger",
        },
    )
    def status_badge(self, obj):
        return obj.get_status_display()

    @admin.action(description=_("Approve selected claims"), permissions=["change"])
    def approve_claims(self, request, queryset):
        return action_redirect(request, "claim_approve", queryset.exclude(status=CompanyClaim.STATUS_APPROVED))

    @admin.action(description=_("Reject selected claims"), permissions=["change"])
    def reject_claims(self, request, queryset):
        return action_redirect(request, "claim_reject", queryset.exclude(
            status__in=[CompanyClaim.STATUS_APPROVED, CompanyClaim.STATUS_REJECTED]))

    @admin.action(description=_("Revoke selected (approved) claims"), permissions=["change"])
    def revoke_claims(self, request, queryset):
        return action_redirect(request, "claim_revoke", queryset.filter(status=CompanyClaim.STATUS_APPROVED))


@admin.register(CompanyEnrichment)
class CompanyEnrichmentAdmin(ModelAdmin):
    """
    Read-mostly admin for inspecting Company Discovery Engine evidence
    (Task #13) - every enrichment attempt, applied or not, with its
    confidence and (for conflicts) the existing value it disagreed with.
    Mirrors CompanyResolutionIdentityAdmin's read-mostly, company_link
    pattern.
    """
    list_display = ["company_link", "field_name", "value", "method",
                     "confidence", "applied", "conflict", "created_at"]
    list_filter = ["field_name", "method", "applied", "conflict"]
    search_fields = ["company__name", "company__slug", "value"]
    ordering = ["-created_at"]
    readonly_fields = ["uuid", "created_at", "updated_at", "evidence"]
    autocomplete_fields = ["company"]

    @display(description=_("Company"), ordering="company__name")
    def company_link(self, obj):
        return company_link_html(obj.company)


@admin.register(BusinessContact)
class BusinessContactAdmin(ModelAdmin):
    """
    Admin for Business Contacts (Task #14) - public, role-based addresses
    only. The suppress/unsuppress actions are the operator-facing surface
    for Outreach's (Task #15) compliance gate.
    """
    list_display = ["company_link", "email", "role_prefix", "source",
                     "confidence", "verified", "is_do_not_contact", "created_at"]
    list_filter = ["source", "verified", "is_do_not_contact", "role_prefix"]
    search_fields = ["email", "company__name", "company__slug"]
    ordering = ["company__name", "role_prefix"]
    readonly_fields = ["uuid", "created_at", "updated_at", "evidence"]
    autocomplete_fields = ["company"]
    actions = ["suppress_contacts", "mark_verified"]

    @display(description=_("Company"), ordering="company__name")
    def company_link(self, obj):
        return company_link_html(obj.company)

    @admin.action(description=_("Suppress selected contacts (do-not-contact)"))
    def suppress_contacts(self, request, queryset):
        from apps.jobs.business_contact import business_contact_service
        count = 0
        for contact in queryset.exclude(is_do_not_contact=True):
            business_contact_service.suppress(contact, reason="Suppressed via admin bulk action")
            count += 1
        self.message_user(request, _("%(n)s contact(s) suppressed.") % {"n": count}, "warning")

    @admin.action(description=_("Mark selected contacts as verified"))
    def mark_verified(self, request, queryset):
        from django.utils import timezone
        count = queryset.filter(verified=False).update(verified=True, verified_at=timezone.now())
        self.message_user(request, _("%(n)s contact(s) marked verified.") % {"n": count})


class CsvListField(forms.Field):
    """A list of short words typed as `a, b, c` (stored as a JSON list). Empty = no filter."""

    widget = forms.TextInput

    def prepare_value(self, value):
        return ", ".join(value) if isinstance(value, (list, tuple)) else (value or "")

    def to_python(self, value):
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        items = [x.strip() for x in str(value or "").replace("\n", ",").split(",")]
        items = [x for x in items if x]
        if len(items) > 50 or any(len(x) > 80 for x in items):
            raise forms.ValidationError(_("At most 50 entries of 80 characters each."))
        return items


class SourceForm(forms.ModelForm):
    """Per-source filters and run limits (M13.2b): categories, locations, languages as comma lists."""

    categories = CsvListField(required=False, label=_("Allowed categories"), help_text=_("Comma separated. Empty means all."))
    locations = CsvListField(required=False, label=_("Allowed locations"), help_text=_("Comma separated. Empty means all."))
    languages = CsvListField(required=False, label=_("Allowed languages"), help_text=_("Comma separated. Empty means all."))

    class Meta:
        model = Source
        fields = "__all__"


@admin.register(Source)
class SourceAdmin(ResourceLimitedAdminMixin, ModelAdmin):
    """
    Source registry. Enable/disable/archive/run/test are actions with a reason (apps/scraper/admin_pages.py).
    `is_active` is read-only here so a source cannot be switched on without the compliance check
    (apps.scraper.compliance.assert_can_activate); a source created in this form starts paused.
    A role assignment limited to sources sees only those rows.
    """
    resource_kind = "sources"
    list_display = [
        "name", "type", "ats_platform", "lifecycle_state", "is_active",
        "job_count", "jobs_found_last_run", "historical_average_jobs",
        "consecutive_zero_yield_runs", "error_count", "last_success_at", "created_at",
    ]
    list_filter = ["type", "source_kind", "ats_platform", "lifecycle_state", "is_active",
                   "adaptive_allowed", "terms_review_status", "legal_review_status"]
    search_fields = ["name", "slug", "url", "country", "region"]
    ordering = ["name"]
    readonly_fields = [
        "uuid", "created_at", "updated_at", "is_active", "archived_at",
        "jobs_found_last_run", "jobs_added_last_run", "last_run_at",
        "last_run_status", "error_count", "last_error",
        "last_success_at", "last_failure_at", "last_nonzero_at",
        "historical_average_jobs", "consecutive_zero_yield_runs",
        "lifecycle_state", "migration_history", "last_discovery_at",
        "robots_checked_at", "robots_allowed", "migrated_to",
    ]
    prepopulated_fields = {"slug": ("name",)}
    form = SourceForm
    actions = ["enable_sources", "disable_sources", "run_sources_now", "backfill_sources", "test_sources",
               "archive_sources"]

    @display(description=_("Active Jobs"))
    def job_count(self, obj):
        return obj.jobs.filter(status='active').count()

    def save_model(self, request, obj, form, change):
        if not change:
            obj.is_active = False  # activation only through Enable (compliance check)
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False  # archive instead: jobs and run history keep pointing at the source

    @admin.action(description=_("Enable selected sources (compliance check)"), permissions=["change"])
    def enable_sources(self, request, queryset):
        return action_redirect(request, "source_enable", queryset)

    @admin.action(description=_("Disable selected sources"), permissions=["change"])
    def disable_sources(self, request, queryset):
        return action_redirect(request, "source_disable", queryset)

    @admin.action(description=_("Run selected sources now"), permissions=["change"])
    def run_sources_now(self, request, queryset):
        return action_redirect(request, "source_run_now", queryset)

    @admin.action(description=_("Backfill selected sources (date range, step-up)"), permissions=["change"])
    def backfill_sources(self, request, queryset):
        return action_redirect(request, "source_backfill", queryset)

    @admin.action(description=_("Test selected sources (dry run)"), permissions=["change"])
    def test_sources(self, request, queryset):
        return action_redirect(request, "source_test", queryset)

    @admin.action(description=_("Archive selected sources"), permissions=["change"])
    def archive_sources(self, request, queryset):
        return action_redirect(request, "source_archive", queryset)


@admin.register(Tag)
class TagAdmin(ModelAdmin):
    """
    Enhanced Tag admin with unfold styling.
    """
    list_display = ["name", "category", "job_count", "created_at"]
    list_filter = ["category"]
    search_fields = ["name", "slug"]
    ordering = ["name"]
    readonly_fields = ["uuid", "created_at", "updated_at"]
    prepopulated_fields = {"slug": ("name",)}

    @display(description=_("Jobs"))
    def job_count(self, obj):
        return obj.jobs.count()


@admin.register(JobTag)
class JobTagAdmin(ModelAdmin):
    list_display = ["job", "tag"]
    list_filter = ["tag__category"]
    search_fields = ["job__title", "tag__name"]
    list_select_related = ["job", "tag"]
    autocomplete_fields = ["job", "tag"]


@admin.register(JobAlsoOnSource)
class JobAlsoOnSourceAdmin(ModelAdmin):
    """Which other sources list the same job. Written by the dedupe step; read-only here."""
    list_display = ["job", "source"]
    search_fields = ["job__title", "source__name"]
    list_select_related = ["job", "source"]
    readonly_fields = ["job", "source"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(JobAISummary)
class JobAISummaryAdmin(ModelAdmin):
    """AI-generated summary of a job. Machine text: read-only, always labelled as AI. The job description stays the
    source of truth."""
    list_display = ["job", "language", "ai_label", "model_id", "generated_at"]
    list_filter = ["language", "model_id"]
    search_fields = ["job__title", "summary"]
    list_select_related = ["job"]
    readonly_fields = ["job", "language", "ai_label", "summary", "model_id", "generated_at"]
    fields = ["job", "language", "ai_label", "summary", "model_id", "generated_at"]

    @display(description=_("Origin"))
    def ai_label(self, obj):
        return _("AI summary")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ApplyClick)
class ApplyClickAdmin(ModelAdmin):
    """Apply clicks (read-only record of who clicked Apply on which job)."""
    list_display = ["user", "job", "channel", "outcome", "clicked_at", "followup_sent_at"]
    list_filter = ["channel", "outcome", ("clicked_at", RangeDateTimeFilter)]
    search_fields = ["user__email", "job__title"]
    list_select_related = ["user", "job"]
    date_hierarchy = "clicked_at"
    readonly_fields = ["user", "job", "channel", "outcome", "clicked_at", "followup_sent_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Job)
class JobAdmin(ImportExportModelAdmin, ModelAdmin):
    """
    Job records with their quality state. The direct-apply fields are read-only: they are set and checked by the
    verification pipeline only, never typed by hand.
    """
    list_display = [
        "title", "company_link", "location_type_badge", "industry",
        "experience_level", "status_badge", "quality_state", "apply_verified", "view_count", "posted_at",
    ]
    list_filter = [
        "status", "quality_state", "apply_url_verified", "location_type", "industry", "experience_level",
        ("posted_at", RangeDateFilter), ("scraped_at", RangeDateTimeFilter),
        ("last_verified_at", RangeDateTimeFilter),
    ]
    search_fields = ["title", "slug", "description", "company__name", "location"]
    list_select_related = ["company", "source"]
    date_hierarchy = "posted_at"
    ordering = ["-posted_at", "-created_at"]
    readonly_fields = [
        "uuid", "view_count", "click_count", "created_at", "updated_at",
        # direct-apply integrity (spec 02): pipeline-owned
        "direct_apply_url", "apply_url_verified", "apply_url_checked_at", "apply_url_status_code",
        "source_raw_url", "quality_state", "last_verified_at", "is_expired", "expired_reason",
        "legitimacy_score", "legitimacy_flags", "scraped_at", "expires_at",
    ]
    prepopulated_fields = {"slug": ("title",)}
    autocomplete_fields = ["company", "source"]
    inlines = [JobTagInline]
    actions = ["publish_jobs", "archive_jobs", "mark_as_scam"]

    fieldsets = (
        (_("Job Info"), {
            "fields": ("title", "slug", "company", "source", "status")
        }),
        (_("Location & Type"), {
            "fields": ("location", "location_type", "industry", "experience_level")
        }),
        (_("Description"), {
            "fields": ("description",)
        }),
        (_("Salary"), {
            "fields": ("salary_min", "salary_max", "salary_currency"),
            "classes": ("collapse",)
        }),
        (_("Source"), {
            "fields": ("source_url", "posted_at", "deadline")
        }),
        (_("Direct apply (read-only)"), {
            "fields": ("direct_apply_url", "apply_url_verified", "apply_url_checked_at", "apply_url_status_code",
                       "source_raw_url")
        }),
        (_("Quality (read-only)"), {
            "fields": ("quality_state", "last_verified_at", "is_expired", "expired_reason", "legitimacy_score",
                       "legitimacy_flags", "scraped_at", "expires_at"),
            "classes": ("collapse",)
        }),
        (_("Metrics"), {
            "fields": ("view_count", "click_count"),
            "classes": ("collapse",)
        }),
        (_("Meta"), {
            "fields": ("uuid", "created_at", "updated_at"),
            "classes": ("collapse",)
        }),
    )

    @display(description=_("Company"), ordering="company__name")
    def company_link(self, obj):
        return company_link_html(obj.company)

    @display(description=_("Direct link verified"), boolean=True, ordering="apply_url_verified")
    def apply_verified(self, obj):
        return obj.apply_url_verified

    @display(
        description=_("Location"),
        label={
            "remote": "success",
            "onsite": "blue",
            "hybrid": "purple",
        }
    )
    def location_type_badge(self, obj):
        return obj.get_location_type_display()

    @display(
        description=_("Status"),
        label={
            "active": "success",
            "pending": "warning",
            "archived": "gray",
        }
    )
    def status_badge(self, obj):
        return obj.get_status_display()

    @admin.action(description=_("Publish selected jobs"), permissions=["change"])
    def publish_jobs(self, request, queryset):
        return action_redirect(request, "job_publish", queryset)

    @admin.action(description=_("Archive selected jobs"), permissions=["change"])
    def archive_jobs(self, request, queryset):
        return action_redirect(request, "job_archive", queryset)

    @admin.action(description=_("Mark as scam"), permissions=["change"])
    def mark_as_scam(self, request, queryset):
        return action_redirect(request, "job_scam", queryset)
