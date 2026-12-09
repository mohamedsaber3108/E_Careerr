"""Email & Invitations Center models (owner order 2026-12-08). Everything here is additive to apps/emails.

* EmailProviderConfig  sending settings: Amazon SES first, SMTP as backup. Credentials are encrypted and write-only.
* EmailContact         people who are not (yet) users: address, language, tags, consent and source.
* ContactImportBatch   a pasted or uploaded list, kept between the preview and the confirm step.
* CenterTemplate       invitation, welcome, re-activation, job alert and announcement mail in English and Arabic.
* CenterCampaign       audience + template + language, sent in batches.
* CenterRecipient      one row per person per message: the tracking record (sent ... unsubscribed).
* CenterInvitation     a signed sign-up invitation by email.
* SesEvent             one row per SNS notification already handled (idempotency).
"""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from encrypted_model_fields.fields import EncryptedCharField

LANGUAGES = [("en", _("English")), ("ar", _("Arabic"))]


class EmailProviderConfig(models.Model):
    SES, SMTP = "ses", "smtp"
    KINDS = [(SES, "Amazon SES"), (SMTP, "SMTP")]

    kind = models.CharField(max_length=10, choices=KINDS, unique=True)
    priority = models.PositiveSmallIntegerField(default=1, help_text="1 is tried first; the other one is the backup.")
    is_active = models.BooleanField(default=False)
    from_email = models.EmailField(blank=True)
    from_name = models.CharField(max_length=100, blank=True)
    reply_to = models.EmailField(blank=True)
    daily_cap = models.PositiveIntegerField(default=500, help_text="Most messages this provider sends per day.")
    ses_region = models.CharField(max_length=30, blank=True)
    smtp_host = models.CharField(max_length=200, blank=True)
    smtp_port = models.PositiveIntegerField(default=587)
    smtp_use_tls = models.BooleanField(default=True)
    # Write-only: never rendered back. SES: access key id + secret. SMTP: user name + password.
    access_id_enc = EncryptedCharField(max_length=255, blank=True)
    secret_enc = EncryptedCharField(max_length=255, blank=True)
    secret_last4 = models.CharField(max_length=4, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True)
    last_test_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["priority", "kind"]
        verbose_name = "Sending provider"
        verbose_name_plural = "Sending providers"

    def __str__(self):
        return self.get_kind_display()


class EmailContact(models.Model):
    ACTIVE, UNSUBSCRIBED, BOUNCED, COMPLAINED = "active", "unsubscribed", "bounced", "complained"
    STATUSES = [(ACTIVE, _("Active")), (UNSUBSCRIBED, _("Unsubscribed")), (BOUNCED, _("Bounced")),
                (COMPLAINED, _("Complained"))]

    email = models.EmailField(unique=True)  # stored lower case
    name = models.CharField(max_length=150, blank=True)
    language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    tags = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=15, choices=STATUSES, default=ACTIVE, db_index=True)
    source = models.CharField(max_length=120, blank=True, help_text="Where the address came from.")
    consent_given = models.BooleanField(default=False, help_text="The person agreed to receive this mail.")
    consent_at = models.DateTimeField(null=True, blank=True)
    consent_note = models.CharField(max_length=200, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Email contact"
        verbose_name_plural = "Email contacts"

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)


class ContactImportBatch(models.Model):
    PREVIEWED, COMMITTED, DISCARDED = "previewed", "committed", "discarded"
    STATUSES = [(PREVIEWED, _("Previewed")), (COMMITTED, _("Committed")), (DISCARDED, _("Discarded"))]

    status = models.CharField(max_length=12, choices=STATUSES, default=PREVIEWED)
    filename = models.CharField(max_length=200, blank=True)
    rows = models.JSONField(default=list)      # valid rows only: email, name, language, tags
    errors = models.JSONField(default=list)    # {"line", "value", "reason"}
    duplicates = models.PositiveIntegerField(default=0)
    tags = models.JSONField(default=list, blank=True)
    source = models.CharField(max_length=120, blank=True)
    consent_given = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    added = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]


