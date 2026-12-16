"""
One place that upgrades every Django admin model (owner order: Django admin is the only admin).

`upgrade_admin_site(admin.site)` runs once from config/urls.py, after every app's admin.py is loaded. For each
registered ModelAdmin it builds a subclass that adds, without touching the app's own admin.py logic:

* the Unfold look (unfold.admin.ModelAdmin base) for classes that do not already use it,
* role checks from apps/core/rbac.py (view and manage codes per model, see `codes_for`),
* read-only mode for records that must never change (`IMMUTABLE`: ledgers, payments, logs, consent, tokens),
* secrets never shown or exported (`is_sensitive`),
* an audit row (apps.core.audit.record_strict) for every add, change, delete, bulk action and export,
* CSV/XLSX export through django-import-export with the Unfold export form.

The sidebar (`sidebar_navigation`) groups every registered model into the eight owner areas. Labels are
English or Arabic by the admin language.
"""
from __future__ import annotations

import logging
from typing import Any

from django.contrib import admin
from django.db import transaction
from django.urls import NoReverseMatch, reverse
from django.utils import translation
from django.utils.functional import lazy

logger = logging.getLogger(__name__)

# ── Areas (sidebar groups) ────────────────────────────────────────────────────
# key, English, Arabic, Material Symbols icon
AREAS: list[tuple[str, str, str, str]] = [
    ("users", "Users", "المستخدمون", "group"),
    ("jobs", "Jobs", "الوظائف", "work"),
    ("companies", "Companies", "الشركات", "business"),
    ("payments", "Payments", "المدفوعات", "payments"),
    ("legal", "Legal", "القانوني", "gavel"),
    ("ai", "AI / Rashid", "الذكاء الاصطناعي / راشد", "smart_toy"),
    ("monitoring", "Monitoring", "المراقبة", "monitor_heart"),
    ("settings", "Settings", "الإعدادات", "settings"),
]

# model label -> area. Checked before APP_AREA.
MODEL_AREA: dict[str, str] = {
    "jobs.Company": "companies", "jobs.CompanyClaim": "companies", "jobs.CompanyEnrichment": "companies",
    "jobs.CompanyResolutionIdentity": "companies", "jobs.BusinessContact": "companies",
    "jobs.CompanyAlias": "companies", "jobs.CompanyIdentityConflict": "companies",
    "accounts.DataExportRequest": "legal", "accounts.AccountDeletionRequest": "legal",
    "emails.EmailLog": "monitoring",
    "core.AuditEvent": "monitoring", "core.ActivityLog": "monitoring", "core.PipelineHealth": "monitoring",
    "core.SubscriptionPlan": "payments", "core.UserSubscription": "payments", "core.CompanySubscription": "payments",
    "core.ApprovalRequest": "settings",
}
APP_AREA: dict[str, str] = {
    "accounts": "users", "users": "users", "account": "users", "socialaccount": "users", "profiles": "users",
    "notifications": "users", "emails": "users", "outreach": "users", "career": "users", "assessment": "users",
    "resume": "users", "salary": "users", "skills": "users", "analytics": "users", "interviews": "users",
    "jobs": "jobs", "scraper": "jobs", "verification": "jobs", "search": "jobs",
    "employers": "companies",
    "payments": "payments",
    "legal": "legal",
    "intelligence": "ai", "rashid": "ai", "vectors": "ai",
    "monitoring": "monitoring", "events": "monitoring",
    "core": "settings", "auth": "settings", "sites": "settings", "django_celery_beat": "settings",
    "token_blacklist": "settings",
}


def area_of(model) -> str:
    label = model._meta.label
    return MODEL_AREA.get(label) or APP_AREA.get(model._meta.app_label, "settings")


