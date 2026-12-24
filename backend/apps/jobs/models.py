from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import QuerySet
from apps.core.models import UUIDModel


class JobQuerySet(QuerySet):
    def active(self):
        return self.filter(quality_state__in=("active", "probably_active", "direct_verified"))

    def visible(self):
        return self.filter(quality_state__in=("active", "probably_active", "direct_verified", "needs_verification"))


JobManager = models.Manager.from_queryset(JobQuerySet)


class Company(UUIDModel):
    """An organization that posts jobs / hires on the platform.

    `org_type` is the Organization-layer dimension: the SAME Company +
    EmployerProfile + EmployerTeamMember + CompanySubscription stack serves a
    business, a government body, a university, or an NGO — distinguished by this
    field, not by a parallel model or a second auth system. New audiences reuse
    the single User identity and the existing team/role/billing/entitlement
    machinery; only product copy and (optionally) entitlement plans differ.
    """

    INDUSTRY_CHOICES = [
        ("technology", "Technology"),
        ("finance", "Finance"),
        ("healthcare", "Healthcare"),
        ("education", "Education"),
        ("marketing", "Marketing"),
        ("engineering", "Engineering"),
        ("design", "Design"),
        ("sales", "Sales"),
        ("other", "Other"),
    ]

    ORG_TYPE_CHOICES = [
        ("business", "Business"),
        ("government", "Government"),
        ("university", "University"),
        ("ngo", "NGO / Non-profit"),
    ]

    name = models.CharField(max_length=200, db_index=True)
    slug = models.SlugField(max_length=220, unique=True, db_index=True)
    merged_into = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="merged_duplicates",
        help_text="Set when staff merged this duplicate into another Company (spec 03); the row is kept, never deleted",
    )
    org_type = models.CharField(
        max_length=20, choices=ORG_TYPE_CHOICES, default="business", db_index=True,
        help_text="Organization kind — reuses the same hiring/team/billing stack for all audiences",
    )
    logo_url = models.URLField(max_length=500, blank=True)
    snippet = models.CharField(max_length=300, blank=True, help_text="Short company description")
    about = models.TextField(blank=True, help_text="Full company description")
    industry = models.CharField(
        max_length=50, choices=INDUSTRY_CHOICES, default="other", db_index=True
    )
    website = models.URLField(max_length=300, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    # ============ NEW FIELDS - ADD THESE ============

    # Visual branding
    logo = models.ImageField(
        upload_to='company_logos/', 
        null=True, 
        blank=True
    )

    # Company information
    domain = models.CharField(
        max_length=100, 
        blank=True, 
        db_index=True,
        help_text="Company website domain (e.g., google.com)"
    )
    description = models.TextField(blank=True)
    size = models.CharField(
        max_length=20, 
        blank=True,
        help_text="1-10, 11-50, 51-200, etc."
    )
    headquarters = models.CharField(max_length=100, blank=True)
    
    # External links
    linkedin_url = models.URLField(blank=True)
    careers_page_url = models.URLField(
        blank=True,
        help_text="Company's official careers page"
    )
    github_org = models.CharField(
        max_length=100,
        blank=True,
        help_text="GitHub organization handle (e.g., 'google' for github.com/google)"
    )
    
    # Verification
    is_verified = models.BooleanField(
        default=False,
        help_text="Admin-verified company"
    )

    # ============ END NEW FIELDS ============

    class Meta:
        db_table = "jobs_company"
        ordering = ["name"]
        verbose_name = "Company"
        verbose_name_plural = "Companies"

    def __str__(self):
        return self.name


class CompanyResolutionIdentity(UUIDModel):
    """A cached, evidence-backed mapping from (ATS platform, tenant slug) to
    the ONE canonical Company (§11 Company Resolution Service).

    This is the persisted memory of CompanyResolutionService
    (apps/jobs/company_resolution.py). Without it, every ingestion run has to
    re-derive "which Company is this?" from a slug/name heuristic every time,
    and two different ATS tenants for the SAME real employer (e.g. a company
    scraped via both -greenhouse and, after a later ATS migration, -lever)
    have no way to collapse onto one Company short of exact slug luck. Once a
    (platform, tenant_slug) pair has been resolved once, this table makes the
    next resolution a direct, explainable lookup instead of a fresh guess —
    and it is also the evidence trail a future "claim this company" workflow
    needs (which ATS tenants were ever observed for this canonical Company,
    and on what basis).
    """

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="resolution_identities",
    )
    platform = models.CharField(
        max_length=30, db_index=True,
        help_text="ATS platform this tenant was observed on (greenhouse, lever, ashby, ...)",
    )
    tenant_slug = models.CharField(
        max_length=150, db_index=True,
        help_text="The company's slug/tenant id on that ATS platform",
    )
    domain = models.CharField(
        max_length=255, blank=True,
        help_text="Company domain observed at the time this identity was resolved, if any",
    )
    source = models.ForeignKey(
        "jobs.Source", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="resolved_company_identities",
        help_text="The scraper Source this identity was first resolved from, if any",
    )
    confidence = models.FloatField(
        default=1.0, help_text="How confident this (platform, tenant_slug) -> Company mapping is",
    )
    matched_by = models.CharField(
        max_length=20, blank=True,
        help_text="How this identity's Company was determined: domain | slug | created",
    )
    evidence = models.JSONField(
        default=dict, blank=True, help_text="Supporting evidence for this resolution (auditability)",
    )

    class Meta:
        db_table = "jobs_company_resolution_identity"
        unique_together = [("platform", "tenant_slug")]
        verbose_name = "Company Resolution Identity"
        verbose_name_plural = "Company Resolution Identities"
        indexes = [
            models.Index(fields=["company"], name="jobs_cri_company_idx"),
        ]

    def __str__(self):
        return f"{self.platform}:{self.tenant_slug} -> {self.company.name}"


