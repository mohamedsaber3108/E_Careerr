"""
Legal and privacy operations in the Django admin (master spec 21.4).

Every change of state goes through apps/legal/services.py, so the rules are the same as the old console:
* Privacy requests move open -> in review -> completed or rejected with `transition_privacy_request`
  (each step writes a PrivacyRequestEvent). A deletion request cannot be completed while the person is under an
  active legal hold. Completing or rejecting needs a written reason.
* Legal holds are created in the add form and released with an action. They are never deleted.
* Policy versions go draft -> in review -> approved -> active. Only a draft can be edited. Approving and activating
  need the publish role (content.publish); activating runs `services.activate_version`, which blocks a version with
  an unresolved legal-review marker, an unsupported locale or empty text, and retires the version it replaces.
"""
from datetime import timedelta

from django.contrib import admin, messages
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline
from unfold.contrib.filters.admin import RangeDateTimeFilter

from apps.accounts.admin_people import ReasonActionForm, RoleInlineMixin, action_reason

from . import services
from .models import (
    PolicyDocument, PolicyVersion, PolicyAcceptance, ConsentPurpose, ConsentRecord,
    MarketingPreference, CookieCategory, CookieConsent, PrivacyRequest, PrivacyRequestEvent,
    DataExportJob, DeletionJob, RetentionPolicy, LegalHold, ProcessorRecord,
    DataTransferRecord, JurisdictionPolicyProfile, IncidentReport, AIProcessingDisclosure,
    LegalEntityConfig,
)


def _audit(request, action, target, reason="", before=None, after=None):
    from apps.core.audit import record_strict

    record_strict(request=request, action=action, target=target, result="allowed", status_code=200,
                  reason=(reason or "Django admin")[:500], before=before, after=after)


class ReadOnlyMixin:
    """No add, change or delete: the row is a record, or it changes only through an action."""

    def has_add_permission(self, request, *args):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PolicyDocument)
class PolicyDocumentAdmin(ModelAdmin):
    list_display = ("title", "slug", "doc_type", "is_active", "version_count")
    list_filter = ("doc_type", "is_active")
    search_fields = ("title", "slug")
    ordering = ("title",)

    @admin.display(description=_("Versions"))
    def version_count(self, obj):
        return obj.versions.count()


@admin.register(PolicyVersion)
class PolicyVersionAdmin(ModelAdmin):
    """Policy text by version. Content is frozen once the version leaves draft; use the actions to move it on."""

    action_form = ReasonActionForm
    list_display = ("document", "version_label", "locale", "jurisdiction", "status", "material_change",
                    "is_machine_translated", "effective_at")
    list_filter = ("status", "locale", "jurisdiction", "material_change", "is_machine_translated", "document")
    list_select_related = ("document", "created_by", "approved_by")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    search_fields = ("document__slug", "document__title", "version_label")
    readonly_fields = ("status", "created_by", "approved_by", "retired_at")
    actions = ["submit_for_review", "approve_versions", "activate_versions"]

    FROZEN = ("document", "version_label", "locale", "jurisdiction", "content_markdown", "summary_of_changes",
              "material_change", "is_machine_translated", "effective_at")

    def get_readonly_fields(self, request, obj=None):
        base = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.status != PolicyVersion.Status.DRAFT:
            base += [f for f in self.FROZEN if f not in base]
        return base

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.status != PolicyVersion.Status.DRAFT:
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.status = PolicyVersion.Status.DRAFT
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def _move(self, request, queryset, *, allowed_from, to, action, publish=False):
        from apps.core.admin_upgrade import _role_ok

        if publish and not _role_ok(request, "content.publish"):
            self.message_user(request, _("Approving or activating a policy needs the publish role."),
                              level=messages.ERROR)
            return
        done = 0
        for v in queryset.select_related("document"):
            label = f"{v.document.slug} v{v.version_label} ({v.locale})"
            if v.status not in allowed_from:
                self.message_user(request, _("%(v)s: it is %(s)s, so this step does not apply.")
                                  % {"v": label, "s": v.get_status_display()}, level=messages.WARNING)
                continue
            try:
                with transaction.atomic():
                    before = {"status": v.status}
                    if to == PolicyVersion.Status.ACTIVE:
                        v = services.activate_version(version=v, approver=request.user)
                    else:
                        if to == PolicyVersion.Status.IN_REVIEW and not (v.content_markdown or "").strip():
                            raise ValueError("content_markdown is empty.")
                        v.status = to
                        if to == PolicyVersion.Status.APPROVED:
                            v.approved_by = request.user
                        v.save()
                    _audit(request, action, f"legal.PolicyVersion:{v.pk}", before=before, after={"status": v.status})
            except ValueError as exc:  # includes services.ActivationBlocked
                self.message_user(request, f"{label}: {exc}", level=messages.ERROR)
                continue
            done += 1
        self.message_user(request, _("%(n)d version(s) moved on.") % {"n": done})

    @admin.action(description=_("Submit for review"), permissions=["change"])
    def submit_for_review(self, request, queryset):
        self._move(request, queryset, allowed_from=(PolicyVersion.Status.DRAFT,),
                   to=PolicyVersion.Status.IN_REVIEW, action="legal.policy_version.submit")

    @admin.action(description=_("Approve"), permissions=["change"])
    def approve_versions(self, request, queryset):
        self._move(request, queryset, allowed_from=(PolicyVersion.Status.IN_REVIEW,),
                   to=PolicyVersion.Status.APPROVED, action="legal.policy_version.approve", publish=True)

    @admin.action(description=_("Activate (retires the version it replaces)"), permissions=["change"])
    def activate_versions(self, request, queryset):
        self._move(request, queryset, allowed_from=(PolicyVersion.Status.APPROVED, PolicyVersion.Status.SCHEDULED),
                   to=PolicyVersion.Status.ACTIVE, action="legal.policy_version.activate", publish=True)