# ── Role codes (apps/core/rbac.py PERMISSIONS) ────────────────────────────────
MODEL_CODES: dict[str, tuple[str, str]] = {
    "jobs.Source": ("sources.view", "sources.manage"),
    "scraper.ScraperRun": ("sources.view", "sources.manage"),
    "scraper.SourceProposal": ("sources.view", "sources.manage"),
    "scraper.ScraperDeadLetter": ("sources.view", "sources.manage"),
    "scraper.SourceCredential": ("sources.manage", "sources.manage"),
    "verification.BlockedDomain": ("employers.verify", "employers.verify"),
    "verification.ApprovedATS": ("employers.verify", "employers.verify"),
    "jobs.CompanyClaim": ("employers.verify", "employers.verify"),
    "payments.Package": ("pricing.manage", "pricing.manage"),
    "payments.Coupon": ("pricing.manage", "pricing.manage"),
    "payments.Plan": ("pricing.manage", "pricing.manage"),
    "payments.PlanPrice": ("pricing.manage", "pricing.manage"),
    "payments.Feature": ("pricing.manage", "pricing.manage"),
    "payments.PlanFeature": ("pricing.manage", "pricing.manage"),
    "payments.Bundle": ("pricing.manage", "pricing.manage"),
    "payments.BundleItem": ("pricing.manage", "pricing.manage"),
    "payments.AddonSpec": ("pricing.manage", "pricing.manage"),
    "payments.PricingSetting": ("pricing.manage", "pricing.manage"),
    "payments.Promotion": ("pricing.manage", "pricing.manage"),
    "legal.PrivacyRequest": ("support.tickets", "support.tickets"),
    "legal.DataExportJob": ("support.tickets", "support.tickets"),
    "legal.DeletionJob": ("support.tickets", "support.tickets"),
    "accounts.DataExportRequest": ("support.tickets", "support.tickets"),
    "accounts.AccountDeletionRequest": ("support.tickets", "support.tickets"),
    "core.FeatureFlag": ("system.flags", "system.flags"),
    "core.FeatureOverride": ("system.flags", "system.flags"),
    "core.Rule": ("system.flags", "system.flags"),
    "core.PlatformConfig": ("system.flags", "system.flags"),
    "core.GitHubConnection": ("candidates.view", "candidates.manage"),
    "core.PortfolioAnalysis": ("candidates.view", "candidates.manage"),
    "core.AuditEvent": ("audit.view", "audit.view"),
    "core.ActivityLog": ("audit.view", "audit.view"),
    "core.ApprovalRequest": ("approvals.decide", "approvals.decide"),
    "core.AdminRoleAssignment": ("roles.view", "roles.manage"),
    "core.CustomRole": ("roles.view", "roles.manage"),
    "core.StaffPermissionDeny": ("roles.view", "roles.manage"),
    "core.CmsBlock": ("content.review", "content.publish"),
    "core.CmsVersion": ("content.review", "content.publish"),
    "core.Redirect": ("content.review", "content.publish"),
    "core.Media": ("content.review", "content.publish"),
    "core.AdminNotification": ("notifications.manage", "notifications.manage"),
    "core.ExportJob": ("exports.run", "exports.run"),
    "core.PipelineHealth": ("system.health", "system.health"),
    "core.SubscriptionPlan": ("finance.view", "pricing.manage"),
    "core.UserSubscription": ("finance.view", "finance.manage"),
    "core.CompanySubscription": ("finance.view", "finance.manage"),
    "intelligence.AIProviderCredential": ("ai.config", "ai.config"),
    "intelligence.AIModelRoute": ("ai.config", "ai.config"),
    "intelligence.AIBudget": ("ai.config", "ai.config"),
    "intelligence.AIGatewayConfig": ("ai.config", "ai.config"),
    "emails.EmailLog": ("notifications.manage", "notifications.manage"),
    "core.AdminUserNote": ("users.view", "users.manage"),
    "payments.StudentVerification": ("pricing.manage", "pricing.manage"),
    "payments.Referral": ("pricing.manage", "pricing.manage"),
    "payments.ReferralCode": ("pricing.manage", "pricing.manage"),
    "payments.Subscription": ("finance.view", "pricing.manage"),
    "payments.PromotionRedemption": ("pricing.manage", "pricing.manage"),
    "payments.CouponRedemption": ("pricing.manage", "pricing.manage"),
    "payments.Grant": ("pricing.manage", "pricing.manage"),
    "rashid.KnowledgeCollection": ("content.review", "content.review"),
    "rashid.KnowledgeDocument": ("content.review", "content.review"),
    "rashid.KnowledgeDocumentVersion": ("content.review", "content.review"),
    "rashid.KnowledgeChunk": ("content.review", "content.review"),
}
APP_CODES: dict[str, tuple[str, str]] = {
    "accounts": ("users.view", "users.manage"), "users": ("users.view", "users.manage"),
    "account": ("users.view", "users.manage"), "profiles": ("users.view", "users.manage"),
    "notifications": ("notifications.manage", "notifications.manage"),
    "emails": ("notifications.manage", "notifications.manage"),
    "outreach": ("notifications.manage", "notifications.manage"),
    "events": ("audit.view", "audit.view"),
    "jobs": ("jobs.moderate", "jobs.moderate"), "verification": ("jobs.moderate", "jobs.moderate"),
    "scraper": ("sources.view", "sources.manage"), "search": ("jobs.moderate", "jobs.moderate"),
    "employers": ("employers.view", "employers.verify"),
    "payments": ("finance.view", "finance.manage"),
    "legal": ("content.review", "content.review"),
    "career": ("candidates.view", "candidates.manage"), "assessment": ("candidates.view", "candidates.manage"),
    "resume": ("candidates.view", "candidates.manage"), "salary": ("candidates.view", "candidates.manage"),
    "skills": ("candidates.view", "candidates.manage"), "analytics": ("reports.view", "reports.view"),
    "interviews": ("candidates.view", "candidates.manage"),
    "core": ("system.flags", "system.flags"), "django_celery_beat": ("system.flags", "system.flags"),
    "monitoring": ("system.health", "system.health"),
    "intelligence": ("ai.manage", "ai.manage"), "rashid": ("ai.manage", "ai.manage"),
    "vectors": ("ai.manage", "ai.manage"),
    # Django auth groups, sites, social login and JWT tokens: Super Admin only.
    "auth": ("roles.manage", "roles.manage"), "sites": ("roles.manage", "roles.manage"),
    "socialaccount": ("roles.manage", "roles.manage"), "token_blacklist": ("roles.manage", "roles.manage"),
}
DEFAULT_CODES = ("roles.manage", "roles.manage")


