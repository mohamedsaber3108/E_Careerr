from django import forms
from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin

from .models import ApplyLinkSetting, VerificationResult, BlockedDomain, ApprovedATS


@admin.register(VerificationResult)
class VerificationResultAdmin(ModelAdmin):
    list_display = [
        "job",
        "status",
        "trust_score",
        "ats_platform_detected",
        "domain_trust",
        "url_accessible",
        "is_duplicate",
        "admin_override",
        "verified_at",
    ]
    list_filter = ["status", "ats_platform_detected", "url_accessible", "is_duplicate"]
    search_fields = ["job__title", "job__company__name", "final_url"]
    readonly_fields = [
        "uuid", "created_at", "updated_at", "verified_at",
        "verification_duration_ms", "redirect_chain", "legitimacy_flags",
        "content_hash",
    ]
    ordering = ["-verified_at"]

    fieldsets = (
        ("Status", {
            "fields": ("job", "status", "trust_score", "notes"),
        }),
        ("Stage 1: ATS Fingerprint", {
            "fields": ("ats_platform_detected", "ats_confidence"),
        }),
        ("Stage 2: Redirect Resolution", {
            "fields": ("final_url", "redirect_chain", "redirect_count"),
        }),
        ("Stage 3: Domain Verification", {
            "fields": ("domain_trust", "domain_matches_company", "ssl_valid"),
        }),
        ("Stage 4: Legitimacy", {
            "fields": ("legitimacy_score", "legitimacy_flags"),
        }),
        ("Stage 5: Freshness", {
            "fields": ("url_accessible", "last_verified_at", "consecutive_failures", "http_status_code"),
        }),
        ("Stage 6: Deduplication", {
            "fields": ("is_duplicate", "duplicate_of", "content_hash"),
        }),
        ("Admin Override", {
            "fields": ("admin_override", "override_by", "override_reason", "override_at"),
        }),
        ("Metadata", {
            "fields": ("uuid", "verified_at", "verification_duration_ms", "created_at", "updated_at"),
            "classes": ("collapse",),
        }),
    )


class BlockedDomainForm(forms.ModelForm):
    """Same guard rails as the console API (admin_api_blocklist): a domain or brand wildcard, no public suffix,
    and never an approved or known ATS host."""

    class Meta:
        model = BlockedDomain
        fields = ["domain", "reason"]

    def clean_domain(self):
        from apps.core.admin_api_blocklist import _ENTRY, _ats_conflict
        from apps.verification.models import _normalize_host

        entry = _normalize_host((self.cleaned_data.get("domain") or "").strip().lower())
        if not _ENTRY.match(entry):
            raise forms.ValidationError(_("Enter a domain such as example.com, or a brand such as example.*"))
        if entry.count(".") < 1 or entry in ("co.uk", "com.eg", "com.sa", "co.ae", "gov.eg"):
            raise forms.ValidationError(_("That is a public suffix, not a company domain."))
        hit = _ats_conflict(entry)
        if hit:
            raise forms.ValidationError(_("This would block an approved employer ATS host (%(host)s).") % {"host": hit})
        return entry


@admin.register(BlockedDomain)
class BlockedDomainAdmin(ModelAdmin):
    """Blocked application domains. Rows are never deleted: switch them off with a reason (audit keeps who and why)."""
    form = BlockedDomainForm
    list_display = ['domain', 'reason', 'is_active', 'added_by', 'created_at']
    list_filter = ['is_active', 'created_at']
    search_fields = ['domain', 'reason']
    ordering = ['domain']
    readonly_fields = ["is_active", "added_by", "created_at", "updated_at"]
    actions = ["activate_selected", "deactivate_selected"]

    def get_readonly_fields(self, request, obj=None):
        base = list(super().get_readonly_fields(request, obj))
        return base + (["domain"] if obj is not None and "domain" not in base else [])

    def has_delete_permission(self, request, obj=None):
        return False  # no hard delete: use Deactivate

    def save_model(self, request, obj, form, change):
        from apps.verification.models import clear_blocked_cache

        if not change:
            obj.added_by = request.user
            obj.is_active = True
        super().save_model(request, obj, form, change)
        clear_blocked_cache()

    @admin.action(description=_("Activate selected blocks (with a reason)"), permissions=["change"])
    def activate_selected(self, request, queryset):
        from apps.scraper.admin_pages import action_redirect

        return action_redirect(request, "blocklist_activate", queryset.filter(is_active=False))

    @admin.action(description=_("Deactivate selected blocks (with a reason)"), permissions=["change"])
    def deactivate_selected(self, request, queryset):
        from apps.scraper.admin_pages import action_redirect

        return action_redirect(request, "blocklist_deactivate", queryset.filter(is_active=True))


@admin.register(ApprovedATS)
class ApprovedATSAdmin(ModelAdmin):
    list_display = ['name', 'domain', 'url_pattern', 'is_active', 'added_by', 'created_at']
    list_filter = ['is_active', 'created_at']
    search_fields = ['name', 'domain', 'url_pattern']
    ordering = ['name']


class ApplyLinkSettingForm(forms.ModelForm):
    class Meta:
        model = ApplyLinkSetting
        fields = ["unverified_policy", "resolver_threshold", "require_fresh_check_hours"]

    def clean_resolver_threshold(self):
        value = self.cleaned_data["resolver_threshold"]
        if not 0 < value <= 1:
            raise forms.ValidationError(_("Enter a number above 0 and up to 1."))
        return value


@admin.register(ApplyLinkSetting)
class ApplyLinkSettingAdmin(ModelAdmin):
    """The one row (id 1) that decides what happens to a job without a verified direct-apply link."""
    form = ApplyLinkSettingForm
    list_display = ["unverified_policy", "resolver_threshold", "require_fresh_check_hours", "last_reverify_at",
                    "updated_at"]
    readonly_fields = ["last_reverify_summary", "last_reverify_at", "updated_at", "updated_by"]

    def has_add_permission(self, request, *args):
        return not ApplyLinkSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        from apps.verification import policy

        obj.pk = 1
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
        policy.clear_cache()
