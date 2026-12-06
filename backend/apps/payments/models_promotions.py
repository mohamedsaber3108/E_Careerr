"""
Spec 07 task 1 (part 3): promotions, bundles, referrals and student verification (tables only).

The rules that use them (coupon stacking, trial expiry, referral rewards, the verification flow)
belong to spec 07 task 7. Every row starts inactive, so nothing here changes a price by itself.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.core.models import UUIDModel


class Promotion(UUIDModel):
    class Kind(models.TextChoices):
        PERCENT = "percent", "Percent off"
        FIXED = "fixed", "Fixed amount off"
        TRIAL = "trial", "Free trial"
        FREE_ADDON = "free_addon", "Free add-on"

    code = models.CharField(max_length=40, unique=True)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    value = models.BigIntegerField(default=0, help_text="Percent, minor units or trial days")
    audience = models.CharField(max_length=12, blank=True)
    plan = models.ForeignKey("payments.Plan", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    months = models.PositiveIntegerField(default=0)
    max_redemptions = models.PositiveIntegerField(default=0, help_text="0 = unlimited")
    per_user_limit = models.PositiveIntegerField(default=1)
    budget_cap = models.BigIntegerField(default=0, help_text="Minor units, 0 = no cap")
    budget_used = models.BigIntegerField(default=0)
    requires = models.CharField(max_length=40, blank=True,
                                help_text="student_verification, lapsed_30_days or company_verified")
    addon_slug = models.CharField(max_length=80, blank=True, help_text="Package slug given by a free_addon promotion")
    needs_payment_method = models.BooleanField(default=False, help_text="Trials: false means nothing is asked at sign-up")
    start_at = models.DateTimeField(null=True, blank=True)
    end_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = "payments_promotion"

    def __str__(self):
        return self.code


class PromotionRedemption(UUIDModel):
    """One use of a Promotion by a user. Counts toward max_redemptions, per_user_limit and the budget cap."""

    promotion = models.ForeignKey(Promotion, on_delete=models.CASCADE, related_name="redemptions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    order = models.ForeignKey("payments.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    discount_amount = models.BigIntegerField(default=0, help_text="Minor units counted against the budget")

    class Meta:
        db_table = "payments_promotionredemption"
        indexes = [models.Index(fields=["promotion", "user"])]


class Bundle(UUIDModel):
    slug = models.SlugField(max_length=80, unique=True)
    name_en = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120, blank=True)
    price_amount = models.BigIntegerField(help_text="Minor units")
    currency = models.CharField(max_length=3, default="EGP")
    is_active = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = "payments_bundle"


class BundleItem(UUIDModel):
    bundle = models.ForeignKey(Bundle, on_delete=models.CASCADE, related_name="items")
    package = models.ForeignKey("payments.Package", on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "payments_bundleitem"


class CouponRedemption(UUIDModel):
    coupon = models.ForeignKey("payments.Coupon", on_delete=models.CASCADE, related_name="redemptions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    order = models.ForeignKey("payments.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    discount_amount = models.BigIntegerField(default=0)

    class Meta:
        db_table = "payments_couponredemption"
        indexes = [models.Index(fields=["coupon", "user"])]
        constraints = [
            models.UniqueConstraint(fields=["coupon", "order"], condition=models.Q(order__isnull=False),
                                    name="payments_couponredemption_once_per_order"),
        ]


class Referral(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        REWARDED = "rewarded", "Rewarded"
        REJECTED = "rejected", "Rejected"

    referrer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    referee = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    rewarded_at = models.DateTimeField(null=True, blank=True)
    qualifying_order = models.ForeignKey("payments.Order", null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+")
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "payments_referral"


class ReferralCode(UUIDModel):
    """The code a user shares. One per user, created on first request."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=16, unique=True)

    class Meta:
        db_table = "payments_referralcode"


class StudentVerification(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    institution = models.CharField(max_length=200)
    evidence_ref = models.CharField(max_length=300, blank=True, help_text="Reference to an uploaded document, not the file")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "payments_studentverification"