def codes_for(model) -> tuple[str, str]:
    return MODEL_CODES.get(model._meta.label) or APP_CODES.get(model._meta.app_label, DEFAULT_CODES)


# ── Records that never change in the admin ────────────────────────────────────
# Payments: every row is a financial record unless it is pricing set-up. Pricing rows are edited through
# their own admin classes (payments/admin.py), which keep the pricing service rules.
PAYMENTS_EDITABLE = {
    "Package", "Coupon", "Plan", "PlanPrice", "Feature", "PlanFeature", "Bundle", "BundleItem", "AddonSpec",
    "PricingSetting", "Promotion", "ReferralCode", "AddonSpec",
}
IMMUTABLE_MODELS = {
    "legal.PolicyAcceptance", "legal.ConsentRecord", "legal.CookieConsent", "legal.PrivacyRequestEvent",
    "emails.EmailLog", "events.EventLog", "intelligence.PromptUsage", "intelligence.AIUsage",
    "outreach.OutreachMessage", "outreach.OutreachResponse", "rashid.RashidMessage", "rashid.RashidUsage",
    "rashid.RashidReactionLog",
    "socialaccount.SocialToken", "scraper.ScraperRun", "jobs.CompanyResolutionIdentity", "jobs.CompanyEnrichment",
    "jobs.ApplyClick", "core.AuditEvent", "core.ActivityLog", "core.PipelineHealth",
}
# Monitoring measurements and scan results are machine records.
IMMUTABLE_MODELS |= {
    "monitoring.HealthCheck", "monitoring.PerformanceMetric", "monitoring.ErrorLog", "monitoring.UptimeRecord",
    "monitoring.SyntheticCheckResult", "monitoring.TestRun", "monitoring.TestFailure", "monitoring.ScanReport",
    "monitoring.SecuritySummaryRun", "monitoring.ScanFinding", "monitoring.TestFlake", "core.ExportJob",
}
# Already read-only in their own admin classes; listed here as defence in depth.
IMMUTABLE_MODELS |= {
    "users.RecommendationFeedback", "notifications.CampaignSend", "notifications.CampaignDelivery",
    "career.OnboardingProgress", "career.CareerBrain", "career.CoverLetter",
}