class CompanyAlias(UUIDModel):
    """An admin-confirmed alternative name or domain of ONE canonical Company
    (spec 03 task 9). Read by CompanyResolutionService (ingestion) and the
    near-duplicate matcher so "Acme Inc", "ACME Egypt" and acme.com/acme.eg
    all resolve to the same Company row. `value` is stored normalized
    (canonical_company_name for kind=name, bare lowercase host for kind=domain)."""

    KIND_NAME = "name"
    KIND_DOMAIN = "domain"
    KIND_CHOICES = [(KIND_NAME, "Name"), (KIND_DOMAIN, "Domain")]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="aliases")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    value = models.CharField(max_length=255)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "jobs_company_alias"
        unique_together = [("kind", "value")]
        indexes = [models.Index(fields=["company"], name="jobs_calias_company_idx")]

    def __str__(self):
        return f"{self.kind}:{self.value} -> {self.company_id}"


class CompanyIdentityConflict(UUIDModel):
    """Review-queue row: ingestion found two different Company rows for what
    looks like one employer (e.g. the domain points to A, the name or an alias
    points to B). Ingestion keeps the stronger signal (`company`) and records
    the rival (`other_company`) here; an admin decides in the sources console."""

    STATUS_OPEN = "open"
    STATUS_LINKED = "linked"
    STATUS_REASSIGNED = "reassigned"
    STATUS_DISMISSED = "dismissed"
    STATUS_CHOICES = [(s, s) for s in (STATUS_OPEN, STATUS_LINKED, STATUS_REASSIGNED, STATUS_DISMISSED)]

    platform = models.CharField(max_length=30, blank=True)
    tenant_slug = models.CharField(max_length=150, blank=True)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="identity_conflicts")
    other_company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="identity_conflicts_other")
    reason = models.CharField(max_length=40, help_text="<matched_by>_vs_name | <matched_by>_vs_slug")
    evidence = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_note = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "jobs_company_identity_conflict"
        unique_together = [("company", "other_company", "reason")]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.company_id} vs {self.other_company_id} ({self.reason}, {self.status})"


class CompanyClaim(UUIDModel):
    """An employer user's claim of ownership over an existing (usually
    scraper-created) Company row (Task #12, Company Claim workflow).

    Why this exists: EmployerRegistrationView already lets any authenticated
    user attach themselves to ANY existing active Company by id with zero
    proof of ownership (see apps/employers/views.py). CompanyClaim is the
    evidence-gated alternative for claiming a company that was discovered via
    scraping (has scraper-sourced jobs already) rather than created fresh by
    an employer — the attach-with-no-proof path remains for brand-new
    companies an employer creates themselves (create_company), which is a
    different, already-self-evident case (you can't "claim" what you just
    created).

    Evidence types (per the directive — same-name or free-mail claims are
    NEVER sufficient on their own):
      - corporate_email: claimant's account email domain matches
        Company.domain (or a domain discovered for this company via
        CompanyResolutionIdentity). Auto-approvable only when domain match is
        exact and the email is not a known free-mail provider.
      - dns_txt: claimant adds a TXT record under their own domain containing
        a verification token this platform generated (website-ownership
        proof independent of email). Verified via a live DNS TXT lookup.
      - document: claimant uploads a document (incorporation certificate,
        business registration, letterhead) for manual admin review. Always
        requires VERIFICATION_REQUIRED -> UNDER_REVIEW -> admin decision.
      - admin_manual: an admin creates/approves a claim directly (e.g. after
        an out-of-band support conversation), bypassing automated evidence.

    State machine (directive-specified): PENDING -> VERIFICATION_REQUIRED ->
    UNDER_REVIEW -> APPROVED | REJECTED. An APPROVED claim can later be
    REVOKED by an admin (company sold, fraud discovered after the fact, etc).
    Approval does NOT delete or alter the Company's existing scraped jobs or
    CompanyResolutionIdentity history — it only grants the claimant an
    EmployerProfile/EmployerTeamMember(role='owner') on that SAME Company row
    (see apps/jobs/company_claim.py::CompanyClaimService.approve), so already
    -ingested jobs are retroactively "theirs" with no duplication.
    """

    STATUS_PENDING = "pending"
    STATUS_VERIFICATION_REQUIRED = "verification_required"
    STATUS_UNDER_REVIEW = "under_review"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_REVOKED = "revoked"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_VERIFICATION_REQUIRED, "Verification Required"),
        (STATUS_UNDER_REVIEW, "Under Review"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_REVOKED, "Revoked"),
    ]

    EVIDENCE_CORPORATE_EMAIL = "corporate_email"
    EVIDENCE_DNS_TXT = "dns_txt"
    EVIDENCE_DOCUMENT = "document"
    EVIDENCE_ADMIN_MANUAL = "admin_manual"
    EVIDENCE_CHOICES = [
        (EVIDENCE_CORPORATE_EMAIL, "Corporate Email Domain Match"),
        (EVIDENCE_DNS_TXT, "DNS TXT Record Challenge"),
        (EVIDENCE_DOCUMENT, "Uploaded Document (Manual Review)"),
        (EVIDENCE_ADMIN_MANUAL, "Admin Manual Verification"),
    ]

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="claims",
    )
    claimant = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="company_claims",
    )
    status = models.CharField(
        max_length=25, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True,
    )
    evidence_type = models.CharField(
        max_length=20, choices=EVIDENCE_CHOICES, db_index=True,
        help_text="How the claimant is proving ownership",
    )
    claimant_email_domain = models.CharField(
        max_length=255, blank=True,
        help_text="Domain portion of claimant's account email at claim time (for corporate_email evidence)",
    )
    is_free_mail_domain = models.BooleanField(
        default=False,
        help_text="True if claimant_email_domain is a known free/consumer mail provider (gmail.com, etc) - such a match is NEVER sufficient evidence on its own",
    )
    dns_challenge_token = models.CharField(
        max_length=64, blank=True,
        help_text="Random token the claimant must publish as a TXT record (dns_txt evidence only)",
    )
    dns_verified_at = models.DateTimeField(null=True, blank=True)
    confidence = models.FloatField(
        default=0.0,
        help_text="Automated confidence this claim's evidence proves real ownership (0.0-1.0); NEVER auto-approves above a conservative threshold - admin review is always the final gate for anything but an exact dns_txt or corporate_email match on a non-free domain",
    )
    evidence = models.JSONField(
        default=dict, blank=True,
        help_text="Supporting evidence detail (domain comparison, DNS lookup result, document reference, admin note)",
    )
    document = models.FileField(
        upload_to="company_claim_documents/", null=True, blank=True,
        help_text="Uploaded proof document for 'document' evidence type",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="company_claims_reviewed",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    class Meta:
        db_table = "jobs_company_claim"
        ordering = ["-created_at"]
        verbose_name = "Company Claim"
        verbose_name_plural = "Company Claims"
        indexes = [
            models.Index(fields=["company", "status"], name="jobs_claim_company_status_idx"),
        ]
        constraints = [
            # A claimant may have at most one ACTIVE (non-terminal) claim per
            # company at a time - resubmission after rejection is allowed
            # (rejected/revoked are terminal, not "active"), but you can't
            # have two pending claims for the same company simultaneously.
            models.UniqueConstraint(
                fields=["company", "claimant"],
                condition=models.Q(status__in=["pending", "verification_required", "under_review"]),
                name="uniq_active_claim_per_company_claimant",
            ),
        ]

    def __str__(self):
        return f"{self.claimant} claims {self.company.name} ({self.status})"


class CompanyEnrichment(UUIDModel):
    """Persisted provenance for Company Discovery Engine enrichment
    decisions (Task #13 — Company Discovery Engine).

    Append-only evidence log: one row per enrichment attempt for a given
    field on a given run, whether or not it was actually applied. A recorded
    conflict is as valuable as a recorded application — it tells an admin
    "we found evidence of X but your existing value Y was left alone",
    rather than silently either overwriting or discarding the signal.

    Hard invariant: `applied=True` only ever happens for a Company field
    that was BLANK at the time this row was written. This service NEVER
    overwrites an existing value, regardless of how confident the new
    evidence is — the same conservative, additive-only policy already used
    by CompanyResolutionService._backfill_name_if_placeholder (only backfill
    a placeholder, never clobber a real value) and by CompanyClaimService
    (evidence informs, a human always decides). A `conflict=True` row means
    the field already has a value AND the newly observed evidence disagrees
    with it — flagged for human review, nothing is touched automatically.
    """

    FIELD_CHOICES = [
        ("domain", "Domain"),
        ("careers_page_url", "Careers Page URL"),
        ("industry", "Industry"),
        ("headquarters", "Headquarters"),
    ]

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="enrichments",
    )
    field_name = models.CharField(max_length=30, choices=FIELD_CHOICES, db_index=True)
    value = models.CharField(max_length=500)
    method = models.CharField(
        max_length=40,
        help_text=(
            "How this value was derived: resolution_identity_domain | "
            "ats_board_url_pattern | source_industry_backfill | "
            "job_location_majority. Every method reuses evidence this "
            "platform already ingested — none of them scrape or fabricate "
            "new external data."
        ),
    )
    confidence = models.FloatField(default=0.0)
    evidence = models.JSONField(default=dict, blank=True)
    applied = models.BooleanField(
        default=False,
        help_text="True if this value was actually written to the Company field (only ever happens when that field was blank)",
    )
    conflict = models.BooleanField(
        default=False,
        help_text="True if this evidence disagrees with an existing non-blank Company field value (flagged for admin review, never auto-overwritten)",
    )

    class Meta:
        db_table = "jobs_company_enrichment"
        ordering = ["-created_at"]
        verbose_name = "Company Enrichment"
        verbose_name_plural = "Company Enrichments"
        indexes = [
            models.Index(fields=["company", "field_name"], name="jobs_enrich_company_field_idx"),
        ]

    def __str__(self):
        return f"{self.company.name}.{self.field_name} = {self.value} ({self.method})"


