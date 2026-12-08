"""Admin control plane, payments part 2 (master spec 8.3, 9.2, 9.4, 9.5): source codes, disputes, dunning, vouchers.

All four tables are new and additive. Nothing here changes an existing row or reference.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from encrypted_model_fields.fields import EncryptedTextField

from apps.core.models import UUIDModel

from .references import Category, generate_reference


class SourceCode(UUIDModel):
    """The small admin-managed list of valid order source codes (E, C, F, K, CM, M ...)."""

    code = models.CharField(max_length=10, unique=True)
    label = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "payments_source_code"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.label}"


class Dispute(UUIDModel):
    """A card dispute or chargeback raised against a payment. Entered by hand until a gateway sends them."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        EVIDENCE_SENT = "evidence_sent", "Evidence sent"
        WON = "won", "Won"
        LOST = "lost", "Lost"
        ACCEPTED = "accepted", "Accepted (not contested)"

    class Source(models.TextChoices):
        MANUAL = "manual", "Entered by hand"
        WEBHOOK = "webhook", "Gateway webhook"

    reference = models.CharField(max_length=40, unique=True, db_index=True)
    payment = models.ForeignKey("payments.Payment", on_delete=models.PROTECT, related_name="disputes")
    gateway_reference = models.CharField(max_length=200, blank=True, db_index=True)
    reason = models.CharField(max_length=200)
    amount = models.BigIntegerField(help_text="Minor units")
    currency = models.CharField(max_length=3, default="EGP")
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.OPEN, db_index=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)
    evidence_notes = models.TextField(blank=True)
    respond_by = models.DateTimeField(null=True, blank=True, db_index=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        db_table = "payments_dispute"
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        from .models import _keep_reference

        _keep_reference(self)
        if not self.reference:
            self.reference = generate_reference(self.payment.platform_code, Category.DISPUTE)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} [{self.status}]"


class DunningAttempt(UUIDModel):
    """One scheduled reminder/retry step for a past-due subscription."""

    class State(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        SENT = "sent", "Reminder sent"
        FAILED = "failed", "Could not send"
        RESOLVED = "resolved", "Resolved (renewed or ended)"

    subscription = models.ForeignKey("payments.Subscription", on_delete=models.CASCADE, related_name="dunning")
    step = models.PositiveSmallIntegerField()
    due_at = models.DateTimeField(db_index=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.SCHEDULED, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    # Card retry (saved gateway token). Blank charge_result = no charge was tried for this step.
    # started = the call was made and its answer is not recorded (never charged again; needs a human look).
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    charge_result = models.CharField(max_length=12, blank=True, default="", db_index=True)
    charge_order = models.ForeignKey("payments.Order", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    charge_note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "payments_dunning_attempt"
        ordering = ["due_at"]
        constraints = [models.UniqueConstraint(fields=["subscription", "step"], name="uniq_dunning_step")]


class PaymentMethodToken(UUIDModel):
    """A saved payment method, kept ONLY as the gateway's token reference (encrypted at rest). No card number,
    expiry secret or CVV is ever stored. Created only from a verified payment whose gateway result carried a token.
    Used by dunning (card retry) and only while PAYMENTS_ENABLED and the dunning switch are on."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_method_tokens")
    company = models.ForeignKey("jobs.Company", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    provider = models.CharField(max_length=40)
    token_ref = EncryptedTextField()
    brand = models.CharField(max_length=20, blank=True)
    last4 = models.CharField(max_length=4, blank=True)
    expiry_month = models.PositiveSmallIntegerField(null=True, blank=True)
    expiry_year = models.PositiveSmallIntegerField(null=True, blank=True)
    source_order = models.ForeignKey("payments.Order", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        db_table = "payments_payment_method_token"
        ordering = ["-created_at"]

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    def __str__(self):
        return f"{self.provider} {self.brand} ****{self.last4}".strip()


class CouponAssignment(UUIDModel):
    """A generated coupon code reserved for one user or one company. While a code has a live assignment, only
    the assignee can use it."""

    coupon = models.ForeignKey("payments.Coupon", on_delete=models.CASCADE, related_name="assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="+")
    company = models.ForeignKey("jobs.Company", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField(max_length=300)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payments_coupon_assignment"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                check=(models.Q(user__isnull=False, company__isnull=True)
                       | models.Q(user__isnull=True, company__isnull=False)),
                name="coupon_assignment_one_assignee"),
        ]