def is_immutable(model) -> bool:
    label = model._meta.label
    if label in IMMUTABLE_MODELS:
        return True
    if model._meta.app_label == "token_blacklist":
        return True
    if model._meta.app_label == "payments" and model.__name__ not in PAYMENTS_EDITABLE:
        return True
    return False


# ── Secrets ───────────────────────────────────────────────────────────────────
SENSITIVE_PARTS = ("password", "token", "secret", "api_key", "apikey", "private_key", "otp", "totp", "recovery",
                   "pepper", "credential_value", "encrypted", "payload", "raw_response", "signing_key")
# A few fields look sensitive by name but are safe or needed (Django shows only a hash summary for passwords).
SENSITIVE_ALLOW = {("accounts.User", "password"), ("payments.Coupon", "first_purchase_only")}


def _is_encrypted_field(field) -> bool:
    return type(field).__module__.startswith("encrypted_model_fields")


def is_sensitive(model, name: str) -> bool:
    if (model._meta.label, name) in SENSITIVE_ALLOW:
        return False
    low = name.lower()
    if any(part in low for part in SENSITIVE_PARTS):
        return True
    try:
        field = model._meta.get_field(name)
    except Exception:
        return False
    return _is_encrypted_field(field)


def sensitive_fields(model) -> set[str]:
    return {f.name for f in model._meta.get_fields() if getattr(f, "concrete", False) and is_sensitive(model, f.name)}


def snapshot(obj) -> dict[str, Any]:
    """Plain, redacted copy of the concrete fields for the audit row."""
    out: dict[str, Any] = {}
    model = type(obj)
    for f in model._meta.concrete_fields:
        if is_sensitive(model, f.name) or (model._meta.label, f.name) in SENSITIVE_ALLOW:
            out[f.name] = "[hidden]"
            continue
        try:
            value = f.value_from_object(obj)
        except Exception:
            continue
        if value is None or isinstance(value, (bool, int, float)):
            out[f.name] = value
        else:
            out[f.name] = str(value)[:300]
    return out


def _target(obj) -> str:
    return f"{obj._meta.label}:{obj.pk}"


# ── Permission shim ───────────────────────────────────────────────────────────
class _AllDjangoPerms:
    """Wraps the real user so the app's own has_*_permission checks run, while Django model perms always pass.

    Who may act is decided by the role codes (`codes_for`); an app override that returns False still wins.
    """

    def __init__(self, user):
        self._user = user

    def __getattr__(self, name):
        return getattr(self._user, name)

    def has_perm(self, *args, **kwargs):
        return True

    def has_perms(self, *args, **kwargs):
        return True

    def has_module_perms(self, *args, **kwargs):
        return True


def _role_ok(request, code: str) -> bool:
    from apps.accounts import mfa
    from apps.core.rbac import has_admin_permission

    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_active and user.is_staff):
        return False
    # One admin page asks this hundreds of times (sidebar, each model's add/change/delete buttons). Remember the
    # answers for the life of this request only, so a role change still counts from the next request on.
    cache = getattr(request, "_usam_role_cache", None)
    if cache is None or cache.get("_uid") != user.pk:
        cache = {"_uid": user.pk}
        try:
            request._usam_role_cache = cache
        except AttributeError:
            pass
    if "_mfa" not in cache:
        cache["_mfa"] = mfa.django_block_reason(request) is None
    if not cache["_mfa"]:
        return False
    if code not in cache:
        cache[code] = has_admin_permission(user, code)
    return cache[code]