class BusinessContact(UUIDModel):
    """A public, role-based business contact for a Company (Task #14).

    HARD INVARIANT, enforced by BusinessContactService.add() (the only
    sanctioned way to create a row — not by model validation alone, since
    migrations/fixtures could otherwise bypass it): the local-part of
    `email` MUST be a known generic ROLE address (careers, jobs, hr, talent,
    recruiting, hiring, people, info, contact — see
    apps/jobs/business_contact.py::GENERIC_ROLE_PREFIXES) and the domain
    MUST match the Company's own `domain`. This is NOT a personal-email
    harvesting table — there is deliberately no field for a person's name,
    title, or personal address. If a future feature needs named-contact
    outreach, that is an explicit, separate, almost certainly consent-and-
    legal-review-gated decision — not a quiet extension of this model.

    `is_do_not_contact` is the suppression flag the Outreach scaffolding
    (Task #15) MUST check before ever addressing a message to this contact.
    `verified` distinguishes a deterministic pattern-guess (e.g.
    "careers@acme.com" generated from Company.domain, never confirmed to
    actually exist) from an admin-confirmed real address — Outreach should
    treat unverified contacts with the same caution as unverified evidence
    everywhere else in this codebase (CompanyClaim, CompanyEnrichment):
    informative, not actionable until a human has looked at it.
    """

    SOURCE_PATTERN_GUESS = "domain_pattern_guess"
    SOURCE_ADMIN_MANUAL = "admin_manual"
    SOURCE_CHOICES = [
        (SOURCE_PATTERN_GUESS, "Domain Pattern Guess (unverified)"),
        (SOURCE_ADMIN_MANUAL, "Admin Manual Entry"),
    ]

    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="business_contacts",
    )
    email = models.EmailField(db_index=True)
    role_prefix = models.CharField(
        max_length=30,
        help_text="The generic role this address represents (careers, jobs, hr, talent, recruiting, hiring, people, info, contact)",
    )
    source = models.CharField(max_length=25, choices=SOURCE_CHOICES, db_index=True)
    confidence = models.FloatField(
        default=0.0,
        help_text="0.3 for an unverified pattern guess; set higher only by explicit admin confirmation",
    )
    verified = models.BooleanField(
        default=False,
        help_text="True only if a human has confirmed this address is real and current",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    is_do_not_contact = models.BooleanField(
        default=False, db_index=True,
        help_text="Suppression flag - Outreach must never address a message to this contact when True",
    )
    do_not_contact_reason = models.TextField(blank=True)
    evidence = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "jobs_business_contact"
        ordering = ["company__name", "role_prefix"]
        verbose_name = "Business Contact"
        verbose_name_plural = "Business Contacts"
        constraints = [
            models.UniqueConstraint(fields=["company", "email"], name="uniq_business_contact_per_company_email"),
        ]
        indexes = [
            models.Index(fields=["company", "is_do_not_contact"], name="jobs_contact_company_dnc_idx"),
        ]

    def __str__(self):
        return f"{self.email} ({self.company.name})"


class Source(UUIDModel):
    """A job board or source website where jobs are scraped/imported from."""

    SOURCE_TYPE_CHOICES = [
        ("manual", "Manual"),
        ("scraper", "Scraper"),
        ("api", "API"),
    ]

    name = models.CharField(max_length=100, db_index=True)
    slug = models.SlugField(max_length=120, unique=True, db_index=True)
    url = models.URLField(max_length=300)
    logo_url = models.URLField(max_length=500, blank=True)
    type = models.CharField(max_length=20, choices=SOURCE_TYPE_CHOICES, default="manual")
    is_active = models.BooleanField(default=True, db_index=True)

    # ============ NEW FIELDS - ADD THESE ============

    # Scraper configuration
    scraper_class = models.CharField(
        max_length=100, 
        blank=True,
        help_text="Python class name for this scraper"
    )
    schedule_cron = models.CharField(
        max_length=50, 
        default='0 */6 * * *',
        help_text="Cron expression for scraping schedule"
    )
    requires_playwright = models.BooleanField(
        default=False,
        help_text="Whether this source needs headless browser"
    )
    
    # Run status tracking
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_run_status = models.CharField(
        max_length=20, 
        default='never',
        choices=[
            ('never', 'Never Run'),
            ('running', 'Running'),
            ('success', 'Success'),
            ('failed', 'Failed'),
        ]
    )
    jobs_found_last_run = models.IntegerField(default=0)
    jobs_added_last_run = models.IntegerField(default=0)
    
    # ATS metadata
    ats_platform = models.CharField(
        max_length=30, 
        blank=True,
        help_text="greenhouse, lever, ashby, etc."
    )
    
    # Error tracking
    error_count = models.IntegerField(default=0)
    last_error = models.TextField(blank=True)

    # ============ END NEW FIELDS ============

    # ── §4 Source registry field audit (production-scale directive) ──
    # Added ONLY fields with a real, wired consumer in this same change (or
    # the immediately-following anomaly-detection work) — NOT a blind copy of
    # the directive's full wishlist. Fields deliberately NOT added, with the
    # reason, so the omission is a decision rather than a silent gap:
    #   priority            - no priority-aware dispatch loop exists; sources
    #                         are processed in Source.objects order today.
    #                         Adding this field with nothing reading it would
    #                         be exactly the "dead metadata" anti-pattern the
    #                         directive itself warns against.
    #   trust_level         - already COMPUTED per-job from real evidence by
    #                         legitimacy.calculate_source_trust() (ats
    #                         platform + job id + apply url presence). A
    #                         stored per-Source field would duplicate and
    #                         could drift from the authoritative computed
    #                         value - the computed version is strictly
    #                         better, so no field was added.
    #   acquisition_strategy - this is exactly what StrategyRouter.decide_route()
    #                         computes dynamically from ats_platform/
    #                         requires_playwright/type. Storing a parallel
    #                         static field would let it desync from the real
    #                         routing decision.
    #   discovery_only, AI_allowed - no discovery-only source or Tier-4 AI
    #                         runner exists yet in this codebase (Crawl4AI/
    #                         ScrapeGraphAI remain DEFER per the audit doc) -
    #                         there is nothing to read these flags yet. Will
    #                         add when a real consumer exists, not before.
    #   rediscovery_state   - redundant with the existing lifecycle_state
    #                         (active/degraded/migrated/disabled/invalid) +
    #                         last_discovery_at, added in the §9/§10 work.
    #   consecutive_failures - redundant with existing error_count, which
    #                         tasks.py already resets to 0 on every success -
    #                         it already IS a consecutive-failure counter.
    #   zero_yield_count    - redundant with existing
    #                         consecutive_zero_yield_runs (§9/§10).
    country = models.CharField(
        max_length=80, blank=True, db_index=True,
        help_text="Primary country this source's postings target (admin/matrix metadata)",
    )
    region = models.CharField(
        max_length=80, blank=True,
        help_text="Region/market grouping (e.g. MENA, EU, NA) - admin/matrix metadata",
    )
    industry = models.CharField(
        max_length=80, blank=True,
        help_text="Industry focus if this source is industry-specific (free text, admin metadata)",
    )
    adaptive_allowed = models.BooleanField(
        default=True,
        help_text=(
            "If False, this source's Tier-3 adaptive (Scrapling) fallback is "
            "disabled even if its platform is unstructured - an admin "
            "kill-switch for a specific flaky/legal-sensitive source without "
            "having to disable adaptive extraction platform-wide. Read by "
            "apps.scraper.tasks._adaptive_fallback_runner."
        ),
    )
    rate_limit_override = models.IntegerField(
        null=True, blank=True,
        help_text=(
            "Requests/minute override for this source, replacing the "
            "platform-wide default in ScraperOrchestrator.RATE_LIMITS. "
            "Null = use the platform default."
        ),
    )
    max_jobs_per_run = models.IntegerField(
        null=True, blank=True,
        help_text=(
            "Hard cap on jobs persisted from a single run of this source "
            "(bounded-ingestion control for scale testing / a newly-added "
            "source). Null = no cap."
        ),
    )
    last_success_at = models.DateTimeField(
        null=True, blank=True,
        help_text="Last run that completed without a fetch/dispatch exception "
                  "(distinct from last_run_at, which also records failed runs)",
    )
    last_failure_at = models.DateTimeField(null=True, blank=True)
    last_nonzero_at = models.DateTimeField(
        null=True, blank=True,
        help_text="Last run where jobs_found_last_run > 0 - lets anomaly "
                  "detection measure exactly how long a source has been "
                  "silently zero, not just whether its LAST run was zero.",
    )
    historical_average_jobs = models.FloatField(
        default=0.0,
        help_text=(
            "Exponential moving average of jobs_found_last_run across runs, "
            "updated each run. Consumed by anomaly detection to flag "
            "'historical average 700, current run 0' style regressions "
            "instead of comparing against a hardcoded threshold."
        ),
    )
    TERMS_REVIEW_CHOICES = [
        ("not_required", "Not Required"),
        ("pending", "Pending Review"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ]
    terms_review_status = models.CharField(
        max_length=20, choices=TERMS_REVIEW_CHOICES, default="not_required",
        help_text="ToS/robots.txt compliance review status for this source",
    )
    legal_review_status = models.CharField(
        max_length=20, choices=TERMS_REVIEW_CHOICES, default="not_required",
        help_text="Legal review status (e.g. required before enabling an "
                  "aggregator-adjacent or outreach-adjacent source)",
    )
    notes = models.TextField(
        blank=True, help_text="Free-text admin notes about this source",
    )
    # 03-scraping task 4: compliance gate (enforced when SCRAPER_REQUIRE_COMPLIANCE).
    compliance_note = models.TextField(
        blank=True, help_text="Why scraping this source is permitted (ToS/legal basis)",
    )
    robots_checked_at = models.DateTimeField(null=True, blank=True)
    robots_allowed = models.BooleanField(
        null=True, blank=True,
        help_text="Result of the last robots.txt check for this source's crawl path",
    )

    # ── §9/§10 Source lifecycle state + migration tracking ──
    # ACTIVE     : healthy, ingesting normally
    # DEGRADED   : fetching but not persisting (zero-yield / all-rejected)
    # MIGRATED   : the employer moved ATS; superseded by another Source
    # DISABLED   : intentionally turned off (kept for history)
    # INVALID    : endpoint permanently gone / not a supported provider
    LIFECYCLE_STATE_CHOICES = [
        ("active", "Active"),
        ("degraded", "Degraded"),
        ("migrated", "Migrated"),
        ("disabled", "Disabled"),
        ("invalid", "Invalid"),
    ]
    lifecycle_state = models.CharField(
        max_length=20, choices=LIFECYCLE_STATE_CHOICES, default="active",
        db_index=True,
        help_text="Source health lifecycle (distinct from is_active on/off flag)",
    )
    consecutive_zero_yield_runs = models.IntegerField(
        default=0,
        help_text="Runs in a row that fetched volume but persisted nothing new; "
                  "drives auto-DEGRADED and rediscovery triggers",
    )
    # When this source migrated to another ATS, point at the successor + keep
    # the evidence (old provider/tenant -> new provider/tenant, detected when).
    migrated_to = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="migrated_from", help_text="Successor source after ATS migration",
    )
    migration_history = models.JSONField(
        default=list, blank=True,
        help_text="Append-only list of migration/rediscovery events with evidence",
    )
    last_discovery_at = models.DateTimeField(null=True, blank=True)

    # 03-scraping task 1: registry fields managed from the admin Source console.
    SOURCE_KIND_CHOICES = [
        ("ats_board", "ATS board"),
        ("careers_page", "Company careers page"),
        ("feed_api", "Feed / API"),
        ("partner", "Partner"),
        ("aggregator", "Aggregator (discovery only)"),
        ("manual_import", "Manual import"),
    ]
    source_kind = models.CharField(max_length=20, choices=SOURCE_KIND_CHOICES, blank=True, db_index=True)
    connector_version = models.CharField(max_length=20, blank=True)
    permitted_scope = models.TextField(blank=True, help_text="What the terms/robots review allows us to collect")
    categories = models.JSONField(default=list, blank=True)
    locations = models.JSONField(default=list, blank=True)
    languages = models.JSONField(default=list, blank=True)
    max_jobs_per_day = models.PositiveIntegerField(null=True, blank=True)
    max_jobs_per_week = models.PositiveIntegerField(null=True, blank=True)
    max_pages_per_run = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)],
        help_text="Most listing pages one run may fetch from a paginated board (M13.2b). Empty = connector default.",
    )
    retry_max = models.PositiveSmallIntegerField(default=3)
    crawl_delay_seconds = models.FloatField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        db_table = "jobs_source"
        ordering = ["name"]
        verbose_name = "Source"
        verbose_name_plural = "Sources"
        indexes = [
            models.Index(fields=["lifecycle_state"], name="jobs_source_lifecycle_idx"),
        ]

    def __str__(self):
        return self.name

    def record_migration_event(self, event: dict) -> None:
        """Append a migration/rediscovery event (evidence) without overwriting."""
        history = list(self.migration_history or [])
        history.append(event)
        self.migration_history = history