class CenterTemplate(models.Model):
    INVITATION, WELCOME, REACTIVATION, JOB_ALERTS, ANNOUNCEMENT = (
        "invitation", "welcome", "reactivation", "job_alerts", "announcement")
    KINDS = [(INVITATION, _("Invitation")), (WELCOME, _("Welcome")), (REACTIVATION, _("Re-activation")),
             (JOB_ALERTS, _("Job alerts")), (ANNOUNCEMENT, _("Announcement"))]
    DRAFT, APPROVED = "draft", "approved"
    STATUSES = [(DRAFT, _("Draft")), (APPROVED, _("Approved"))]

    name = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=20, choices=KINDS, db_index=True)
    subject_en = models.CharField(max_length=200)
    subject_ar = models.CharField(max_length=200, blank=True)  # one language is enough: clean() checks that
    body_en = models.TextField()
    body_ar = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT)
    is_ai_draft = models.BooleanField(default=False)
    ai_model = models.CharField(max_length=120, blank=True)
    ai_brief = models.CharField(max_length=500, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_note = models.CharField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind", "name"]
        verbose_name = "Center template"
        verbose_name_plural = "Center templates"

    def __str__(self):
        return self.name


class CenterCampaign(models.Model):
    DRAFT, PENDING, SCHEDULED, SENDING, PAUSED, DONE, CANCELLED = (
        "draft", "pending_approval", "scheduled", "sending", "paused", "done", "cancelled")
    STATUSES = [(DRAFT, _("Draft")), (PENDING, _("Waiting for approval")), (SCHEDULED, _("Scheduled")),
                (SENDING, _("Sending")), (PAUSED, _("Paused")), (DONE, _("Done")), (CANCELLED, _("Cancelled"))]
    LANG_CHOICES = LANGUAGES + [("auto", _("Each person's language"))]

    name = models.CharField(max_length=150)
    template = models.ForeignKey(CenterTemplate, on_delete=models.PROTECT, related_name="campaigns")
    language = models.CharField(max_length=4, choices=LANG_CHOICES, default="auto")
    audience_tags = models.JSONField(default=list, blank=True)
    segment = models.ForeignKey("analytics.Segment", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="+")
    status = models.CharField(max_length=20, choices=STATUSES, default=DRAFT, db_index=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    per_minute = models.PositiveIntegerField(default=60)
    audience_size = models.PositiveIntegerField(default=0)
    approval = models.ForeignKey("core.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Center campaign"
        verbose_name_plural = "Center campaigns"

    def __str__(self):
        return self.name


class CenterRecipient(models.Model):
    PENDING, SENDING, SENT, FAILED, SKIPPED = "pending", "sending", "sent", "failed", "skipped"
    # SENDING: claimed by one worker for the moment between the claim and the answer of the provider.
    STATUSES = [(PENDING, _("Pending")), (SENDING, _("Sending")), (SENT, _("Sent")), (FAILED, _("Failed")),
                (SKIPPED, _("Skipped"))]

    campaign = models.ForeignKey(CenterCampaign, null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="recipients")
    contact = models.ForeignKey(EmailContact, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    email = models.EmailField()
    name = models.CharField(max_length=150, blank=True)
    language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING, db_index=True)
    reason = models.CharField(max_length=60, blank=True)
    provider = models.CharField(max_length=10, blank=True)
    message_id = models.CharField(max_length=200, blank=True, db_index=True)
    tracking_id = models.UUIDField(default=uuid.uuid4, unique=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)  # transient provider errors so far (retried, then failed)
    delivered_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    clicked_at = models.DateTimeField(null=True, blank=True)
    bounced_at = models.DateTimeField(null=True, blank=True)
    complained_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]
        indexes = [models.Index(fields=["campaign", "status"])]
        constraints = [models.UniqueConstraint(fields=["campaign", "email"], name="center_recipient_campaign_email_uniq")]

    def __str__(self):
        return f"{self.email} ({self.status})"


class CenterInvitation(models.Model):
    PENDING, ACCEPTED, EXPIRED, REVOKED = "pending", "accepted", "expired", "revoked"
    STATUSES = [(PENDING, _("Pending")), (ACCEPTED, _("Accepted")), (EXPIRED, _("Expired")), (REVOKED, _("Revoked"))]
    ROLES = [("candidate", _("Candidate")), ("company", _("Company"))]  # staff roles are never given by invitation

    email = models.EmailField(db_index=True)
    name = models.CharField(max_length=150, blank=True)
    language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    role = models.CharField(max_length=10, choices=ROLES, default="candidate")
    plan_slug = models.CharField(max_length=100, blank=True, help_text="Plan granted on sign-up (optional).")
    token = models.CharField(max_length=80, unique=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING, db_index=True)
    expires_at = models.DateTimeField()
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    accepted_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    recipient = models.ForeignKey(CenterRecipient, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    resend_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Invitation"
        verbose_name_plural = "Invitations"

    def __str__(self):
        return f"{self.email} ({self.status})"

    @property
    def is_expired(self):
        return self.status == self.PENDING and self.expires_at <= timezone.now()


class SesEvent(models.Model):
    sns_message_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=30)
    ses_message_id = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
