"""Scraper models.

Note: We use existing models from apps.jobs and apps.core:
- Job: stores scraped jobs
- Company: stores company information
- Source: stores scraping sources
- PipelineHealth: tracks scraping pipeline health
- PlatformConfig: stores platform configuration

ScraperRun (§5/§10 of the production-scale directive) is the one genuinely
new model here: a PERSISTED, per-run record of the full ingestion funnel
(fetch -> normalize -> direct-apply -> dedup -> persist -> verify -> index),
including Direct-Apply resolution metrics specifically. Everything it stores
was already being COMPUTED in-memory by RunMetrics
(apps/scraper/pipeline/run_metrics.py) and logged, but never queryable after
the fact — "which source produces the most VERIFIED DIRECT APPLY jobs?"
previously required grepping logs. This model makes that a real query.
"""
from django.db import models
from encrypted_model_fields.fields import EncryptedCharField
from apps.core.models import UUIDModel


class ScraperRunQuerySet(models.QuerySet):
    def for_source(self, source):
        return self.filter(source=source)

    def recent(self, n: int = 20):
        return self.order_by("-started_at")[:n]


class ScraperRun(UUIDModel):
    """One record per orchestrator._process_jobs() invocation for a Source.

    Direct-Apply resolution metrics (§8) are the fields that answer the
    directive's two distinct questions:
      "Which source produces the most jobs?"              -> fetched
      "Which source produces the most VERIFIED DIRECT APPLY jobs?"
                                                            -> direct_apply_verified
    The second matters more per the platform's moat rule, and previously had
    no persisted, queryable answer across runs/sources.
    """

    source = models.ForeignKey(
        "jobs.Source", on_delete=models.CASCADE, related_name="scraper_runs",
    )
    provider = models.CharField(max_length=30, blank=True)
    strategy_tier = models.CharField(
        max_length=20, blank=True,
        help_text="Which StrategyRouter tier handled this run (STRUCTURED/HTTP/BROWSER/ADAPTIVE/AI/AGENTIC)",
    )

    started_at = models.DateTimeField(db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    # Funnel counts - mirror RunMetrics.to_dict() exactly, persisted.
    fetched = models.IntegerField(default=0)
    normalized = models.IntegerField(default=0)
    created = models.IntegerField(default=0)
    updated = models.IntegerField(default=0)
    duplicates = models.IntegerField(default=0)
    verified = models.IntegerField(default=0)
    errors = models.IntegerField(default=0)
    publishable = models.IntegerField(default=0)
    indexed = models.IntegerField(default=0)

    # §8 Direct-Apply resolution metrics - the directive's explicit ask.
    direct_apply_candidates = models.IntegerField(
        default=0, help_text="Jobs that had a non-empty apply URL to evaluate",
    )
    direct_apply_verified = models.IntegerField(
        default=0, help_text="Jobs whose apply URL passed the direct/moat gate",
    )

    rejected_total = models.IntegerField(default=0)
    rejected_breakdown = models.JSONField(default=dict, blank=True)
    degraded = models.BooleanField(default=False, db_index=True)
    zero_yield_anomaly = models.BooleanField(default=False, db_index=True)

    objects = ScraperRunQuerySet.as_manager()

    class Meta:
        db_table = "scraper_run"
        ordering = ["-started_at"]
        verbose_name = "Scraper Run"
        verbose_name_plural = "Scraper Runs"
        indexes = [
            models.Index(fields=["source", "-started_at"], name="scraper_run_source_time_idx"),
        ]

    def __str__(self):
        return f"{self.source.slug} @ {self.started_at:%Y-%m-%d %H:%M} ({self.created} created)"

    @property
    def direct_apply_resolution_rate(self) -> float:
        """§8: fraction of direct-apply CANDIDATES that were actually
        VERIFIED direct-apply (not aggregator/intermediary/dead link).
        0.0 when there were no candidates, not a divide-by-zero crash."""
        if not self.direct_apply_candidates:
            return 0.0
        return round(self.direct_apply_verified / self.direct_apply_candidates, 4)

    @classmethod
    def record(cls, source, metrics_dict: dict, *, strategy_tier: str = "", started_at=None, finished_at=None):
        """Persist one RunMetrics.to_dict() output as a ScraperRun row.

        Thin adapter so orchestrator._process_jobs doesn't need to know this
        model's field names - it just passes the dict it already builds.
        """
        from django.utils import timezone
        now = timezone.now()
        return cls.objects.create(
            source=source,
            provider=metrics_dict.get("provider", ""),
            strategy_tier=strategy_tier,
            started_at=started_at or now,
            finished_at=finished_at or now,
            fetched=metrics_dict.get("fetched", 0),
            normalized=metrics_dict.get("normalized", 0),
            created=metrics_dict.get("created", 0),
            updated=metrics_dict.get("updated", 0),
            duplicates=metrics_dict.get("duplicates", 0),
            verified=metrics_dict.get("verified", 0),
            errors=metrics_dict.get("errors", 0),
            publishable=metrics_dict.get("publishable", 0),
            indexed=metrics_dict.get("indexed", 0),
            direct_apply_candidates=metrics_dict.get("direct_apply_candidate", 0),
            direct_apply_verified=metrics_dict.get("direct_apply_verified", 0),
            rejected_total=metrics_dict.get("rejected_total", 0),
            rejected_breakdown=metrics_dict.get("rejected", {}) or {},
            degraded=bool(metrics_dict.get("degraded", False)),
            zero_yield_anomaly=bool(metrics_dict.get("zero_yield_anomaly", False)),
        )


class ScraperDeadLetter(UUIDModel):
    """03-scraping task 2: a source run that failed after its retry budget (Source.retry_max).

    Lives here until an admin retries it (queues a fresh run) or dismisses it with a note.
    """

    STATUS_CHOICES = [("pending", "Pending"), ("retried", "Retried"), ("dismissed", "Dismissed")]

    source = models.ForeignKey("jobs.Source", on_delete=models.CASCADE, related_name="dead_letters")
    error = models.TextField(blank=True)
    attempts = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending", db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_note = models.CharField(max_length=300, blank=True)

    class Meta:
        db_table = "scraper_dead_letter"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"], name="scraper_dl_status_idx")]

    def __str__(self):
        return f"{self.source_id}: {self.status}"


class SourceProposal(UUIDModel):
    """A discovered employer waiting for staff review (spec 03 discovery).

    Aggregator-based discovery (JobSpy on Indeed) and Common Crawl only ever produce proposals: no fetch happens
    when one is queued, no Source is created, nothing is activated, and no aggregator apply URL is stored anywhere.
    `dedupe_key` is the employer's domain (or "platform:slug", or "name:<canonical name>") so the same employer is
    queued once, and a dismissed one is not queued again. Accepting opens the careers-URL wizard pre-filled; the
    wizard's create call links the new Source back here.
    """

    STATUS_OPEN, STATUS_ACCEPTED, STATUS_DISMISSED = "open", "accepted", "dismissed"
    STATUS_CHOICES = [(STATUS_OPEN, "Open"), (STATUS_ACCEPTED, "Accepted"), (STATUS_DISMISSED, "Dismissed")]
    REGION_CHOICES = [("egypt", "Egypt"), ("gulf", "Gulf"), ("other", "Other")]

    dedupe_key = models.CharField(max_length=300, unique=True)
    name = models.CharField(max_length=200)
    domain = models.CharField(max_length=255, blank=True, db_index=True)
    careers_url = models.URLField(max_length=500, blank=True)
    platform = models.CharField(max_length=30, blank=True)
    slug = models.CharField(max_length=150, blank=True)
    board_url = models.URLField(max_length=500, blank=True)
    origin = models.CharField(max_length=30, db_index=True, help_text="jobspy_egypt | jobspy_gulf | common_crawl")
    region = models.CharField(max_length=10, choices=REGION_CHOICES, blank=True, db_index=True)
    country = models.CharField(max_length=2, blank=True)
    evidence = models.JSONField(default=dict, blank=True, help_text="Counts and sample titles only; never an aggregator URL")
    seen_count = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)
    source = models.ForeignKey("jobs.Source", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="proposals")

    class Meta:
        db_table = "scraper_source_proposal"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.origin}, {self.status})"


class SourceCredential(UUIDModel):
    """A connector secret for one Source (today: the Comeet careers token), encrypted at rest.

    The Source slug holds only the public company id. The secret is never copied into a slug, a company
    identity, an audit row or a log line.
    """

    source = models.OneToOneField("jobs.Source", on_delete=models.CASCADE, related_name="credential")
    secret = EncryptedCharField(max_length=200)

    class Meta:
        db_table = "scraper_source_credential"

    def __str__(self):
        return f"credential for {self.source_id}"