class Tag(UUIDModel):
    """A skill or keyword tag that can be associated with jobs."""

    CATEGORY_CHOICES = [
        ("skill", "Skill"),
        ("tool", "Tool"),
        ("language", "Language"),
        ("framework", "Framework"),
        ("general", "General"),
    ]

    name = models.CharField(max_length=100, unique=True, db_index=True)
    slug = models.SlugField(max_length=120, unique=True, db_index=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="general", db_index=True)

    class Meta:
        db_table = "jobs_tag"
        ordering = ["name"]
        verbose_name = "Tag"
        verbose_name_plural = "Tags"

    def __str__(self):
        return self.name


class Job(UUIDModel):
    """A job listing."""

    LOCATION_TYPE_CHOICES = [
        ("remote", "Remote"),
        ("onsite", "On-Site"),
        ("hybrid", "Hybrid"),
        ("not_stated", "Not stated"),
    ]

    EXPERIENCE_LEVEL_CHOICES = [
        ("entry", "Entry"),
        ("mid", "Mid"),
        ("senior", "Senior"),
        ("lead", "Lead"),
        ("not_stated", "Not stated"),
    ]

    INDUSTRY_CHOICES = [
        ("technology", "Technology"),
        ("finance", "Finance"),
        ("healthcare", "Healthcare"),
        ("education", "Education"),
        ("marketing", "Marketing"),
        ("engineering", "Engineering"),
        ("design", "Design"),
        ("sales", "Sales"),
        ("other", "Other"),
    ]

    STATUS_CHOICES = [
        ("active", "Active"),
        ("pending", "Pending Review"),
        ("rejected", "Rejected"),
        ("archived", "Archived"),
        ("expired", "Expired"),
    ]

    QUALITY_STATE_CHOICES = [
        ("active", "Active"),
        ("probably_active", "Probably Active"),
        ("needs_verification", "Needs Verification"),
        ("expired", "Expired"),
        ("archived", "Archived"),
        ("broken", "Broken"),
        ("duplicate", "Duplicate"),
        ("rejected", "Rejected"),
        ("direct_verified", "Direct-source Verified"),
        # Additive (spec 02 req 4.1). Not in QUALITY_ACTIVE/VISIBLE_STATES.
        ("pending_review", "Pending Review"),
        ("stale", "Stale"),
        ("broken_link", "Broken Link"),
    ]

    QUALITY_ACTIVE_STATES = ("active", "probably_active", "direct_verified")
    QUALITY_VISIBLE_STATES = ("active", "probably_active", "direct_verified", "needs_verification")

    title = models.CharField(max_length=200, db_index=True)
    slug = models.SlugField(max_length=220, unique=True, db_index=True)
    company = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="jobs", db_index=True
    )
    location = models.CharField(max_length=200, db_index=True)
    location_type = models.CharField(
        max_length=20, choices=LOCATION_TYPE_CHOICES, db_index=True
    )
    industry = models.CharField(
        max_length=50, choices=INDUSTRY_CHOICES, db_index=True
    )
    experience_level = models.CharField(
        max_length=20, choices=EXPERIENCE_LEVEL_CHOICES, db_index=True
    )
    # Plain text: search, AI, matching and email read this one.
    description = models.TextField()
    description_html = models.TextField(
        blank=True, default="", editable=False,
        help_text="The same text with its headings and lists (scraper/pipeline/text.py to_safe_html). Page only.")
    tags = models.ManyToManyField(Tag, through="JobTag", blank=True, related_name="jobs")
    salary_min = models.PositiveIntegerField(null=True, blank=True)
    salary_max = models.PositiveIntegerField(null=True, blank=True)
    # Directive-mandated fix: a currency this platform cannot actually confirm
    # from the source must be stored as NULL/unknown, never invented as a
    # default (this field previously defaulted to "USD" even when the source
    # payload gave no currency information at all). `salary_currency` holds
    # the NORMALIZED ISO-4217-ish code once one is confirmed (from an
    # explicit source field or detected from `salary_currency_raw`);
    # `salary_currency_raw` preserves exactly what the source said (a
    # currency code, symbol, or free-text fragment) so no information is
    # lost even when normalization can't resolve it to a confirmed code.
    salary_currency = models.CharField(
        max_length=10, blank=True, null=True, default=None,
        help_text="Normalized currency code once confirmed from the source. "
                  "NULL means unknown/unconfirmed — never guessed.",
    )
    salary_currency_raw = models.CharField(
        max_length=40, blank=True, default="",
        help_text="Exact currency text/symbol as given by the source "
                  "(e.g. 'LE', '$', 'AED'), before normalization. Preserved "
                  "even when it couldn't be mapped to a confirmed code.",
    )
    source_url = models.URLField(max_length=500)
    source = models.ForeignKey(
        Source, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="jobs", db_index=True
    )
    also_on_sources = models.ManyToManyField(
        Source, through="JobAlsoOnSource", blank=True, related_name="also_on_jobs"
    )
    posted_at = models.DateField(db_index=True)
    posted_at_source = models.CharField(
        max_length=10, choices=[("source", "Given by the source"), ("first_seen", "First seen by us")],
        default="first_seen",
        help_text="Whether the source gave the posting date, or it is the day we first saw the job.")
    deadline = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="active", db_index=True
    )
    view_count = models.PositiveIntegerField(default=0)
    click_count = models.PositiveIntegerField(default=0)

    # ============ NEW FIELDS - ADD THESE ============

    # Core pipeline fields
    direct_apply_url = models.URLField(
        max_length=2000, 
        blank=True,
        db_index=True,
        help_text="Direct link to company's application page (no aggregators)"
    )
    apply_url_verified = models.BooleanField(default=False)
    apply_url_checked_at = models.DateTimeField(null=True, blank=True)
    apply_url_status_code = models.IntegerField(
        null=True, 
        blank=True,
        help_text="Last HTTP status code from URL check"
    )
    
    # Source type classification
    source_type = models.CharField(
        max_length=20,
        choices=[
            ('scraped', 'Scraped from ATS'),
            ('employer_posted', 'Employer Posted'),
        ],
        default='scraped',
        db_index=True
    )
    
    # Job classification
    employment_type = models.CharField(
        max_length=20,
        choices=[
            ('full_time', 'Full Time'),
            ('part_time', 'Part Time'),
            ('contract', 'Contract'),
            ('internship', 'Internship'),
            ('freelance', 'Freelance'),
        ],
        null=True, 
        blank=True, 
        db_index=True
    )
    
    # Work arrangement (consolidated from location_type + remote_type)
    WORK_ARRANGEMENT_CHOICES = [
        ('onsite', 'On-site'),
        ('remote', 'Remote'),
        ('hybrid', 'Hybrid'),
    ]
    work_arrangement = models.CharField(
        max_length=10,
        choices=WORK_ARRANGEMENT_CHOICES,
        null=True, 
        blank=True, 
        db_index=True
    )
    
    # Pipeline metadata
    scraped_at = models.DateTimeField(null=True, blank=True)
    source_raw_url = models.URLField(
        max_length=2000, 
        blank=True,
        help_text="Original aggregator URL (not shown to users)"
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    is_expired = models.BooleanField(default=False, db_index=True)

    quality_state = models.CharField(
        max_length=20,
        choices=QUALITY_STATE_CHOICES,
        default="needs_verification",
        db_index=True,
    )
    last_verified_at = models.DateTimeField(null=True, blank=True)
    expired_reason = models.CharField(max_length=50, blank=True)
    # Spec 14 E1: how many times the employer posted this same role again under a new ATS id (see record_repost).
    repost_count = models.PositiveSmallIntegerField(default=0)
    
    # Legitimacy scoring (Block G)
    legitimacy_score = models.FloatField(
        null=True, 
        blank=True,
        help_text="Score from 0.0 to 1.0, higher is more legitimate"
    )
    legitimacy_flags = models.JSONField(
        default=list,
        help_text="List of flags raised by legitimacy checker"
    )
    
    # ATS metadata
    raw_data = models.JSONField(
        null=True, 
        blank=True,
        help_text="Original scraped payload for debugging"
    )
    field_provenance = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Per-field lineage for extracted data. Maps a field name to "
            "{value, source, method, confidence}. Additive; the raw source "
            "payload is preserved separately in raw_data."
        ),
    )
    ats_platform = models.CharField(
        max_length=30, 
        blank=True,
        help_text="greenhouse, lever, ashby, workday, etc."
    )
    ats_job_id = models.CharField(
        max_length=100, 
        blank=True, 
        db_index=True,
        help_text="ATS's own internal job ID"
    )

    # ============ END NEW FIELDS ============

    objects = JobManager()

    class Meta:
        db_table = "jobs_job"
        ordering = ["-posted_at", "-created_at"]
        verbose_name = "Job"
        verbose_name_plural = "Jobs"
        # Database indexes for common query patterns
        indexes = [
            models.Index(fields=['company', 'status'], name='jobs_job_company_status_idx'),
            models.Index(fields=['source', 'status'], name='jobs_job_source_status_idx'),
            models.Index(fields=['ats_platform', 'ats_job_id'], name='jobs_job_ats_idx'),
            models.Index(fields=['legitimacy_score'], name='jobs_job_legitimacy_idx'),
            models.Index(fields=['expires_at', 'is_expired'], name='jobs_job_expiry_idx'),
            models.Index(fields=['scraped_at'], name='jobs_job_scraped_idx'),
            models.Index(fields=['direct_apply_url'], name='jobs_job_direct_apply_idx'),
            models.Index(fields=['quality_state'], name='jobs_job_quality_state_idx'),
        ]

    def __str__(self):
        return f"{self.title} @ {self.company.name}"

    STALE_PRIOR_KEY = "_stale_prior_state"

    def mark_stale(self) -> bool:
        """Freshness sweep writer: a visible job its source no longer shows becomes `stale`
        (non-visible). The state it had is kept in field_provenance so a re-sighting restores it.
        Returns True when the job changed."""
        if self.quality_state not in self.QUALITY_VISIBLE_STATES:
            return False
        prov = dict(self.field_provenance or {})
        prov[self.STALE_PRIOR_KEY] = self.quality_state
        self.field_provenance = prov
        self.quality_state = "stale"
        self.save(update_fields=["quality_state", "field_provenance", "updated_at"])
        return True

    def mark_reseen(self) -> None:
        """A scrape saw this job again: it is open and fresh. A `stale` job goes back to the state
        it had before the sweep; any other job becomes `probably_active` (the existing behaviour).
        Always bumps updated_at, which the freshness sweep reads as 'last seen'."""
        self.is_expired = False
        fields = ["is_expired", "quality_state", "updated_at"]
        if self.quality_state == "stale":
            prov = dict(self.field_provenance or {})
            prior = prov.pop(self.STALE_PRIOR_KEY, "")
            self.quality_state = prior if prior in self.QUALITY_VISIBLE_STATES else "probably_active"
            self.field_provenance = prov
            fields.append("field_provenance")
        else:
            self.quality_state = "probably_active"
        self.save(update_fields=fields)

    REPOST_IDS_KEY = "_repost_ids"
    REPOST_IDS_KEPT = 50
    REPOST_MIN_GAP_DAYS = 7

    def record_repost(self, new_ats_job_id: str, new_ats_platform: str = "", now=None) -> bool:
        """Spec 14 E1: the same employer posted this same role again under a NEW ATS id on the same ATS.

        Counted once per new id (the ids are kept in field_provenance, no extra table). Not counted when:
        the id is empty or unchanged, the platform differs (that is another source showing the same role, not a
        repost), the id was already counted, or the first posting is less than REPOST_MIN_GAP_DAYS old (an employer
        who opens five identical vacancies on one day has not reposted anything). Returns True when it counted."""
        from datetime import timedelta
        from django.utils import timezone

        new_id = (new_ats_job_id or "").strip()
        if not new_id or new_id == self.ats_job_id:
            return False
        if self.ats_platform and new_ats_platform and self.ats_platform != new_ats_platform:
            return False
        now = now or timezone.now()
        if self.created_at is None or self.created_at > now - timedelta(days=self.REPOST_MIN_GAP_DAYS):
            return False
        prov = dict(self.field_provenance or {})
        ids = [str(i) for i in (prov.get(self.REPOST_IDS_KEY) or [])]
        if new_id in ids:
            return False
        ids = (ids + [new_id])[-self.REPOST_IDS_KEPT:]
        prov[self.REPOST_IDS_KEY] = ids
        self.field_provenance = prov
        self.repost_count = len(ids)
        self.save(update_fields=["field_provenance", "repost_count"])
        return True

    @property
    def has_verified_direct_apply(self) -> bool:
        """O19-8.2: only a checked employer URL counts as direct apply."""
        return bool(self.apply_url_verified and self.direct_apply_url)

    @property
    def can_apply_direct(self) -> bool:
        """Release gate (spec 02): the ONE rule for showing an Apply button.

        True only when the employer URL is set and verified, its host is not a
        blocked aggregator, and the job is still open (not marked expired, not
        past its deadline, quality state active)."""
        if not self.has_verified_direct_apply:
            return False
        if self.is_expired or self.quality_state not in self.QUALITY_ACTIVE_STATES:
            return False
        if self.deadline is not None:
            from django.utils import timezone
            if self.deadline < timezone.localdate():
                return False
        from apps.verification import policy
        from apps.verification.models import is_blocked_domain

        hours = policy.require_fresh_check_hours()
        if hours > 0:  # admin setting, off by default (spec 02 req 1.1: verified within 24 h)
            from datetime import timedelta
            from django.utils import timezone
            checked = self.apply_url_checked_at
            if checked is None or checked < timezone.now() - timedelta(hours=hours):
                return False
        return not is_blocked_domain(self.direct_apply_url)

    @property
    def offers_on_platform_apply(self) -> bool:
        """O19-8.3: apply on E-Career only for a job an employer posted here and
        keeps open (its JobPosting is published). One rule for the API gate,
        the job JSON and both Apply buttons."""
        posting = getattr(self, "employer_posting", None)
        if posting is None or posting.status != "published":
            return False
        # The employer chose an external apply page: applications happen there, not on E-Career.
        if (self.field_provenance or {}).get("apply_method") == "external":
            return False
        # Judges PR 67: a job past its deadline (or marked expired) takes no
        # application. The deadline day itself is still open.
        if self.is_expired:
            return False
        if self.deadline is not None:
            from django.utils import timezone
            if self.deadline < timezone.localdate():
                return False
        return True

    @property
    def posted_at_is_known(self) -> bool:
        """False when posted_at is only the day we first saw the job."""
        return self.posted_at_source == "source" or self.source_type == "employer_posted"

    @property
    def public_apply_url(self) -> str | None:
        """Where Apply goes: the verified employer URL while the gate is open (can_apply_direct), else None."""
        return self.direct_apply_url if self.can_apply_direct else None


