"""
Django admin for payments and pricing (spec 07 requirements 3 to 6; master spec 8 and 9).

Role checks, read-only financial records, hidden secrets, export and the audit row for every change come from
apps/core/admin_upgrade.py. This file adds the models, the actions and the rules that go through the existing
pricing services: price changes and switching a coupon, promotion or the referral program on need a second
approver (apps/core/approvals.py), a refund is a RefundRequest decided by a different person.

Feature, PlanFeature and Grant are registered by the entitlements task, not here.
"""
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.contrib.filters.admin import ChoicesDropdownFilter, RangeDateFilter
from unfold.decorators import display
from unfold.widgets import UnfoldAdminSplitDateTimeWidget

from apps.core.admin_upgrade import _role_ok

from . import admin_pages, admin_pricing, promotion_margin, promotions, services, student_evidence
from .models import (
    AddonPurchase, AddonSpec, AdjustmentRequest, Bundle, BundleItem, Coupon, CouponRedemption, FinancialAuditLog,
    IdempotencyKey, Invoice, InvoiceItem, LedgerAccount, LedgerEntry, LedgerTransaction, Order, Package, Payment,
    PaymentAttempt, Plan, PlanPrice, PricingSetting, Promotion, PromotionRedemption, Refund, RefundRequest,
    Referral, ReferralCode, StudentVerification, Subscription, UsageCounter, WebhookEvent, EntitlementShadowCount,
)

BADGE = {"success": "success", "active": "success", "approved": "success", "paid": "success", "issued": "info",
         "pending": "warning", "created": "info", "trial": "info", "past_due": "warning", "processing": "warning",
         "requested": "warning", "failed": "danger", "rejected": "danger", "cancelled": "danger",
         "expired": "danger", "void": "danger", "refunded": "warning", "rewarded": "success",
         "succeeded": "success", "processed": "success", "verified": "info", "received": "info", "ignored": "warning",
         "draft": "info"}


def _labels(*values):
    return {v: BADGE.get(v, "info") for v in values}


class _ReadOnlyInline:
    """Inline shown on a parent page only. Who may open the parent is decided by the parent's role check."""

    extra = 0
    can_delete = False

    def has_view_permission(self, request, obj=None):
        return True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


def _decide_note(request):
    return str(_("Decided in the admin by %(who)s")) % {"who": getattr(request.user, "email", "")}


def _deny(request, code) -> bool:
    """True (and a message) when the role lacks `code`. Decide actions need their own code, beyond viewing."""
    if _role_ok(request, code):
        return False
    messages.error(request, _("Your role cannot do this."))
    return True


# ── plans (07-3.1) ────────────────────────────────────────────────────────────

class PlanPriceInline(_ReadOnlyInline, TabularInline):
    model = PlanPrice
    fields = ("interval", "version", "amount", "currency", "is_active", "approved_at", "valid_from", "valid_to",
              "grandfather_existing")
    readonly_fields = fields
    ordering = ("interval", "-version")
    verbose_name_plural = _("Price versions (propose a new one in Plan prices)")


class PlanForm(forms.ModelForm):
    class Meta:
        model = Plan
        fields = ("slug", "name_en", "name_ar", "audience", "is_public", "company", "sort", "is_active")

    def clean(self):
        data = super().clean()
        if data.get("is_public"):
            plan = self.instance
            free = data.get("slug") in ("individual-free", "employer-free")
            if not free and not (plan.pk and plan.prices.filter(is_active=True).exists()):
                raise ValidationError(_("A paid plan needs an approved active price before it is public."))
        return data