class UpgradeMixin:
    """Added in front of every registered ModelAdmin by `upgrade_admin_site`."""

    usam_upgraded = True

    # role and record rules
    def _codes(self):
        return codes_for(self.model)

    def _orig_perm(self, name, request, *args):
        real = request.user
        request.user = _AllDjangoPerms(real)
        try:
            return getattr(super(), name)(request, *args)
        finally:
            request.user = real

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        view, manage = self._codes()
        if not (_role_ok(request, view) or _role_ok(request, manage)):
            return False
        return self._orig_perm("has_view_permission", request, obj)

    def has_add_permission(self, request, *args):
        if is_immutable(self.model) or not _role_ok(request, self._codes()[1]):
            return False
        return self._orig_perm("has_add_permission", request, *args)

    def has_change_permission(self, request, obj=None):
        if is_immutable(self.model) or not _role_ok(request, self._codes()[1]):
            return False
        return self._orig_perm("has_change_permission", request, obj)

    def has_delete_permission(self, request, obj=None):
        if is_immutable(self.model) or not _role_ok(request, self._codes()[1]):
            return False
        return self._orig_perm("has_delete_permission", request, obj)

    # export: needs the view code and exports.run
    def has_export_permission(self, request):
        return self.has_view_permission(request) and _role_ok(request, "exports.run")

    def get_export_resource_classes(self, request=None):
        from import_export import resources

        hidden = sorted(sensitive_fields(self.model) | {n for (lbl, n) in SENSITIVE_ALLOW if lbl == self.model._meta.label})
        meta = type("Meta", (), {"model": self.model, "exclude": hidden})
        return [type(f"{self.model.__name__}ExportResource", (resources.ModelResource,), {"Meta": meta})]

    def get_export_resource_class(self):  # older import-export API
        return self.get_export_resource_classes()[0]

    # Governed export (spec 01 req 8): reason, preview count, step-up, async masked watermarked job,
    # expiring link, approval above the threshold, audit (apps/core/admin_exports.py).
    def export_action(self, request, *args, **kwargs):
        from apps.core.admin_exports import governed_export

        return governed_export(request, self)

    def export_admin_action(self, request, queryset):
        from apps.core.admin_exports import governed_export

        return governed_export(request, self, queryset=queryset)

    # Saved views dropdown on every list (S12-b, apps/core/admin_360.saved_views_context).
    def changelist_view(self, request, extra_context=None):
        from apps.core.admin_360 import saved_views_context

        extra_context = {**(extra_context or {}), **saved_views_context(request, self.model)}
        return super().changelist_view(request, extra_context)

    # secrets never shown
    def _hidden(self) -> set[str]:
        return sensitive_fields(self.model)

    def get_exclude(self, request, obj=None):
        base = list(super().get_exclude(request, obj) or [])
        return base + [n for n in self._hidden() if n not in base]

    def get_fields(self, request, obj=None):
        hidden = self._hidden()
        return [f for f in super().get_fields(request, obj) if f not in hidden]

    def get_fieldsets(self, request, obj=None):
        hidden = self._hidden()
        out = []
        for name, opts in super().get_fieldsets(request, obj):
            opts = dict(opts)
            fields = []
            for f in opts.get("fields", ()):
                if isinstance(f, (list, tuple)):
                    row = [x for x in f if x not in hidden]
                    if row:
                        fields.append(tuple(row))
                elif f not in hidden:
                    fields.append(f)
            opts["fields"] = fields
            if fields:
                out.append((name, opts))
        from apps.core.admin_i18n import translate_fieldsets

        return translate_fieldsets(out)

    # Arabic for labels, help texts, choices, fieldset titles and filters (apps/core/admin_i18n.py)
    def get_form(self, request, obj=None, **kwargs):
        from apps.core.admin_i18n import translate_form_fields

        return translate_form_fields(super().get_form(request, obj, **kwargs))

    def get_inline_instances(self, request, obj=None):
        from apps.core.admin_i18n import translate_form_fields

        inlines = super().get_inline_instances(request, obj)
        for inline in inlines:
            if getattr(inline, "_usam_tr", False):
                continue
            original = inline.get_formset

            def get_formset(req, instance=None, _original=original, **kw):
                formset = _original(req, instance, **kw)
                translate_form_fields(formset.form)
                return formset

            inline.get_formset = get_formset
            inline._usam_tr = True
        return inlines

    def get_changelist_instance(self, request):
        from apps.core.admin_i18n import translate_changelist

        return translate_changelist(super().get_changelist_instance(request))

    def get_readonly_fields(self, request, obj=None):
        hidden = self._hidden()
        return [f for f in super().get_readonly_fields(request, obj) if f not in hidden]

    def get_list_display(self, request):
        from apps.core.admin_pii import mask_list_display

        hidden = self._hidden()
        columns = [f for f in super().get_list_display(request) if not (isinstance(f, str) and f in hidden)]
        return mask_list_display(self, request, columns)  # M5.1b: e-mail, phone, address masked by default

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        # 01-4.2b: audit panel (last 50 rows) on user, company, job and employer profile pages.
        if object_id and request.method == "GET":
            from apps.core.admin_panels import PANEL_MODELS, audit_panel_context

            if self.model._meta.label in PANEL_MODELS:
                obj = self.get_object(request, object_id)
                extra_context = {**(extra_context or {}), **audit_panel_context(request, obj)}
        return super().changeform_view(request, object_id, form_url, extra_context)

    # audit
    def _audit(self, request, action, target, reason="", before=None, after=None):
        from apps.core.audit import record_strict

        record_strict(request=request, action=action, target=target, result="allowed",
                      reason=(reason or "Django admin")[:500], before=before, after=after)

    def save_model(self, request, obj, form, change):
        before = None
        if change and obj.pk is not None:
            old = type(obj)._default_manager.filter(pk=obj.pk).first()
            before = snapshot(old) if old is not None else None
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            self._audit(request, "admin.change" if change else "admin.add", _target(obj),
                        before=before, after=snapshot(obj))

    def delete_model(self, request, obj):
        before = snapshot(obj)
        target = _target(obj)
        with transaction.atomic():
            super().delete_model(request, obj)
            self._audit(request, "admin.delete", target, before=before)

    def delete_queryset(self, request, queryset):
        rows = [(_target(o), snapshot(o)) for o in queryset]
        with transaction.atomic():
            super().delete_queryset(request, queryset)
            for target, before in rows:
                self._audit(request, "admin.delete", target, reason="bulk delete", before=before)

    def get_actions(self, request):
        actions = super().get_actions(request)
        wrapped = {}
        for name, (func, action_name, desc) in actions.items():
            if name == "delete_selected":  # audited per row in delete_queryset; step-up before Django's confirm page
                wrapped[name] = (_gated(func, action_name, True), action_name, desc)
                continue
            wrapped[name] = (_gated(_audited_action(func, action_name), action_name, False), action_name, desc)
        return wrapped