class JobTag(models.Model):
    """Through model for Job ↔ Tag many-to-many."""

    job = models.ForeignKey(Job, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)

    class Meta:
        db_table = "jobs_jobtag"
        unique_together = [("job", "tag")]

    def __str__(self):
        return f"{self.job} → {self.tag}"


class JobAlsoOnSource(models.Model):
    """Through model for Job ↔ Source also_on_sources many-to-many."""

    job = models.ForeignKey(Job, on_delete=models.CASCADE)
    source = models.ForeignKey(Source, on_delete=models.CASCADE)

    class Meta:
        db_table = "jobs_jobalsoonsource"
        unique_together = [("job", "source")]

    def __str__(self):
        return f"{self.job} also on {self.source}"

class JobAISummary(models.Model):
    """Spec 06 task 2: one cached AI summary per job and language ("What you'll actually do").

    Written once by apps.jobs.job_summary (through the AI gateway), never per page view.
    The text is shown with an AI label; the original description stays on the job.
    """

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="ai_summaries")
    language = models.CharField(max_length=5)
    summary = models.TextField()
    model_id = models.CharField(max_length=100, blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "jobs_jobaisummary"
        unique_together = [("job", "language")]

    def __str__(self):
        return f"{self.job_id}/{self.language}"


class ApplyClick(models.Model):
    """Spec 06 task 6: a signed-in user clicked Apply. Drives the 'Did you finish applying?' follow-up."""

    CHANNEL_CHOICES = [("external", "External"), ("assisted", "Assisted (extension)")]
    OUTCOME_CHOICES = [("", "Not answered"), ("finished", "Finished"), ("not_finished", "Not finished")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="apply_clicks")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="apply_clicks")
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default="external")
    clicked_at = models.DateTimeField(auto_now_add=True)
    followup_sent_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=20, choices=OUTCOME_CHOICES, blank=True, default="")

    class Meta:
        db_table = "jobs_applyclick"
        ordering = ["-clicked_at"]
        indexes = [models.Index(fields=["followup_sent_at", "clicked_at"])]

    def __str__(self):
        return f"{self.user_id} → {self.job_id} ({self.channel})"