@admin.register(Plan)
class PlanAdmin(ModelAdmin):
    form = PlanForm
    list_display = ("slug", "name_en", "audience", "is_public", "is_custom", "company", "live_price", "sort",
                    "is_active")
    list_filter = (("audience", ChoicesDropdownFilter), "is_public", "is_custom", "is_active")
    search_fields = ("slug", "name_en", "name_ar", "company__name")
    list_select_related = ("company",)
    raw_id_fields = ("company",)
    ordering = ("audience", "sort", "slug")
    inlines = [PlanPriceInline]
    actions = ["clone_plans"]
    readonly_fields = ("is_custom",)

    @display(description=_("Live price"))
    def live_price(self, obj):
        rows = [p for p in obj.prices.all() if p.is_active]
        return ", ".join(f"{admin_pages.money(p.amount, p.currency)}/{p.interval}" for p in rows) or "-"

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("prices")

    def save_model(self, request, obj, form, change):
        obj.admin_edited = True  # the seed command then leaves this plan alone
        if obj.company_id:  # a private package for one company
            obj.is_custom, obj.is_public = True, False
        if not change:
            obj.is_public = False  # new plans are private until they have an approved price
        super().save_model(request, obj, form, change)

    @admin.action(description=_("Clone selected plans (private copy with the same feature matrix)"))
    def clone_plans(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return
        for plan in queryset:
            copy = admin_pages.clone_plan(plan)
            messages.success(request, _("Created %(slug)s from %(src)s. Add its price in Plan prices.")
                             % {"slug": copy.slug, "src": plan.slug})


class PlanPriceForm(forms.ModelForm):
    effective_at = forms.SplitDateTimeField(
        required=False, widget=UnfoldAdminSplitDateTimeWidget, label=_("Effective from"),
        help_text=_("Empty: the price applies as soon as the second approver accepts it. Otherwise a future date."))
    reason = forms.CharField(max_length=300, label=_("Reason"))

    class Meta:
        model = PlanPrice
        fields = ("plan", "package", "interval", "amount", "currency", "grandfather_existing")

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount < 0:
            raise ValidationError(_("The amount is 0 or more."))
        return amount

    def clean_effective_at(self):
        value = self.cleaned_data.get("effective_at")
        if not value:
            return None
        try:
            return admin_pricing._effective_at(value.isoformat())
        except admin_pricing._Bad as e:
            raise ValidationError(e.message)


@admin.register(PlanPrice)
class PlanPriceAdmin(ModelAdmin):
    """Every save makes a NEW version that waits for a second approver. Old versions stay for subscribers."""

    form = PlanPriceForm
    list_display = ("plan", "interval", "version", "amount_text", "state", "grandfather_existing", "valid_from")
    list_filter = (("interval", ChoicesDropdownFilter), "is_active", "grandfather_existing")
    search_fields = ("plan__slug", "plan__name_en", "package__slug")
    list_select_related = ("plan", "package")
    raw_id_fields = ("plan", "package")
    date_hierarchy = "valid_from"
    ordering = ("plan__slug", "interval", "-version")

    @display(description=_("Amount"), ordering="amount")
    def amount_text(self, obj):
        return admin_pages.money(obj.amount, obj.currency)

    @display(description=_("State"), label={"live": "success", "scheduled": "info", "waiting for approval": "warning",
                                            "replaced": "danger"})
    def state(self, obj):
        if obj.is_active:
            return "live"
        if obj.approved_at and obj.valid_from > timezone.now():
            return "scheduled"
        if obj.approved_at is None:
            return "waiting for approval"
        return "replaced"

    def get_readonly_fields(self, request, obj=None):
        return ("version", "is_active", "approved_at", "valid_from", "valid_to") if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False  # versions stay: subscribers keep the price they signed up at

    def save_model(self, request, obj, form, change):
        cd = form.cleaned_data
        price, req = admin_pages.propose_price(
            request, plan=cd["plan"], interval=cd["interval"], amount=cd["amount"], currency=cd["currency"],
            package=cd.get("package"), grandfather=cd["grandfather_existing"], effective_at=cd.get("effective_at"),
            reason=cd["reason"])
        for f in price._meta.concrete_fields:  # the page now shows the new version; the old row is unchanged
            setattr(obj, f.attname, getattr(price, f.attname))
        obj._state.adding = False
        messages.success(request, _("Price version %(v)s proposed. It goes live after a second staff member approves "
                                    "approval request #%(id)s.") % {"v": price.version, "id": req.pk})


# ── packages (07-3.1) ─────────────────────────────────────────────────────────

class PackageForm(forms.ModelForm):
    new_price_amount = forms.IntegerField(
        required=False, min_value=0, label=_("New price (piastres)"),
        help_text=_("A price change needs a second approver. The current price stays until then."))
    price_reason = forms.CharField(required=False, max_length=200, label=_("Reason for the price change"))

    class Meta:
        model = Package
        fields = ("name", "slug", "description", "audience", "platform_code", "currency", "interval",
                  "entitlement_plan", "is_active")

    def clean(self):
        data = super().clean()
        if data.get("new_price_amount") is not None and not (data.get("price_reason") or "").strip():
            self.add_error("price_reason", _("A reason is required for a price change."))
        return data


@admin.register(Package)
class PackageAdmin(ModelAdmin):
    form = PackageForm
    list_display = ("name", "audience", "platform_code", "price_text", "interval", "is_active")
    list_filter = (("audience", ChoicesDropdownFilter), "platform_code", "currency", "interval", "is_active")
    search_fields = ("name", "slug")
    raw_id_fields = ("entitlement_plan",)
    actions = ["clone_packages"]
    ordering = ("audience", "price_amount")

    @display(description=_("Price"), ordering="price_amount")
    def price_text(self, obj):
        return admin_pages.money(obj.price_amount, obj.currency)

    def get_readonly_fields(self, request, obj=None):
        return ("price_amount",)  # only the approved price flow changes it

    def get_fieldsets(self, request, obj=None):
        return [(None, {"fields": ("name", "slug", "description", "audience", "platform_code", "currency", "interval",
                                   "entitlement_plan", "is_active")}),
                (_("Price"), {"fields": ("price_amount", "new_price_amount", "price_reason")})]

    def save_model(self, request, obj, form, change):
        new_price = form.cleaned_data.get("new_price_amount")
        wants = new_price is not None and new_price != obj.price_amount
        if wants and not change:
            obj.is_active = False  # nothing is sold at an unapproved price
        super().save_model(request, obj, form, change)
        if wants:
            req = admin_pages.request_package_price(request, obj, new_price, form.cleaned_data["price_reason"])
            messages.info(request, _("Price change sent for approval (request #%(id)s). The package price stays "
                                     "%(p)s until a second staff member approves.")
                          % {"id": req.pk, "p": admin_pages.money(obj.price_amount, obj.currency)})

    @admin.action(description=_("Clone selected packages (copy starts switched off)"))
    def clone_packages(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return
        for pkg in queryset:
            copy = admin_pages.clone_package(pkg)
            messages.success(request, _("Created %(slug)s from %(src)s. It is switched off.")
                             % {"slug": copy.slug, "src": pkg.slug})


# ── coupons (07-4.1) ──────────────────────────────────────────────────────────

AUDIENCES = [("", _("Both")), ("individual", _("Individual")), ("employer", _("Employer"))]


class CouponForm(forms.ModelForm):
    audience = forms.ChoiceField(choices=AUDIENCES, required=False, label=_("Audience"))

    class Meta:
        model = Coupon
        fields = ("code", "discount_type", "value", "active", "start_at", "expires_at", "max_redemptions",
                  "per_user_limit", "min_amount", "first_purchase_only", "stackable", "audience", "packages")

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()

    def clean(self):
        data = super().clean()
        dtype, value = data.get("discount_type"), data.get("value")
        if value is not None and value < 1:
            self.add_error("value", _("The value is 1 or more."))
        if dtype == "percent" and value is not None and value > 100:
            self.add_error("value", _("A percent is 1 to 100."))
        start, end = data.get("start_at"), data.get("expires_at")
        if start and end and end <= start:
            self.add_error("expires_at", _("The end must be after the start."))
        already_on = bool(self.instance.pk and Coupon.objects.filter(pk=self.instance.pk, active=True).exists())
        if data.get("active") and not already_on and dtype == "percent" and value:
            problem = promotion_margin.activation_problem("percent", value)
            if problem:
                self.add_error("active", problem)
        return data


@admin.register(Coupon)
class CouponAdmin(ModelAdmin):
    form = CouponForm
    list_display = ("code", "discount_text", "state", "uses", "max_redemptions", "start_at", "expires_at")
    list_filter = ("active", ("discount_type", ChoicesDropdownFilter), "first_purchase_only", "stackable",
                   ("expires_at", RangeDateFilter))
    search_fields = ("code", "batch")
    filter_horizontal = ("packages",)
    actions = ["deactivate_coupons", "request_activation_coupons", "generate_codes_from"]
    readonly_fields = ("times_redeemed", "used_now", "final_price_preview", "batch")
    ordering = ("-created_at",)

    def get_fieldsets(self, request, obj=None):
        return [(_("Coupon"), {"fields": ("code", "discount_type", "value", "active")}),
                (_("Rules"), {"fields": ("start_at", "expires_at", "max_redemptions", "per_user_limit", "min_amount",
                                         "first_purchase_only", "stackable", "audience", "packages")}),
                (_("Use"), {"fields": ("times_redeemed", "used_now", "batch")}),
                (_("Final price preview"), {"fields": ("final_price_preview",)})]

    @display(description=_("Discount"))
    def discount_text(self, obj):
        return f"{obj.value}%" if obj.discount_type == "percent" else admin_pages.money(obj.value)

    @display(description=_("State"), label={"on": "success", "off": "danger"})
    def state(self, obj):
        return "on" if obj.active else "off"

    @display(description=_("Redemptions counted"))
    def uses(self, obj):
        return promotions.coupon_uses(obj)

    @display(description=_("Redemptions counted now"))
    def used_now(self, obj):
        return promotions.coupon_uses(obj) if obj.pk else 0

    @display(description=_("Final price preview"))
    def final_price_preview(self, obj):
        if not obj.pk:
            return _("Save the coupon to see the final price per package.")
        rows = admin_pages.coupon_preview(obj)
        if not rows:
            return _("No package matches the rules.")
        head = format_html("<tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th></th></tr>",
                           _("Package"), _("List price"), _("Discount"), _("Final price"))
        body = mark_safe("".join(format_html(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td><strong>{}</strong></td><td>{}</td></tr>",
            r["package"], r["list"], r["discount"], r["final"], r["note"]) for r in rows))
        return format_html('<table class="usam-table">{}{}</table>', head, body)

    def save_model(self, request, obj, form, change):
        wants_on = obj.active
        was_on = bool(change and Coupon.objects.filter(pk=obj.pk, active=True).exists())
        if wants_on and not was_on:
            obj.active = False  # stays off until a second approver accepts
        super().save_model(request, obj, form, change)
        if wants_on and not was_on:
            req = admin_pages.request_activation(request, "coupon", obj)
            messages.info(request, _("Switching on coupon %(code)s needs a second approver (request #%(id)s).")
                          % {"code": obj.code, "id": req.pk})

    @admin.action(description=_("Switch off selected coupons"))
    def deactivate_coupons(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return
        n = queryset.update(active=False)
        messages.success(request, _("%(n)s coupon(s) switched off.") % {"n": n})

    @admin.action(description=_("Generate a batch of codes from this coupon (select one)"))
    def generate_codes_from(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return None
        if queryset.count() != 1:
            messages.error(request, _("Select exactly one template coupon."))
            return None
        return redirect(f"{reverse('admin:payments_coupon_generate')}?template={queryset.first().uuid}")

    @admin.action(description=_("Ask to switch on selected coupons (second approver)"))
    def request_activation_coupons(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return
        for c in queryset.filter(active=False):
            if c.discount_type == "percent":
                problem = promotion_margin.activation_problem("percent", c.value)
                if problem:
                    messages.error(request, f"{c.code}: {problem}")
                    continue
            req = admin_pages.request_activation(request, "coupon", c)
            messages.success(request, _("%(code)s: approval request #%(id)s created.") % {"code": c.code, "id": req.pk})


@admin.register(CouponRedemption)
class CouponRedemptionAdmin(ModelAdmin):
    list_display = ("coupon", "user", "order", "discount_text", "created_at")
    search_fields = ("coupon__code", "user__email", "order__reference")
    list_select_related = ("coupon", "user", "order")
    raw_id_fields = ("coupon", "user", "order")
    date_hierarchy = "created_at"

    @display(description=_("Discount"))
    def discount_text(self, obj):
        return admin_pages.money(obj.discount_amount)


# ── promotions with budget caps, trials (07-4.2, 07-4.4) ──────────────────────

class PromotionForm(forms.ModelForm):
    audience = forms.ChoiceField(choices=AUDIENCES, required=False, label=_("Audience"))
    requires = forms.ChoiceField(
        required=False, label=_("Requires"),
        choices=[("", "-")] + [(k, k) for k in sorted(promotions.REQUIREMENTS)])

    class Meta:
        model = Promotion
        fields = ("code", "kind", "value", "is_active", "plan", "audience", "months", "requires", "addon_slug",
                  "needs_payment_method", "max_redemptions", "per_user_limit", "budget_cap", "start_at", "end_at")

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()

    def clean(self):
        data = super().clean()
        kind, value = data.get("kind"), data.get("value") or 0
        if kind == "percent" and value > 100:
            self.add_error("value", _("A percent is 0 to 100."))
        if kind == "trial" and (value < 1 or not data.get("plan")):
            self.add_error("value", _("A trial needs a plan and a number of days (value)."))
        start, end = data.get("start_at"), data.get("end_at")
        if start and end and end <= start:
            self.add_error("end_at", _("The end must be after the start."))
        already_on = bool(self.instance.pk and Promotion.objects.filter(pk=self.instance.pk, is_active=True).exists())
        if data.get("is_active") and not already_on and kind in ("percent", "fixed"):
            problem = promotion_margin.activation_problem(kind, value, self.instance if self.instance.pk else None)
            if problem:
                self.add_error("is_active", problem)
        return data


@admin.register(Promotion)
class PromotionAdmin(ModelAdmin):
    form = PromotionForm
    list_display = ("code", "kind", "value", "plan", "budget_text", "uses", "state", "start_at", "end_at")
    list_filter = (("kind", ChoicesDropdownFilter), "is_active", "audience", ("end_at", RangeDateFilter))
    search_fields = ("code", "plan__slug")
    list_select_related = ("plan",)
    raw_id_fields = ("plan",)
    actions = ["deactivate_promotions", "request_activation_promotions"]
    readonly_fields = ("budget_used", "spend_text", "uses_text", "margin_preview")
    ordering = ("code",)

    def get_fieldsets(self, request, obj=None):
        return [(_("Promotion"), {"fields": ("code", "kind", "value", "is_active", "plan", "audience", "months",
                                             "requires", "addon_slug", "needs_payment_method")}),
                (_("Limits and budget"), {"fields": ("max_redemptions", "per_user_limit", "budget_cap", "budget_used",
                                                     "spend_text", "uses_text", "start_at", "end_at")}),
                (_("Discount and margin per plan price"), {"fields": ("margin_preview",)})]

    @display(description=_("State"), label={"on": "success", "off": "danger"})
    def state(self, obj):
        return "on" if obj.is_active else "off"

    @display(description=_("Budget (spent or reserved / cap)"))
    def budget_text(self, obj):
        spent = promotions.promotion_spend(obj)
        cap = admin_pages.money(obj.budget_cap) if obj.budget_cap else _("no cap")
        return f"{admin_pages.money(spent)} / {cap}"

    @display(description=_("Spent or reserved"))
    def spend_text(self, obj):
        return admin_pages.money(promotions.promotion_spend(obj)) if obj.pk else "-"

    @display(description=_("Redemptions counted now"))
    def uses_text(self, obj):
        return promotions.promotion_uses(obj) if obj.pk else 0

    @display(description=_("Uses"))
    def uses(self, obj):
        return promotions.promotion_uses(obj)

    @display(description=_("Discount and margin per plan price"))
    def margin_preview(self, obj):
        if not obj.pk:
            return _("Save the promotion to see what it does to each plan price.")
        data = promotion_margin.preview(obj)
        if not data["rows"]:
            return data["note"]
        body = mark_safe("".join(format_html(
            "<tr><td>{} / {}</td><td>{}</td><td>{}</td><td>{}</td><td>{}%</td></tr>",
            r["plan"], r["interval"], admin_pages.money(r["list_price"]), admin_pages.money(r["discount_amount"]),
            admin_pages.money(r["discounted_price"]), r["margin_kept_percent"]) for r in data["rows"]))
        warn = format_html("<p><strong>{}</strong></p>", _("Above the allowed maximum discount of %(m)s%%.")
                           % {"m": data["max_discount_percent"]}) if data["exceeds_max"] else ""
        return format_html('{}<table class="usam-table"><tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr>'
                           "{}</table>", warn, _("Plan"), _("List price"), _("Discount"), _("After discount"),
                           _("Net kept"), body)

    def save_model(self, request, obj, form, change):
        wants_on = obj.is_active
        was_on = bool(change and Promotion.objects.filter(pk=obj.pk, is_active=True).exists())
        if wants_on and not was_on:
            obj.is_active = False  # a mass promotion: a second approver switches it on
        super().save_model(request, obj, form, change)
        if wants_on and not was_on:
            req = admin_pages.request_activation(request, "promotion", obj)
            messages.info(request, _("Switching on promotion %(code)s needs a second approver (request #%(id)s).")
                          % {"code": obj.code, "id": req.pk})

    @admin.action(description=_("Switch off selected promotions"))
    def deactivate_promotions(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return
        messages.success(request, _("%(n)s promotion(s) switched off.") % {"n": queryset.update(is_active=False)})

    @admin.action(description=_("Ask to switch on selected promotions (second approver)"))
    def request_activation_promotions(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return
        for p in queryset.filter(is_active=False):
            problem = promotion_margin.activation_problem(p.kind, p.value, p)
            if problem:
                messages.error(request, f"{p.code}: {problem}")
                continue
            req = admin_pages.request_activation(request, "promotion", p)
            messages.success(request, _("%(code)s: approval request #%(id)s created.") % {"code": p.code, "id": req.pk})


@admin.register(PromotionRedemption)
class PromotionRedemptionAdmin(ModelAdmin):
    list_display = ("promotion", "user", "order", "discount_text", "created_at")
    search_fields = ("promotion__code", "user__email", "order__reference")
    list_select_related = ("promotion", "user", "order")
    raw_id_fields = ("promotion", "user", "order")
    date_hierarchy = "created_at"

    @display(description=_("Counted against budget"))
    def discount_text(self, obj):
        return admin_pages.money(obj.discount_amount)


# ── bundles (07-4.3) ──────────────────────────────────────────────────────────

class BundleItemInline(TabularInline):
    """Inlines do not pass through the parent's role shim, so they check the pricing code themselves."""

    model = BundleItem
    extra = 1
    raw_id_fields = ("package",)

    def has_view_permission(self, request, obj=None):
        return True

    def has_add_permission(self, request, obj=None):
        return _role_ok(request, "pricing.manage")

    has_change_permission = has_delete_permission = has_add_permission


@admin.register(Bundle)
class BundleAdmin(ModelAdmin):
    list_display = ("slug", "name_en", "price_text", "item_count", "is_active")
    list_filter = ("is_active", "currency")
    search_fields = ("slug", "name_en", "name_ar")
    inlines = [BundleItemInline]

    @display(description=_("Price"), ordering="price_amount")
    def price_text(self, obj):
        return admin_pages.money(obj.price_amount, obj.currency)

    @display(description=_("Items"))
    def item_count(self, obj):
        return obj.items.count()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        bundle = form.instance
        if bundle.is_active and not bundle.items.exists():  # an empty bundle must never be on sale
            Bundle.objects.filter(pk=bundle.pk).update(is_active=False)
            messages.warning(request, _("A bundle needs at least one package. It was left switched off."))


@admin.register(BundleItem)
class BundleItemAdmin(ModelAdmin):
    list_display = ("bundle", "package", "quantity")
    search_fields = ("bundle__slug", "package__slug")
    raw_id_fields = ("bundle", "package")


class AddonSpecForm(forms.ModelForm):
    class Meta:
        model = AddonSpec
        fields = ("package", "grants_json", "duration_days", "name_ar")

    def clean_grants_json(self):
        from .models import Feature

        value = self.cleaned_data["grants_json"]
        if not isinstance(value, dict) or not value:
            raise ValidationError(_("Give an object like {\"feature_key\": 5}."))
        known = set(Feature.objects.filter(key__in=list(value)).values_list("key", flat=True))
        for key, amount in value.items():
            if key not in known:
                raise ValidationError(_("Unknown feature: %(k)s.") % {"k": key})
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                raise ValidationError(_("%(k)s: a positive whole number.") % {"k": key})
        return value


@admin.register(AddonSpec)
class AddonSpecAdmin(ModelAdmin):
    form = AddonSpecForm
    list_display = ("package", "grants_json", "duration_days")
    search_fields = ("package__slug", "package__name")
    raw_id_fields = ("package",)


# ── pricing settings (VAT, AI credit weights, discount cap, refund threshold, referral program) ──

class PricingSettingForm(forms.ModelForm):
    class Meta:
        model = PricingSetting
        fields = ("key", "value_json")

    def clean(self):
        data = super().clean()
        key = data.get("key") or self.instance.key  # the key is read-only on an existing row
        if key and data.get("value_json") is not None:
            try:
                data["value_json"] = admin_pages.clean_setting(key, data["value_json"])
            except ValueError as e:
                self.add_error("value_json", str(e))
        return data


@admin.register(PricingSetting)
class PricingSettingAdmin(ModelAdmin):
    form = PricingSettingForm
    list_display = ("key", "value_json", "updated_by", "updated_at")
    search_fields = ("key",)
    readonly_fields = ("updated_by", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        return ("key", "updated_by", "updated_at") if obj else ("updated_by", "updated_at")

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        from apps.core import admin_sensitive

        if obj.key in admin_sensitive.PAYMENT_SETTING_KEYS:
            # Spec 6.4: payment settings change only after a second person approves. The stored value stays as it is.
            wanted = obj.value_json
            current = PricingSetting.objects.filter(key=obj.key).values_list("value_json", flat=True).first()
            if wanted != current:
                obj.value_json = current if current is not None else {}
                req = admin_sensitive.request_payment_setting(request, obj.key, wanted)
                if req is not None:
                    messages.info(request, _("This payment setting needs a second approver (request #%(id)s).")
                                  % {"id": req.pk}, fail_silently=True)
            super().save_model(request, obj, form, change)
            return
        if obj.key == "referral_program" and (obj.value_json or {}).get("enabled"):
            before = PricingSetting.objects.filter(key=obj.key).values_list("value_json", flat=True).first() or {}
            if not before.get("enabled"):  # switching the program on is a mass promotion
                from apps.core import approvals

                wanted = dict(obj.value_json)
                obj.value_json = {**wanted, "enabled": False}
                req = approvals.create_request(
                    user=request.user, action="pricing.promotion_activate",
                    payload={"model": "referral", "value": wanted},
                    summary="Switch on the referral program. Requested in the admin", request=request)
                messages.info(request, _("Switching on the referral program needs a second approver (request #%(id)s).")
                              % {"id": req.pk})
        super().save_model(request, obj, form, change)


# ── trials, referrals, student verification (07-4.4) ──────────────────────────

@admin.register(Subscription)
class SubscriptionAdmin(ModelAdmin):
    list_display = ("subject_type", "subject_id", "plan", "status_badge", "price_version", "current_period_start",
                    "current_period_end", "cancel_at_period_end")
    list_filter = (("status", ChoicesDropdownFilter), ("subject_type", ChoicesDropdownFilter), "cancel_at_period_end",
                   ("current_period_end", RangeDateFilter))
    search_fields = ("subject_id", "plan__slug", "order__reference")
    list_select_related = ("plan",)
    raw_id_fields = ("plan", "price", "order")
    actions = ["expire_due_trials"]

    @display(description=_("Status"), label=_labels("active", "trial", "past_due", "cancelled", "expired"))
    def status_badge(self, obj):
        return obj.status

    @admin.action(description=_("End every trial whose period is over"))
    def expire_due_trials(self, request, queryset):
        if _deny(request, "finance.manage"):
            return
        messages.success(request, _("%(n)s trial(s) ended.") % {"n": promotions.expire_trials()})


@admin.register(StudentVerification)
class StudentVerificationAdmin(ModelAdmin):
    list_display = ("user", "institution", "status_badge", "evidence", "decided_by", "decided_at", "expires_at")
    list_filter = (("status", ChoicesDropdownFilter),)
    search_fields = ("user__email", "institution")
    list_select_related = ("user", "decided_by")
    raw_id_fields = ("user", "decided_by")
    actions = ["approve_students", "reject_students"]

    @display(description=_("Status"), label=_labels("pending", "approved", "rejected"))
    def status_badge(self, obj):
        return obj.status

    @display(description=_("Evidence"))
    def evidence(self, obj):
        if student_evidence.path_for(obj.evidence_ref) is None:
            return "-"
        try:
            return format_html('<a href="{}">{}</a>', reverse("admin:payments_student_evidence", args=[obj.uuid]),
                               _("Download (audited)"))
        except NoReverseMatch:
            return "-"

    def _decide(self, request, queryset, approve):
        if _deny(request, "pricing.manage"):
            return
        for v in queryset.filter(status="pending"):
            try:
                promotions.decide_student_verification(v, approve, request.user, _decide_note(request))
            except promotions.PromotionError as e:
                messages.error(request, f"{v.user_id}: {e.reason}")
        messages.success(request, _("Decisions saved."))

    @admin.action(description=_("Approve selected student verifications"))
    def approve_students(self, request, queryset):
        self._decide(request, queryset, True)

    @admin.action(description=_("Reject selected student verifications"))
    def reject_students(self, request, queryset):
        self._decide(request, queryset, False)


@admin.register(ReferralCode)
class ReferralCodeAdmin(ModelAdmin):
    list_display = ("code", "user", "created_at")
    search_fields = ("code", "user__email")
    raw_id_fields = ("user",)


@admin.register(Referral)
class ReferralAdmin(ModelAdmin):
    list_display = ("referrer", "referee", "status_badge", "rewarded_at", "qualifying_order", "note")
    list_filter = (("status", ChoicesDropdownFilter),)
    search_fields = ("referrer__email", "referee__email")
    list_select_related = ("referrer", "referee", "qualifying_order")
    raw_id_fields = ("referrer", "referee", "qualifying_order")
    actions = ["reject_referrals", "reward_referral"]

    @display(description=_("Status"), label=_labels("pending", "rewarded", "rejected"))
    def status_badge(self, obj):
        return obj.status

    @admin.action(description=_("Reward a missed referral (select one)"))
    def reward_referral(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return None
        if queryset.count() != 1:
            messages.error(request, _("Select exactly one referral."))
            return None
        return redirect(reverse("admin:payments_referral_reward", args=[queryset.first().pk]))

    @admin.action(description=_("Reject selected pending referrals (abuse)"))
    def reject_referrals(self, request, queryset):
        if _deny(request, "pricing.manage"):
            return
        n = queryset.filter(status=Referral.Status.PENDING).update(
            status=Referral.Status.REJECTED, note=_decide_note(request)[:200], updated_at=timezone.now())
        messages.success(request, _("%(n)s referral(s) rejected.") % {"n": n})


# ── refunds (07-6.1) ──────────────────────────────────────────────────────────

@admin.register(RefundRequest)
class RefundRequestAdmin(ModelAdmin):
    list_display = ("reference", "payment", "amount_text", "status_badge", "requested_by", "approved_by", "created_at")
    list_filter = (("status", ChoicesDropdownFilter), ("created_at", RangeDateFilter))
    search_fields = ("reference", "payment__reference", "requested_by__email")
    list_select_related = ("payment", "requested_by", "approved_by")
    actions = ["approve_requests", "reject_requests"]

    @display(description=_("Amount"), ordering="amount")
    def amount_text(self, obj):
        return admin_pages.money(obj.amount, obj.currency)

    @display(description=_("Status"), label=_labels("pending", "approved", "rejected"))
    def status_badge(self, obj):
        return obj.status

    def _decide(self, request, queryset, decision):
        if _deny(request, "finance.manage"):
            return
        for req in queryset.filter(status=RefundRequest.Status.PENDING):
            try:
                admin_pages.decide_refund_request(request, req, decision, _decide_note(request))
            except ValueError as e:  # includes: the approver is the requester (two-person rule)
                messages.error(request, f"{req.reference}: {e}")
            except Exception as e:  # provider failure: the request stays pending and the service audited it
                messages.error(request, f"{req.reference}: {e}")

    @admin.action(description=_("Approve and run the refund (a different person than the requester)"))
    def approve_requests(self, request, queryset):
        self._decide(request, queryset, "approve")

    @admin.action(description=_("Reject selected refund requests"))
    def reject_requests(self, request, queryset):
        self._decide(request, queryset, "reject")


# ── records that are read-only (the role layer blocks every write) ────────────

class InvoiceItemInline(_ReadOnlyInline, TabularInline):
    model = InvoiceItem


@admin.register(InvoiceItem)
class InvoiceItemAdmin(ModelAdmin):
    list_display = ("invoice", "description", "quantity", "unit_amount", "amount")
    search_fields = ("invoice__reference", "description")
    raw_id_fields = ("invoice",)


@admin.register(AddonPurchase)
class AddonPurchaseAdmin(ModelAdmin):
    list_display = ("subject_type", "subject_id", "package", "starts_at", "expires_at", "revoked_at", "order")
    list_filter = (("subject_type", ChoicesDropdownFilter),)
    search_fields = ("subject_id", "package__slug", "order__reference")
    raw_id_fields = ("package", "order")


@admin.register(UsageCounter)
class UsageCounterAdmin(ModelAdmin):
    list_display = ("subject_type", "subject_id", "feature", "period_start", "used")
    list_filter = (("subject_type", ChoicesDropdownFilter), "feature")
    search_fields = ("subject_id", "feature__key")
    raw_id_fields = ("feature",)
    date_hierarchy = "period_start"


@admin.register(EntitlementShadowCount)
class EntitlementShadowCountAdmin(ModelAdmin):
    """Spec 14 T2 report: what plan limits WOULD have refused while shadow mode is on. Read-only.

    Filter by feature, plan, reason and day; the totals line above the list sums the rows shown.
    """

    list_display = ("day", "feature_key", "plan_slug", "reason", "subject_type", "count")
    list_filter = ("reason", ("subject_type", ChoicesDropdownFilter), ("day", RangeDateFilter), "feature_key",
                   "plan_slug")
    search_fields = ("feature_key", "plan_slug")
    date_hierarchy = "day"
    ordering = ("-day", "-count")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context=extra_context)
        try:
            qs = response.context_data["cl"].queryset
        except (AttributeError, KeyError):
            return response
        response.context_data["subtitle"] = shadow_totals_line(qs)
        return response


SHADOW_MODE_WORDS = {"off": ("off", "مطفأ"), "shadow": ("watch only", "مراقبة فقط"), "enforce": ("enforced", "مفعّل")}


def shadow_totals_line(qs) -> str:
    """Bilingual line above the shadow report: mode, total refused requests, top features by their names."""
    from django.db.models import Sum

    from . import entitlements
    from .models import Feature

    total = qs.aggregate(total=Sum("count"))["total"] or 0
    top = list(qs.values("feature_key").annotate(total=Sum("count")).order_by("-total")[:10])
    names = {f.key: (f.label_en or f.key, f.label_ar or f.label_en or f.key)
             for f in Feature.objects.filter(key__in=[t["feature_key"] for t in top])}
    en_mode, ar_mode = SHADOW_MODE_WORDS.get(entitlements.mode(), ("off", "مطفأ"))
    en_top = ", ".join(f"{names.get(t['feature_key'], (t['feature_key'],) * 2)[0]} {t['total']}" for t in top)
    ar_top = "، ".join(f"{names.get(t['feature_key'], (t['feature_key'],) * 2)[1]} {t['total']}" for t in top)
    en = f"Plan limits: {en_mode}. Requests that would be refused in this view: {total}. Top: {en_top or '-'}."
    ar = f"حدود الباقات: {ar_mode}. الطلبات التي كانت ستُمنع هنا: {total}. الأكثر: {ar_top or '-'}."
    return f"{en} | {ar}"


# ── existing finance records ──────────────────────────────────────────────────

def _timeline_link(reference):
    try:
        return format_html('<a href="{}?q={}">{}</a>', reverse("admin:payments_transactions"), reference,
                           _("Timeline"))
    except NoReverseMatch:
        return "-"


@admin.register(AdjustmentRequest)
class AdjustmentRequestAdmin(ModelAdmin):
    list_display = ("reference", "status", "amount", "currency", "account_code", "requested_by", "approved_by", "created_at")
    list_filter = ("status", "currency", "platform_code")
    search_fields = ("reference", "reason")
    readonly_fields = ("reference", "ledger_transaction", "resolved_at")


@admin.register(Order)
class OrderAdmin(ModelAdmin):
    list_display = ("reference", "platform_code", "product_code", "user", "company", "package", "total", "currency",
                    "status", "created_at", "timeline")
    list_filter = (("status", ChoicesDropdownFilter), "platform_code", "product_code", "currency",
                   ("created_at", RangeDateFilter))
    search_fields = ("reference", "user__email")
    list_select_related = ("user", "company", "package")
    readonly_fields = ("reference",)
    date_hierarchy = "created_at"

    @display(description=_("Timeline"))
    def timeline(self, obj):
        return _timeline_link(obj.reference)


@admin.register(Payment)
class PaymentAdmin(ModelAdmin):
    list_display = ("reference", "order", "amount", "currency", "status", "provider", "created_at", "timeline")
    list_filter = (("status", ChoicesDropdownFilter), "provider", "currency", "platform_code",
                   ("created_at", RangeDateFilter))
    search_fields = ("reference", "provider_reference", "order__reference")
    list_select_related = ("order",)
    readonly_fields = ("reference",)
    date_hierarchy = "created_at"

    @display(description=_("Timeline"))
    def timeline(self, obj):
        return _timeline_link(obj.reference)


@admin.register(PaymentAttempt)
class PaymentAttemptAdmin(ModelAdmin):
    list_display = ("payment", "provider", "succeeded", "http_status", "created_at")
    list_filter = ("provider", "succeeded")
    list_select_related = ("payment",)
    exclude = ("request_payload", "response_payload")  # payloads hold successIndicator; never shown


@admin.register(Invoice)
class InvoiceAdmin(ModelAdmin):
    list_display = ("reference", "order", "status", "total", "currency", "issued_at")
    list_filter = ("status", "currency")
    search_fields = ("reference", "order__reference")
    list_select_related = ("order",)
    inlines = [InvoiceItemInline]


@admin.register(Refund)
class RefundAdmin(ModelAdmin):
    list_display = ("reference", "payment", "amount", "currency", "status", "created_at")
    list_filter = ("status", "currency")
    search_fields = ("reference", "provider_reference", "payment__reference")
    list_select_related = ("payment",)


@admin.register(WebhookEvent)
class WebhookEventAdmin(ModelAdmin):
    """Read-only list of every inbound gateway webhook (M-9.7). The raw payload is never shown."""

    list_display = ("provider", "provider_event_id", "event_type", "status_badge", "signature_valid", "received_at",
                    "processed_at")
    list_filter = ("provider", ("status", ChoicesDropdownFilter), "signature_valid", ("received_at", RangeDateFilter))
    search_fields = ("provider_event_id", "correlation_id", "event_type")
    date_hierarchy = "received_at"

    @display(description=_("Status"), label=_labels("received", "verified", "processed", "failed", "ignored"))
    def status_badge(self, obj):
        return obj.status


@admin.register(FinancialAuditLog)
class FinancialAuditLogAdmin(ModelAdmin):
    list_display = ("action", "entity_type", "entity_ref", "actor", "created_at")
    list_filter = ("action", "entity_type")
    search_fields = ("entity_ref", "correlation_id")
    readonly_fields = ("action", "entity_type", "entity_ref", "before", "after", "context", "actor", "created_at")


@admin.register(LedgerAccount)
class LedgerAccountAdmin(ModelAdmin):
    list_display = ("code", "name", "kind", "currency", "is_active", "balance")
    list_filter = ("kind", "currency", "is_active")
    search_fields = ("code", "name")


@admin.register(LedgerTransaction)
class LedgerTransactionAdmin(ModelAdmin):
    list_display = ("reference", "platform_code", "description", "created_at", "is_balanced")
    search_fields = ("reference", "idempotency_key")
    readonly_fields = ("reference", "idempotency_key")


@admin.register(LedgerEntry)
class LedgerEntryAdmin(ModelAdmin):
    list_display = ("transaction", "account", "amount", "currency", "created_at")
    list_filter = ("currency",)


@admin.register(IdempotencyKey)
class IdempotencyKeyAdmin(ModelAdmin):
    list_display = ("scope", "key", "result_ref", "created_at")
    list_filter = ("scope",)
    search_fields = ("key", "result_ref")


# ── legacy entitlement tables (core app), registered here when nothing else did ──

def _register_core_subscriptions():
    from apps.core.models import CompanySubscription, SubscriptionPlan, UserSubscription

    if not admin.site.is_registered(SubscriptionPlan):
        @admin.register(SubscriptionPlan)
        class SubscriptionPlanAdmin(ModelAdmin):
            list_display = ("name", "job_posting_limit", "candidate_search_limit", "seat_limit",
                            "ai_features_enabled", "is_active")
            list_filter = ("is_active", "ai_features_enabled")
            search_fields = ("name",)

    if not admin.site.is_registered(UserSubscription):
        @admin.register(UserSubscription)
        class UserSubscriptionAdmin(ModelAdmin):
            list_display = ("user", "plan", "status", "started_at")
            list_filter = ("status", "plan")
            search_fields = ("user__email", "plan__name")
            list_select_related = ("user", "plan")
            raw_id_fields = ("user",)

    if not admin.site.is_registered(CompanySubscription):
        @admin.register(CompanySubscription)
        class CompanySubscriptionAdmin(ModelAdmin):
            list_display = ("company", "plan", "status", "started_at")
            list_filter = ("status", "plan")
            search_fields = ("company__name", "plan__name")
            list_select_related = ("company", "plan")
            raw_id_fields = ("company",)


_register_core_subscriptions()

# Plan x feature matrix and grants pages.
from . import admin_plan_changes  # noqa: E402,F401
from . import admin_matrix  # noqa: E402,F401
from . import admin_coupons  # noqa: E402,F401

from . import admin_pay2  # noqa: E402,F401
