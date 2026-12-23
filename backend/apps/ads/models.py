"""Ads (FT-17): sponsored cards the admin controls completely. Everything starts OFF.

The owner's rules (2026-12-21), each enforced in code and covered by a test:
  * the admin decides where an ad may show (placements), how often (density), which creative shows, and for how long;
  * ads are OFF by default: the master switch `ads`, each placement, and each creative start off;
  * an ad never shows inside a CV, an interview, coding practice, an assessment, Rashid's chat, or the apply flow
    (FORBIDDEN_SURFACES: no placement can be made for them, and the API refuses them);
  * an ad is always labelled "Sponsored" in the page, and it is never a job: the link goes to the advertiser's own
    page, never to an intermediary job site (blocked domains are refused), and a job's Apply button is never replaced;
  * creatives are approved by an admin before they can show (status `active` needs an approver);
  * only counts are kept (impressions and clicks per creative, surface and day). No person is tracked.

This module holds the data and its rules. Serving is in `services.py`; the pages are in `frontend/src/components/ads`.
"""
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# Where an ad MAY be placed. Each is the page area under the content, never the content itself.
SURFACES = ("dashboard", "for_you", "jobs_list", "job_detail")
SURFACE_LABELS = {
    "dashboard": "Dashboard (below the main cards)",
    "for_you": "For You page (below the services)",
    "jobs_list": "Job list (below the results, never between them)",
    "job_detail": "Job page (below the job, never next to the Apply button)",
}
# Where an ad may NEVER be placed. Not a setting: nothing can enable these.
FORBIDDEN_SURFACES = (
    "cv", "resume", "cover_letter", "interview", "interviews", "coding_practice", "assessments",
    "rashid", "rashid_chat", "chat", "apply", "email",
)

MAX_IMAGE_BYTES = 1024 * 1024
BODY_MAX = 140
TITLE_MAX = 60
CTA_MAX = 24


def validate_image_size(image):
    if image and image.size > MAX_IMAGE_BYTES:
        raise ValidationError("The image must be 1 MB or smaller.")


def validate_target_url(value: str):
    """https only, a real host, and not an intermediary job site (the platform's blocked domains)."""
    parsed = urlparse(value or "")
    if parsed.scheme != "https" or not parsed.hostname or "." not in parsed.hostname:
        raise ValidationError("The link must be a full https address.")
    if parsed.username or parsed.password:
        raise ValidationError("The link must not contain a user name or password.")
    from apps.verification.models import is_blocked_domain

    if is_blocked_domain(parsed.hostname):
        raise ValidationError("This domain is on the blocked list (intermediary job sites cannot be advertised).")


class AdPlacement(models.Model):
    """One row per place an ad may show. The admin switches it on and sets how dense it is."""

    surface = models.CharField(max_length=20, unique=True, choices=[(s, SURFACE_LABELS[s]) for s in SURFACES])
    enabled = models.BooleanField(default=False, help_text="Off: nothing shows here.")
    max_per_view = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(3)],
        help_text="The most ads one page view shows here (1 to 3).")
    share_percent = models.PositiveSmallIntegerField(
        default=100, validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="Out of 100 page views, how many show an ad here. Lower is lighter.")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        ordering = ["surface"]

    def __str__(self):
        return self.surface


class AdCreative(models.Model):
    """One ad: the words in Arabic and English, an optional picture, the advertiser's page, where and when."""

    DRAFT, ACTIVE, PAUSED, ENDED = "draft", "active", "paused", "ended"
    STATUSES = [(DRAFT, "Draft"), (ACTIVE, "Active"), (PAUSED, "Paused"), (ENDED, "Ended")]
    LANG_BOTH, LANG_EN, LANG_AR = "both", "en", "ar"
    LANGUAGES = [(LANG_BOTH, "Arabic and English"), (LANG_EN, "English"), (LANG_AR, "Arabic")]

    advertiser_name = models.CharField(max_length=120)
    title_en = models.CharField(max_length=TITLE_MAX, blank=True)
    title_ar = models.CharField(max_length=TITLE_MAX, blank=True)
    body_en = models.CharField(max_length=BODY_MAX, blank=True)
    body_ar = models.CharField(max_length=BODY_MAX, blank=True)
    cta_en = models.CharField("Button text (English)", max_length=CTA_MAX, blank=True)
    cta_ar = models.CharField("Button text (Arabic)", max_length=CTA_MAX, blank=True)
    image = models.ImageField(upload_to="ads/%Y/%m/", null=True, blank=True, validators=[validate_image_size],
                              help_text="Optional. JPG, PNG or WebP, 1 MB or smaller.")
    image_alt_en = models.CharField(max_length=120, blank=True)
    image_alt_ar = models.CharField(max_length=120, blank=True)
    target_url = models.URLField(max_length=500, validators=[validate_target_url])
    language = models.CharField(max_length=4, choices=LANGUAGES, default=LANG_BOTH)
    surfaces = models.JSONField(default=list, blank=True, help_text="Places this ad may show (see Placements).")
    weight = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(10)],
                                              help_text="A higher number shows more often next to other ads.")
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=STATUSES, default=DRAFT, db_index=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.advertiser_name}: {self.title_en or self.title_ar}"

    def languages(self):
        return ("en", "ar") if self.language == self.LANG_BOTH else (self.language,)

    def clean(self):
        errors = {}
        for lang in self.languages():
            for field in ("title", "body", "cta"):
                if not getattr(self, f"{field}_{lang}", "").strip():
                    errors[f"{field}_{lang}"] = "Required for the languages this ad shows in."
        bad = [s for s in (self.surfaces or []) if s not in SURFACES]
        if not isinstance(self.surfaces, list) or bad:
            errors["surfaces"] = (
                "Allowed places: " + ", ".join(SURFACES) + ". Ads can never show in a CV, an interview, "
                "coding practice, an assessment, Rashid's chat or the apply flow.")
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "The end must be after the start."
        if self.status == self.ACTIVE and not self.approved_by_id:
            errors["status"] = "An admin must approve an ad before it can be active."
        if errors:
            raise ValidationError(errors)


class AdDailyStat(models.Model):
    """Counts only: how many times a creative showed and was clicked, per place and day. No user is stored."""

    creative = models.ForeignKey(AdCreative, on_delete=models.CASCADE, related_name="stats")
    day = models.DateField(db_index=True)
    surface = models.CharField(max_length=20)
    impressions = models.PositiveIntegerField(default=0)
    clicks = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-day"]
        constraints = [models.UniqueConstraint(fields=["creative", "day", "surface"], name="ads_stat_once")]