@admin.register(PolicyAcceptance)
class PolicyAcceptanceAdmin(ModelAdmin):
    list_display = ("user", "policy_version", "method", "accepted_at")
    list_filter = ("method", "accepted_at", "policy_version__document")
    list_select_related = ("user", "policy_version", "policy_version__document")
    date_hierarchy = "accepted_at"
    ordering = ("-accepted_at",)
    search_fields = ("user__email",)
    readonly_fields = ("user", "policy_version", "method", "accepted_at", "ip_address", "user_agent")


@admin.register(ConsentPurpose)
class ConsentPurposeAdmin(ModelAdmin):
    list_display = ("label", "key", "category", "is_required", "is_active")
    list_filter = ("category", "is_required", "is_active")
    search_fields = ("label", "key")
    ordering = ("category", "label")


@admin.register(ConsentRecord)
class ConsentRecordAdmin(ModelAdmin):
    list_display = ("user", "purpose", "status", "method", "created_at")
    list_filter = ("status", "purpose", "method", "created_at")
    list_select_related = ("user", "purpose")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    search_fields = ("user__email",)
    readonly_fields = ("user", "purpose", "status", "method", "ip_address", "created_at")


@admin.register(MarketingPreference)
class MarketingPreferenceAdmin(ReadOnlyMixin, ModelAdmin):
    """A person's own opt-in choices. Staff can read them but not change them."""

    list_display = ("user", "email_marketing_opt_in", "sms_marketing_opt_in", "unsubscribed_at")
    list_filter = ("email_marketing_opt_in", "sms_marketing_opt_in", "unsubscribed_at")
    list_select_related = ("user",)
    date_hierarchy = "updated_at"
    ordering = ("-updated_at",)
    search_fields = ("user__email",)


@admin.register(CookieCategory)
class CookieCategoryAdmin(ModelAdmin):
    list_display = ("label", "key", "is_essential", "is_active")
    list_filter = ("is_essential", "is_active")
    search_fields = ("label", "key")
    ordering = ("key",)


@admin.register(CookieConsent)
class CookieConsentAdmin(ModelAdmin):
    list_display = ("user", "session_key", "action", "created_at")
    list_filter = ("action", "created_at")
    list_select_related = ("user",)
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    search_fields = ("user__email", "session_key")
    readonly_fields = ("user", "session_key", "policy_version", "action", "categories",
                       "ip_address", "created_at")


class PrivacyRequestEventInline(RoleInlineMixin, TabularInline):
    """The history of a request, oldest first. Nobody edits it."""

    model = PrivacyRequestEvent
    can_edit = False
    view_code = "support.tickets"
    manage_code = "support.tickets"
    extra = 0
    fields = ("created_at", "actor", "event_type", "note")
    readonly_fields = fields
    ordering = ("created_at",)


class OverdueFilter(admin.SimpleListFilter):
    title = _("deadline")
    parameter_name = "due"

    def lookups(self, request, model_admin):
        return [("overdue", _("Overdue")), ("week", _("Due within 7 days"))]

    def queryset(self, request, queryset):
        now = timezone.now()
        open_states = (PrivacyRequest.Status.OPEN, PrivacyRequest.Status.IN_REVIEW,
                       PrivacyRequest.Status.ACTION_REQUIRED)
        if self.value() == "overdue":
            return queryset.filter(status__in=open_states, due_at__lt=now)
        if self.value() == "week":
            return queryset.filter(status__in=open_states, due_at__gte=now,
                                   due_at__lt=now + timedelta(days=7))
        return queryset


