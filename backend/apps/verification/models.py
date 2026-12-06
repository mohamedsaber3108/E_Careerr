from django.conf import settings
from django.db import models
from apps.core.models import UUIDModel


class VerificationResult(UUIDModel):
    """Stores the full verification outcome for a job listing."""

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("verified", "Verified"),
        ("rejected", "Rejected"),
        ("expired", "Expired"),
    ]

    job = models.OneToOneField(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="verification",
    )

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending", db_index=True)
    trust_score = models.FloatField(default=0.0, db_index=True)

    # Stage 1: ATS Fingerprinting
    ats_platform_detected = models.CharField(max_length=50, blank=True)
    ats_confidence = models.FloatField(default=0.0)

    # Stage 2: Redirect Resolution
    final_url = models.URLField(max_length=2000, blank=True)
    redirect_chain = models.JSONField(default=list)
    redirect_count = models.IntegerField(default=0)

    # Stage 3: Domain Verification
    domain_trust = models.FloatField(default=0.0)
    domain_matches_company = models.BooleanField(default=False)
    ssl_valid = models.BooleanField(default=False)

    # Stage 4: Legitimacy Scoring
    legitimacy_score = models.FloatField(default=0.0)
    legitimacy_flags = models.JSONField(default=list)

    # Stage 5: Freshness & Liveness
    url_accessible = models.BooleanField(default=False)
    last_verified_at = models.DateTimeField(null=True, blank=True)
    consecutive_failures = models.IntegerField(default=0)
    http_status_code = models.IntegerField(null=True, blank=True)

    # Stage 6: Deduplication
    is_duplicate = models.BooleanField(default=False)
    duplicate_of = models.ForeignKey(
        "jobs.Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="duplicates",
    )
    content_hash = models.CharField(max_length=64, blank=True, db_index=True)

    # Admin Override
    admin_override = models.BooleanField(
        default=False,
        help_text="Admin manually approved/rejected this verification"
    )
    override_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verification_overrides'
    )
    override_reason = models.TextField(blank=True)
    override_at = models.DateTimeField(null=True, blank=True)

    # Metadata
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_duration_ms = models.IntegerField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "verification_result"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "trust_score"]),
            models.Index(fields=["content_hash"]),
        ]

    def __str__(self):
        return f"Verification({self.job_id}) → {self.status} ({self.trust_score:.2f})"


class BlockedDomain(UUIDModel):
    """
    Admin-managed list of blocked application domains.
    
    Jobs with apply URLs on these domains are automatically rejected
    because they redirect to intermediary application platforms instead
    of the actual employer.
    """
    
    domain = models.CharField(
        max_length=255,
        unique=True,
        db_index=True,
        help_text="Blocked domain (e.g., apply.indeed.com, linkedin.com/jobs/apply)"
    )
    
    reason = models.TextField(
        help_text="Why this domain is blocked (e.g., 'Intermediary application platform')"
    )
    
    added_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='blocked_domains_added'
    )
    
    is_active = models.BooleanField(
        default=True,
        help_text="Set to False to temporarily disable this block"
    )
    
    class Meta:
        db_table = "verification_blocked_domain"
        ordering = ['domain']
        verbose_name = "Blocked Domain"
        verbose_name_plural = "Blocked Domains"
    
    def __str__(self):
        return f"Blocked: {self.domain}"


class ApprovedATS(UUIDModel):
    """
    Admin-managed list of approved ATS (Applicant Tracking System) domains.
    
    Jobs with apply URLs on these domains are automatically verified
    because they are known legitimate employer-owned ATS platforms.
    """
    
    domain = models.CharField(
        max_length=255,
        unique=True,
        db_index=True,
        help_text="Approved ATS domain (e.g., greenhouse.io, lever.co)"
    )
    
    name = models.CharField(
        max_length=100,
        help_text="ATS platform name (e.g., 'Greenhouse', 'Lever')"
    )
    
    url_pattern = models.CharField(
        max_length=500,
        blank=True,
        help_text="Optional URL pattern regex for matching (e.g., 'boards.greenhouse.io/*')"
    )
    
    added_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_ats_added'
    )
    
    is_active = models.BooleanField(
        default=True,
        help_text="Set to False to temporarily disable this approval"
    )
    
    class Meta:
        db_table = "verification_approved_ats"
        ordering = ['name']
        verbose_name = "Approved ATS"
        verbose_name_plural = "Approved ATS Platforms"
    
    def __str__(self):
        return f"{self.name} ({self.domain})"