class TrackerCard(models.Model):
    """FT-05: one card on a candidate's own application board (one per user and job).

    The stage is the candidate's own. A click on Apply only ever puts a card in 'opened'; 'applied' needs the
    candidate's confirmation (or an application record the candidate already confirmed).
    """

    STAGES = ["saved", "opened", "applied", "interview", "offer", "closed"]
    STAGE_CHOICES = [(s, s.capitalize()) for s in STAGES]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tracker_cards")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="tracker_cards")
    stage = models.CharField(max_length=12, choices=STAGE_CHOICES, default="saved")
    notes = models.TextField(blank=True, default="", max_length=2000)
    # Spec 14 E3 (outcome learning): which CV went with this application and how the candidate found the job.
    # Both are the candidate's own record (or filled from their own daily plan / picks); they feed only their own
    # "what works" numbers. `cv_label` keeps the CV title as it was, so the numbers survive a renamed or deleted CV.
    SOURCES = ["search", "daily_picks", "daily_plan", "recommendation", "saved", "company", "other"]
    resume = models.ForeignKey("resume.Resume", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cv_label = models.CharField(max_length=200, blank=True, default="")
    source = models.CharField(max_length=20, blank=True, default="", choices=[(s, s) for s in SOURCES])
    applied_at = models.DateTimeField(null=True, blank=True)    # first time the card reached 'applied' or later
    responded_at = models.DateTimeField(null=True, blank=True)  # first time it reached 'interview' or 'offer'
    reminder_at = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    reminder_attempts = models.PositiveSmallIntegerField(default=0)
    stage_changed_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "jobs_trackercard"
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["user", "job"], name="uniq_trackercard_user_job")]
        indexes = [models.Index(fields=["reminder_at", "reminder_sent_at"])]

    def __str__(self):
        return f"{self.user_id} → {self.job_id} ({self.stage})"