@admin.register(PrivacyRequest)
class PrivacyRequestAdmin(ModelAdmin):
    """Data-subject requests. State changes only through the three actions, each recorded as an event."""

    action_form = ReasonActionForm
    list_display = ("user", "request_type", "status", "jurisdiction", "due_at", "created_at")
    list_filter = ("status", "request_type", "jurisdiction", OverdueFilter, ("created_at", RangeDateTimeFilter))
    list_select_related = ("user", "resolved_by")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    search_fields = ("user__email", "details")
    readonly_fields = ("user", "request_type", "status", "jurisdiction", "details", "resolution_note",
                       "resolved_by", "resolved_at", "due_at", "ip_address", "created_at", "updated_at")
    inlines = [PrivacyRequestEventInline]
    actions = ["start_review", "complete_requests", "reject_requests"]

    def has_add_permission(self, request):
        return False  # requests come from the person through the privacy centre

    def has_delete_permission(self, request, obj=None):
        return False  # a request is a legal record

    def _step(self, request, queryset, *, allowed_from, to, require_reason):
        reason = action_reason(self, request, required=require_reason)
        if reason is None:
            return
        done = 0
        for req in queryset.select_related("user"):
            if req.status not in allowed_from:
                self.message_user(request, _("%(u)s: it is %(s)s, so this step does not apply.")
                                  % {"u": req.user.email, "s": req.get_status_display()}, level=messages.WARNING)
                continue
            if (to == PrivacyRequest.Status.COMPLETED and req.request_type == PrivacyRequest.RequestType.DELETE
                    and LegalHold.objects.filter(user=req.user, released_at__isnull=True).exists()):
                self.message_user(request, _("%(u)s: the account is under an active legal hold, so the deletion "
                                             "cannot be completed.") % {"u": req.user.email}, level=messages.ERROR)
                continue
            with transaction.atomic():
                before = {"status": req.status}
                services.transition_privacy_request(request=req, new_status=to, actor=request.user, note=reason)
                _audit(request, f"legal.privacy_request.{to}", f"legal.PrivacyRequest:{req.pk}", reason=reason,
                       before=before, after={"status": to})
            done += 1
        self.message_user(request, _("%(n)d request(s) updated.") % {"n": done})

    @admin.action(description=_("Start review"), permissions=["change"])
    def start_review(self, request, queryset):
        self._step(request, queryset,
                   allowed_from=(PrivacyRequest.Status.OPEN, PrivacyRequest.Status.ACTION_REQUIRED),
                   to=PrivacyRequest.Status.IN_REVIEW, require_reason=False)

    @admin.action(description=_("Complete (reason required)"), permissions=["change"])
    def complete_requests(self, request, queryset):
        self._step(request, queryset, allowed_from=(PrivacyRequest.Status.IN_REVIEW,),
                   to=PrivacyRequest.Status.COMPLETED, require_reason=True)

    @admin.action(description=_("Reject (reason required)"), permissions=["change"])
    def reject_requests(self, request, queryset):
        self._step(request, queryset,
                   allowed_from=(PrivacyRequest.Status.OPEN, PrivacyRequest.Status.IN_REVIEW,
                                 PrivacyRequest.Status.ACTION_REQUIRED),
                   to=PrivacyRequest.Status.REJECTED, require_reason=True)


@admin.register(DataExportJob)
class DataExportJobAdmin(ReadOnlyMixin, ModelAdmin):
    list_display = ("privacy_request", "status", "created_at", "completed_at", "expires_at")
    list_filter = ("status", "created_at")
    list_select_related = ("privacy_request", "privacy_request__user")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    search_fields = ("privacy_request__user__email",)


@admin.register(DeletionJob)
class DeletionJobAdmin(ReadOnlyMixin, ModelAdmin):
    list_display = ("privacy_request", "status", "scheduled_for", "executed_at")
    list_filter = ("status", "scheduled_for")
    list_select_related = ("privacy_request", "privacy_request__user")
    date_hierarchy = "scheduled_for"
    ordering = ("-scheduled_for",)
    search_fields = ("privacy_request__user__email",)