_blocked_cache = None
_blocked_cache_ts = 0


def get_blocked_domains():
    """Return the set of blocked domains, cached for 5 minutes."""
    import time
    global _blocked_cache, _blocked_cache_ts
    now = time.monotonic()
    if _blocked_cache is None or (now - _blocked_cache_ts) > 300:
        _blocked_cache = set(
            BlockedDomain.objects.filter(is_active=True)
            .values_list('domain', flat=True)
        )
        _blocked_cache_ts = now
    return _blocked_cache


def _normalize_host(value: str) -> str:
    """Reduce a URL or host string to a bare, lowercased hostname.

    Accepts full URLs ("https://apply.indeed.com/x"), host:port, or bare
    hosts, and strips scheme, path, port, and a leading "www.".
    """
    if not value:
        return ""
    value = value.strip().lower()
    # Strip scheme if a full URL was passed.
    if "://" in value:
        value = value.split("://", 1)[1]
    # Strip any path/query/fragment.
    for sep in ("/", "?", "#"):
        if sep in value:
            value = value.split(sep, 1)[0]
    # Strip credentials and port.
    if "@" in value:
        value = value.split("@", 1)[1]
    if ":" in value:
        value = value.split(":", 1)[0]
    if value.startswith("www."):
        value = value[4:]
    return value.strip(".")


def is_blocked_domain(domain: str) -> bool:
    """Return True if the host is blocked by exact or parent-domain match.

    Uses dot-boundary suffix matching rather than naive substring matching so
    that a blocked entry like ``indeed.com`` matches ``apply.indeed.com`` but
    NOT an unrelated host such as ``notindeed.com`` or ``goodindeed.com.ats``.
    This enforces the platform's aggregator-rejection moat correctly.
    """
    host = _normalize_host(domain)
    if not host:
        return False
    for raw in get_blocked_domains():
        blocked = _normalize_host(raw)
        if not blocked:
            continue
        if blocked.endswith(".*"):
            if _matches_brand(host, blocked[:-2]):
                return True
        elif host == blocked or host.endswith("." + blocked):
            return True
    return False


_SECOND_LEVEL = {"com", "co", "net", "org"}


def _matches_brand(host: str, brand: str) -> bool:
    """True for ``brand.<public suffix>`` and any subdomain of it, for an entry written ``brand.*``.

    Covers country domains such as indeed.com.eg, indeed.ae, indeed.co.uk and m.indeed.com.eg. The suffix is
    either one two-letter country code or ``com``/``net``/``org``, or ``com``/``co``/``net``/``org`` followed by a
    country code. That keeps ``indeed.example.com`` and ``monster.energy`` out.
    """
    labels = host.split(".")
    brand_labels = brand.split(".")
    n = len(brand_labels)
    for i in range(len(labels) - n):
        if labels[i:i + n] != brand_labels:
            continue
        rest = labels[i + n:]
        if len(rest) == 1 and (rest[0] in ("com", "net", "org") or (len(rest[0]) == 2 and rest[0].isalpha())):
            return True
        if len(rest) == 2 and rest[0] in _SECOND_LEVEL and len(rest[1]) == 2 and rest[1].isalpha():
            return True
    return False


def clear_blocked_cache() -> None:
    """Forget the cached blocklist (called after an admin adds or removes an entry)."""
    global _blocked_cache, _blocked_cache_ts
    _blocked_cache, _blocked_cache_ts = None, 0


class ApplyLinkSetting(models.Model):
    """Spec 02 req 1.2 and 2.2: one admin-editable row (pk=1).

    unverified_policy: "label" keeps a job without a verified direct link in lists with no Apply
    button and an "unverified" label; "hide" removes it from the public lists.
    resolver_threshold: minimum confidence for the employer-link resolver to accept a match.
    """

    POLICY_CHOICES = [("label", "Show with an unverified label"), ("hide", "Hide from public lists")]
    DEFAULT_POLICY = "label"
    DEFAULT_THRESHOLD = 0.85

    unverified_policy = models.CharField(max_length=10, choices=POLICY_CHOICES, default="label")
    resolver_threshold = models.FloatField(default=0.85)
    # 0 = off. When > 0, can_apply_direct also needs apply_url_checked_at within this many hours (spec 02 req 1.1).
    require_fresh_check_hours = models.PositiveIntegerField(default=0)
    last_reverify_summary = models.JSONField(default=dict, blank=True)
    last_reverify_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        db_table = "verification_applylinksetting"
