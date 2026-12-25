"""
Spec 07 task 1: pricing and feature catalogue (data, not code).

Feature  = one thing the code can gate (key, type, period, labels).
Plan     = what a customer is on; the matrix is PlanFeature rows.
PlanPrice = versioned price of a Plan, linked to the purchasable `Package` (the SKU).
PricingSetting = admin-editable numbers that are not per plan (AI credit weights, VAT).

Nothing here sets a live price by itself. Prices exist only as rows an admin creates or approves.
`core.SubscriptionPlan` stays the legacy plan for companies and is linked 1:1 (Plan.legacy_plan).
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import UUIDModel


class Feature(UUIDModel):
    class Type(models.TextChoices):
        BOOL = "bool", "On or off"
        LIMIT = "limit", "Limit (-1 unlimited, 0 not included)"
        ENUM = "enum", "Level"
        NUMBER = "number", "Number"

    class Period(models.TextChoices):
        NONE = "none", "No period (a standing cap or a switch)"
        MONTH = "month", "Per month"
        YEAR = "year", "Per year"

    class Audience(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        EMPLOYER = "employer", "Employer"
        BOTH = "both", "Both"

    key = models.SlugField(max_length=60, unique=True)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.BOOL)
    period = models.CharField(max_length=10, choices=Period.choices, default=Period.NONE)
    audience = models.CharField(max_length=12, choices=Audience.choices, default=Audience.BOTH)
    enum_values = models.JSONField(default=list, blank=True, help_text="Ordered low to high, for type enum")
    label_en = models.CharField(max_length=120)
    label_ar = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    gating_endpoints = models.JSONField(default=list, blank=True)
    legacy_field = models.CharField(max_length=60, blank=True, help_text="core.SubscriptionPlan field this maps to")
    is_active = models.BooleanField(default=True, db_index=True)
    group = models.CharField(max_length=20, blank=True, default="", help_text="Heading on the plans page")
    sort = models.PositiveIntegerField(default=0, help_text="Order inside its heading")

    class Meta:
        db_table = "payments_feature"
        ordering = ["key"]

    def __str__(self):
        return self.key


class Plan(UUIDModel):
    slug = models.SlugField(max_length=80, unique=True)
    name_en = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120, blank=True)
    audience = models.CharField(max_length=12, choices=Feature.Audience.choices[:2], default="individual", db_index=True)
    is_public = models.BooleanField(default=False, help_text="Shown on the public pricing page")
    is_custom = models.BooleanField(default=False)
    company = models.ForeignKey("jobs.Company", null=True, blank=True, on_delete=models.CASCADE,
                                related_name="custom_plans")
    legacy_plan = models.OneToOneField("core.SubscriptionPlan", null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="catalogue_plan")
    sort = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    tagline_en = models.CharField(max_length=200, blank=True, default="")
    tagline_ar = models.CharField(max_length=200, blank=True, default="")
    benefits = models.JSONField(default=list, blank=True, help_text="Feature keys shown on the plan card, best first")
    highlight = models.BooleanField(default=False, help_text="Shown as the suggested plan")
    admin_edited = models.BooleanField(default=False, help_text="Set when an admin edits it; the seed then skips it")

    class Meta:
        db_table = "payments_plan"
        ordering = ["audience", "sort", "slug"]

    def __str__(self):
        return self.slug


class PlanFeature(UUIDModel):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="plan_features")
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE, related_name="plan_features")
    value_json = models.JSONField(default=None, null=True, blank=True)
    source = models.CharField(max_length=40, blank=True, default="",
                              help_text="suggested_pending_owner_approval until an admin edits the cell, then admin")

    class Meta:
        db_table = "payments_planfeature"
        constraints = [models.UniqueConstraint(fields=["plan", "feature"], name="payments_planfeature_unique")]

    def __str__(self):
        return f"{self.plan_id}:{self.feature_id}={self.value_json!r}"


class PlanPrice(UUIDModel):
    """One price version. A change creates a new row; old rows stay for subscribers who keep their price."""

    INTERVALS = [("month", "Monthly"), ("quarter", "Quarterly"), ("year", "Yearly"), ("one_time", "One-time")]

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="prices")
    package = models.ForeignKey("payments.Package", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="plan_prices")
    interval = models.CharField(max_length=10, choices=INTERVALS)
    amount = models.BigIntegerField(help_text="Minor units (piastres)")
    currency = models.CharField(max_length=3, default="EGP")
    version = models.PositiveIntegerField(default=1)
    valid_from = models.DateTimeField(default=timezone.now)
    valid_to = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=False, help_text="Only an approved, active price can be sold")
    approved_at = models.DateTimeField(null=True, blank=True,
                                       help_text="Set when a second person approved it. With a future valid_from the price waits for that date.")
    grandfather_existing = models.BooleanField(
        default=True, help_text="On activation, current subscribers keep the price they signed up at. "
                                "Off: they move to this version.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        db_table = "payments_planprice"
        constraints = [
            models.UniqueConstraint(fields=["plan", "interval", "currency", "version"],
                                    name="payments_planprice_unique_ccy_version"),
            models.CheckConstraint(check=models.Q(amount__gte=0), name="payments_planprice_amount_gte0"),
        ]
        ordering = ["plan_id", "interval", "-version"]


class PricingSetting(models.Model):
    """Admin-editable numbers: key `ai_credit_weights` {action: weight}, key `vat` {rate_percent, ...}."""

    key = models.SlugField(max_length=60, unique=True)
    value_json = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        db_table = "payments_pricingsetting"


class AddonSpec(UUIDModel):
    """What an add-on `Package` gives: {feature_key: extra amount}, and for how long. The Package is the SKU."""

    package = models.OneToOneField("payments.Package", on_delete=models.CASCADE, related_name="addon_spec")
    grants_json = models.JSONField(default=dict, help_text="{feature_key: extra amount}")
    duration_days = models.PositiveIntegerField(null=True, blank=True, help_text="Blank: does not expire")
    name_ar = models.CharField(max_length=120, blank=True)

    class Meta:
        db_table = "payments_addonspec"