@admin.register(RetentionPolicy)
class RetentionPolicyAdmin(ModelAdmin):
    list_display = ("data_category", "retention_period_days", "requires_legal_review", "jurisdiction", "reviewed_at")
    list_filter = ("requires_legal_review", "jurisdiction")
    search_fields = ("data_category", "description")
    ordering = ("data_category",)
    readonly_fields = ("reviewed_at",)

    def save_model(self, request, obj, form, change):
        if change and "retention_period_days" in form.changed_data:
            obj.reviewed_at = timezone.now()  # same rule as the old console: a new period counts as reviewed
        super().save_model(request, obj, form, change)


@admin.register(LegalHold)
class LegalHoldAdmin(ModelAdmin):
    """Blocks erasure and retention clean-up for a person. Create in the add form, release with the action."""

    action_form = ReasonActionForm
    list_display = ("reference", "user", "hold_state", "created_by", "created_at", "released_at")
    list_filter = ("created_at", "released_at")
    list_select_related = ("user", "created_by")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    search_fields = ("reference", "user__email", "scope_description")
    readonly_fields = ("created_by", "created_at", "released_at")
    raw_id_fields = ("user",)
    actions = ["release_holds"]

    @admin.display(description=_("State"), boolean=True)
    def hold_state(self, obj):
        return obj.is_active

    def get_readonly_fields(self, request, obj=None):
        base = list(super().get_readonly_fields(request, obj))
        if obj is not None and not obj.is_active:
            base += [f for f in ("reference", "scope_description", "reason", "user") if f not in base]
        return base

    def has_delete_permission(self, request, obj=None):
        return False  # a hold is kept for the record

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description=_("Release hold"), permissions=["change"])
    def release_holds(self, request, queryset):
        reason = action_reason(self, request)
        if reason is None:
            return
        done = 0
        for hold in queryset.filter(released_at__isnull=True):
            with transaction.atomic():
                hold.released_at = timezone.now()
                hold.save(update_fields=["released_at"])
                _audit(request, "legal.hold.release", f"legal.LegalHold:{hold.pk}", reason=reason,
                       before={"released_at": None}, after={"released_at": hold.released_at.isoformat()})
            done += 1
        self.message_user(request, _("%(n)d hold(s) released.") % {"n": done})


@admin.register(ProcessorRecord)
class ProcessorRecordAdmin(ModelAdmin):
    list_display = ("name", "country", "dpa_signed", "is_active", "updated_at")
    list_filter = ("dpa_signed", "is_active", "country")
    date_hierarchy = "updated_at"
    ordering = ("name",)
    search_fields = ("name", "purpose", "country")


@admin.register(DataTransferRecord)
class DataTransferRecordAdmin(ModelAdmin):
    list_display = ("destination_country", "mechanism", "processor", "updated_at")
    list_filter = ("mechanism", "destination_country")
    list_select_related = ("processor",)
    date_hierarchy = "updated_at"
    ordering = ("destination_country",)
    search_fields = ("destination_country", "processor__name", "authorization_reference")


@admin.register(JurisdictionPolicyProfile)
class JurisdictionPolicyProfileAdmin(ModelAdmin):
    list_display = ("jurisdiction", "regulator_name", "law_name", "dsr_sla_days",
                    "breach_notification_hours", "minor_age_threshold", "requires_legal_review")
    list_filter = ("requires_legal_review",)
    search_fields = ("regulator_name", "law_name")
    ordering = ("jurisdiction",)


@admin.register(IncidentReport)
class IncidentReportAdmin(ModelAdmin):
    list_display = ("reference", "severity", "status", "detected_at", "affected_user_count",
                    "regulator_notified_at", "users_notified_at")
    list_filter = ("severity", "status", "detected_at")
    list_select_related = ("created_by",)
    date_hierarchy = "detected_at"
    ordering = ("-detected_at",)
    search_fields = ("reference", "summary")
    readonly_fields = ("created_by", "created_at", "updated_at")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(AIProcessingDisclosure)
class AIProcessingDisclosureAdmin(ModelAdmin):
    list_display = ("feature_label", "feature_key", "makes_final_decision", "is_active", "updated_at")
    list_filter = ("makes_final_decision", "is_active")
    date_hierarchy = "updated_at"
    ordering = ("feature_label",)
    search_fields = ("feature_label", "feature_key", "description")


@admin.register(LegalEntityConfig)
class LegalEntityConfigAdmin(ModelAdmin):
    list_display = ("legal_entity_name", "privacy_contact_email", "dpo_email", "default_refund_window_days",
                    "updated_at")
    search_fields = ("legal_entity_name", "privacy_contact_email")
    readonly_fields = ("updated_by", "updated_at")

    def has_add_permission(self, request):
        # Singleton: only allow adding if none exists yet.
        return not LegalEntityConfig.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