def _copy_action_attrs(src, dst):
    for attr in ("short_description", "allowed_permissions", "icon", "variant", "attrs"):
        if hasattr(src, attr):
            setattr(dst, attr, getattr(src, attr))


def _gated(func, name, is_delete):
    """Bulk confirmation page and step-up (apps/core/admin_stepup.guard_bulk) before a bulk action runs."""
    def run(modeladmin, request, queryset):
        from apps.core import admin_stepup

        gate = admin_stepup.guard_bulk(modeladmin, request, queryset, name, is_delete=is_delete)
        if gate is not None:
            return gate
        return func(modeladmin, request, queryset)

    run.__name__ = getattr(func, "__name__", name)
    _copy_action_attrs(func, run)
    return run


def _audited_action(func, name):
    def run(modeladmin, request, queryset):
        ids = [str(pk) for pk in queryset.values_list("pk", flat=True)[:500]]
        with transaction.atomic():
            result = func(modeladmin, request, queryset)
            modeladmin._audit(request, f"admin.action:{name}", f"{modeladmin.model._meta.label}:{','.join(ids)}"[:300],
                              reason=f"bulk action on {len(ids)} row(s)")
        return result

    run.__name__ = getattr(func, "__name__", name)
    for attr in ("short_description", "allowed_permissions", "icon", "variant", "attrs"):
        if hasattr(func, attr):
            setattr(run, attr, getattr(func, attr))
    return run


