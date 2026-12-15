"""
Spec 07 task 1 (part 2): who is on which plan, what they bought extra, what an admin gave them, what they used.

A subject is a user or a company: (subject_type, subject_id). The legacy `core.UserSubscription` and
`core.CompanySubscription` stay and are mirrored by the entitlement service, never removed.

Feature on/off overrides are NOT stored here: they use `core.FeatureOverride` (spec 01 task 4).
`Grant` carries what that model cannot: a plan, an extra limit, AI credits, an add-on, or a feature value.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import UUIDModel
from .models_catalogue import Feature, Plan, PlanPrice


class SubjectType(models.TextChoices):
    USER = "user", "User"
    COMPANY = "company", "Company"


class Subscription(UUIDModel):
    class Status(models.TextChoices):
        TRIAL = "trial", "Trial"
        ACTIVE = "active", "Active"
        PAST_DUE = "past_due", "Past due"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    subject_type = models.CharField(max_length=10, choices=SubjectType.choices)
    subject_id = models.CharField(max_length=64)
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    price = models.ForeignKey(PlanPrice, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    price_version = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    current_period_start = models.DateTimeField(default=timezone.now)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    order = models.ForeignKey("payments.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        db_table = "payments_subscription"
        indexes = [models.Index(fields=["subject_type", "subject_id", "status"])]
        ordering = ["-current_period_start"]


class AddonPurchase(UUIDModel):
    subject_type = models.CharField(max_length=10, choices=SubjectType.choices)
    subject_id = models.CharField(max_length=64)
    package = models.ForeignKey("payments.Package", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    grants_json = models.JSONField(default=dict, help_text="{feature_key: extra amount}")
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    order = models.ForeignKey("payments.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payments_addonpurchase"
        indexes = [models.Index(fields=["subject_type", "subject_id"])]


class Grant(UUIDModel):
    class Target(models.TextChoices):
        USER = "user", "One user"
        COMPANY = "company", "One company"
        SEGMENT = "segment", "Segment (audience:<name> or plan:<slug>)"
        ALL = "all", "Everyone"

    class Kind(models.TextChoices):
        PLAN = "plan", "Plan"
        FEATURE_OVERRIDE = "feature_override", "Feature value"
        EXTRA_LIMIT = "extra_limit", "Extra limit"
        AI_CREDITS = "ai_credits", "AI credits"
        ADDON = "addon", "Add-on"

    target_type = models.CharField(max_length=10, choices=Target.choices)
    target_id = models.CharField(max_length=64, blank=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    feature = models.ForeignKey(Feature, null=True, blank=True, on_delete=models.PROTECT, related_name="grants")
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT, related_name="grants")
    payload_json = models.JSONField(default=dict, blank=True, help_text="{value: ...} or {amount: n}")
    reason = models.CharField(max_length=300)
    expires_at = models.DateTimeField(null=True, blank=True)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payments_grant"
        indexes = [models.Index(fields=["target_type", "target_id"])]
        ordering = ["-created_at"]

    def is_live(self, now=None) -> bool:
        now = now or timezone.now()
        return self.revoked_at is None and (self.expires_at is None or self.expires_at > now)


class UsageCounter(UUIDModel):
    subject_type = models.CharField(max_length=10, choices=SubjectType.choices)
    subject_id = models.CharField(max_length=64)
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE, related_name="usage")
    period_start = models.DateField()
    used = models.BigIntegerField(default=0)

    class Meta:
        db_table = "payments_usagecounter"
        constraints = [
            models.UniqueConstraint(fields=["subject_type", "subject_id", "feature", "period_start"],
                                    name="payments_usagecounter_unique"),
        ]


class EntitlementShadowCount(UUIDModel):
    """Spec 14 T2: how many requests WOULD have been refused, per day, feature, plan and reason.

    Written only in shadow mode (switch `entitlements_shadow` on, `entitlements_enforced` off). Nobody is refused.
    No user ids are stored: the owner reads totals before approving prices and switching enforcement on.
    """

    day = models.DateField()
    feature_key = models.CharField(max_length=80)
    plan_slug = models.CharField(max_length=120, blank=True, default="")
    reason = models.CharField(max_length=32)
    subject_type = models.CharField(max_length=10, choices=SubjectType.choices)
    # Requests, not people: one account that hits a limit ten times counts 10.
    count = models.BigIntegerField(default=0, verbose_name="Refusals (requests) / مرات المنع (طلبات)")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments_entitlementshadowcount"
        ordering = ["-day", "-count"]
        constraints = [
            models.UniqueConstraint(fields=["day", "feature_key", "plan_slug", "reason", "subject_type"],
                                    name="payments_shadowcount_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.day} {self.feature_key} {self.plan_slug} {self.reason}: {self.count}"