def _bases_for(original):
    from import_export.admin import ExportActionMixin, ExportMixin
    from unfold.admin import ModelAdmin as UnfoldModelAdmin

    bases: list[type] = [UpgradeMixin]
    if not issubclass(original, ExportMixin):
        bases.append(ExportActionMixin)
    if original not in UnfoldModelAdmin.__mro__:  # a bare django ModelAdmin adds nothing over Unfold's
        bases.append(original)
    if not issubclass(original, UnfoldModelAdmin):
        bases.append(UnfoldModelAdmin)
    return tuple(bases)


def _export_form_attrs(original) -> dict:
    try:
        from unfold.contrib.import_export.forms import ExportForm, ImportForm, SelectableFieldsExportForm
    except Exception:  # unfold contrib missing: plain import-export forms
        return {}
    attrs = {"export_form_class": ExportForm}
    if getattr(original, "import_form_class", None) is not None:
        attrs["import_form_class"] = ImportForm
    attrs["selectable_fields_export_form_class"] = SelectableFieldsExportForm
    return attrs


# Site-level admin pages that do not belong to one model (feature matrix, user 360, analytics...).
# Each entry: (route, view, name, permission). The view runs inside admin_view (sign-in + MFA) and the role code
# is checked before it runs. URL name becomes "admin:<name>".
EXTRA_VIEWS: list[tuple[str, Any, str, str]] = []


# Optional gate per view name (apps/core/admin_gates.py): {"flag", "flag_default", "probe"}.
VIEW_GATES: dict[str, dict] = {}


def register_admin_view(route: str, view, *, name: str, permission: str, flag: str | None = None,
                        flag_default: bool = True, probe=None):
    """`flag` / `flag_default` / `probe` are optional: 404 when the flag is off, 503 when the probe fails."""
    if not any(n == name for _r, _v, n, _p in EXTRA_VIEWS):
        EXTRA_VIEWS.append((route, view, name, permission))
        if flag or probe:
            VIEW_GATES[name] = {"flag": flag, "flag_default": flag_default, "probe": probe}


def _guarded(view, permission, gate=None):
    from functools import wraps

    from django.core.exceptions import PermissionDenied

    if gate:
        from apps.core.admin_gates import gate_page

        view = gate_page(**gate)(view)

    @wraps(view)
    def inner(request, *args, **kwargs):
        if permission == "*":  # any staff user holding at least one admin permission
            from apps.core.rbac import user_permissions

            if not (request.user.is_staff and user_permissions(request.user)):
                raise PermissionDenied
        elif not _role_ok(request, permission):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return inner


def _patch_site_urls(site):
    if getattr(site, "_usam_urls_patched", False):
        return
    original_get_urls = site.get_urls

    def get_urls():
        from django.urls import path

        extra = [path(route, site.admin_view(_guarded(view, perm, VIEW_GATES.get(name))), name=name)
                 for route, view, name, perm in EXTRA_VIEWS]
        return extra + original_get_urls()

    site.get_urls = get_urls
    site._usam_urls_patched = True


def upgrade_admin_site(site=None):
    """Re-register every model with the upgraded admin. Safe to call more than once."""
    site = site or admin.site
    _patch_site_urls(site)
    from apps.core import admin_i18n

    admin_i18n.install_helpers()
    for model, model_admin in list(site._registry.items()):
        original = type(model_admin)
        if getattr(original, "usam_upgraded", False):
            continue
        try:
            new_cls = type(original.__name__, _bases_for(original), {"__module__": original.__module__,
                                                                    **_export_form_attrs(original)})
            site._registry[model] = new_cls(model, site)
        except Exception:  # keep the original admin rather than lose the model from the admin
            logger.exception("admin_upgrade_failed model=%s", model._meta.label)
    admin_i18n.install_names(site)
    return site


# ── Sidebar ───────────────────────────────────────────────────────────────────
def _bilingual(en: str, ar: str) -> str:
    return ar if (translation.get_language() or "en").startswith("ar") and ar else en


bilingual = lazy(_bilingual, str)


def model_label(model) -> str:
    from apps.core.admin_labels_ar import MODEL_LABELS_AR

    en = getattr(model._meta, "_usam_en_plural", None) or str(model._meta.verbose_name_plural or model.__name__)
    en = en.capitalize()
    return _bilingual(en, MODEL_LABELS_AR.get(model._meta.label, ""))


# Extra pages per area (custom admin views). Each entry: {"title_en","title_ar","icon","url_name","permission"}.
EXTRA_PAGES: dict[str, list[dict]] = {key: [] for key, *_ in AREAS}


def register_page(area: str, *, title_en: str, title_ar: str, icon: str, url_name: str, permission: str,
                  flag: str | None = None, flag_default: bool = True, probe=None):
    """`flag` / `flag_default` / `probe` are optional: the sidebar hides the page when the flag is off or the probe fails."""
    EXTRA_PAGES.setdefault(area, [])
    if not any(p["url_name"] == url_name for p in EXTRA_PAGES[area]):
        EXTRA_PAGES[area].append({"title_en": title_en, "title_ar": title_ar, "icon": icon,
                                  "url_name": url_name, "permission": permission,
                                  "flag": flag, "flag_default": flag_default, "probe": probe})


def sidebar_navigation(request) -> list[dict]:
    site = admin.site
    groups = []
    home = {"title": _bilingual("Home", "الرئيسية"), "separator": False, "items": [
        {"title": _bilingual("Dashboard", "لوحة المؤشرات"), "icon": "dashboard", "link": reverse("admin:index")},
    ]}
    groups.append(home)
    by_area: dict[str, list] = {key: [] for key, *_ in AREAS}
    for model, model_admin in site._registry.items():
        try:
            if not model_admin.has_view_permission(request):
                continue
            link = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
        except (NoReverseMatch, Exception):
            continue
        by_area.setdefault(area_of(model), []).append(
            {"title": model_label(model), "link": link, "icon": getattr(model_admin, "sidebar_icon", None)})
    for key, en, ar, icon in AREAS:
        items = []
        for page in EXTRA_PAGES.get(key, []):
            from apps.core.admin_gates import module_visible

            if not module_visible(request, flag=page.get("flag"), flag_default=page.get("flag_default", True),
                                  code=page["permission"], probe=page.get("probe"))[0]:
                continue
            try:
                link = reverse(page["url_name"])
            except NoReverseMatch:
                continue
            items.append({"title": _bilingual(page["title_en"], page["title_ar"]), "icon": page["icon"], "link": link})
        items += sorted(by_area.get(key, []), key=lambda i: i["title"])
        for item in items:
            item.setdefault("icon", None)
            if not item["icon"]:
                item["icon"] = icon
        if items:
            groups.append({"title": _bilingual(en, ar), "separator": True, "collapsible": True, "items": items})
    return groups


# ── Small site-level views owned by the users2 task ───────────────────────────
def _pii_reveal(request):
    from apps.core.admin_pii import reveal_view

    return reveal_view(request)


def _ui_theme(request):
    from apps.core.admin_panels import theme_view

    return theme_view(request)


register_admin_view("security/reveal/", _pii_reveal, name="usam_pii_reveal", permission="*")  # M5.1b
register_admin_view("me/theme/", _ui_theme, name="usam_ui_theme", permission="*")  # 01-1.1g
