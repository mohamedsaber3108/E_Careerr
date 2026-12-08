"""
Monitoring & Observability Models

This module defines models for tracking system health, performance metrics,
and monitoring data for the E-Career platform.
"""

from django.db import models
from django.utils import timezone


class HealthCheck(models.Model):
    """
    Health check record for system components.
    
    Tracks the health status of various system components
    including database, Redis, and Celery workers.
    """
    
    COMPONENT_CHOICES = [
        ('database', 'Database'),
        ('redis', 'Redis'),
        ('celery', 'Celery'),
        ('sentry', 'Sentry'),
        ('api', 'API'),
    ]
    
    STATUS_CHOICES = [
        ('healthy', 'Healthy'),
        ('degraded', 'Degraded'),
        ('unhealthy', 'Unhealthy'),
    ]
    
    component = models.CharField(
        max_length=50,
        choices=COMPONENT_CHOICES,
        help_text="The system component being checked"
    )
    
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        help_text="The health status"
    )
    
    response_time_ms = models.FloatField(
        null=True,
        blank=True,
        help_text="Response time in milliseconds"
    )
    
    error_message = models.TextField(
        null=True,
        blank=True,
        help_text="Error message if unhealthy"
    )
    
    checked_at = models.DateTimeField(
        default=timezone.now,
        help_text="When the health check was performed"
    )
    
    class Meta:
        verbose_name = "Health Check"
        verbose_name_plural = "Health Checks"
        ordering = ['-checked_at']
        indexes = [
            models.Index(fields=['component', 'status']),
            models.Index(fields=['-checked_at']),
        ]
    
    def __str__(self):
        return f"{self.component}: {self.status}"


class PerformanceMetric(models.Model):
    """
    Performance metric record.
    
    Tracks system performance metrics over time for
    monitoring and analysis.
    """
    
    METRIC_TYPE_CHOICES = [
        ('cpu_percent', 'CPU Usage (%)'),
        ('memory_percent', 'Memory Usage (%)'),
        ('disk_percent', 'Disk Usage (%)'),
        ('request_count', 'Request Count'),
        ('error_count', 'Error Count'),
        ('response_time_avg', 'Average Response Time (ms)'),
        ('response_time_p95', '95th Percentile Response Time (ms)'),
        ('response_time_p99', '99th Percentile Response Time (ms)'),
        ('active_users', 'Active Users'),
        ('jobs_scraped', 'Jobs Scraped'),
        ('api_calls', 'API Calls'),
    ]
    
    metric_type = models.CharField(
        max_length=50,
        choices=METRIC_TYPE_CHOICES,
        help_text="The type of metric"
    )
    
    value = models.FloatField(
        help_text="The metric value"
    )
    
    tags = models.JSONField(
        null=True,
        blank=True,
        help_text="Additional tags for filtering (e.g., {'endpoint': '/api/v1/jobs'})"
    )
    
    recorded_at = models.DateTimeField(
        default=timezone.now,
        help_text="When the metric was recorded"
    )
    
    class Meta:
        verbose_name = "Performance Metric"
        verbose_name_plural = "Performance Metrics"
        ordering = ['-recorded_at']
        indexes = [
            models.Index(fields=['metric_type', 'recorded_at']),
            models.Index(fields=['recorded_at']),
        ]
    
    def __str__(self):
        return f"{self.metric_type}: {self.value}"


class ErrorLog(models.Model):
    """
    Error log record.
    
    Stores error information for monitoring and debugging.
    """
    
    LEVEL_CHOICES = [
        ('debug', 'Debug'),
        ('info', 'Info'),
        ('warning', 'Warning'),
        ('error', 'Error'),
        ('critical', 'Critical'),
    ]
    
    level = models.CharField(
        max_length=20,
        choices=LEVEL_CHOICES,
        help_text="The log level"
    )
    
    message = models.TextField(
        help_text="The error message"
    )
    
    traceback = models.TextField(
        null=True,
        blank=True,
        help_text="Full traceback if available"
    )
    
    extra_data = models.JSONField(
        null=True,
        blank=True,
        help_text="Additional data (user_id, request_id, etc.)"
    )
    
    sentry_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text="Sentry event ID if sent"
    )
    
    created_at = models.DateTimeField(
        default=timezone.now,
        help_text="When the error was logged"
    )
    
    class Meta:
        verbose_name = "Error Log"
        verbose_name_plural = "Error Logs"
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['level', 'created_at']),
            models.Index(fields=['created_at']),
        ]
    
    def __str__(self):
        return f"{self.level}: {self.message[:100]}"


class SyntheticCheckResult(models.Model):
    """One synthetic probe result (own-site page/API check or the daily
    direct-link sample, name='direct_link_sample')."""

    name = models.CharField(max_length=100)
    url = models.CharField(max_length=500, blank=True, default='')
    status_code = models.IntegerField(default=0)
    latency_ms = models.FloatField(null=True, blank=True)
    passed = models.BooleanField(default=False)
    error_message = models.TextField(blank=True, default='')
    detail = models.JSONField(null=True, blank=True)
    checked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-checked_at']
        indexes = [models.Index(fields=['name', '-checked_at'])]

    def __str__(self):
        return f"{self.name}: {'pass' if self.passed else 'fail'}"


class UptimeRecord(models.Model):
    """
    Uptime record for monitoring service availability.
    
    Tracks whether the service was up or down at specific times.
    """
    
    STATUS_CHOICES = [
        ('up', 'Up'),
        ('down', 'Down'),
        ('degraded', 'Degraded'),
    ]
    
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        help_text="The service status"
    )
    
    downtime_minutes = models.FloatField(
        null=True,
        blank=True,
        help_text="Downtime duration in minutes if down"
    )
    
    error_message = models.TextField(
        null=True,
        blank=True,
        help_text="Error message if down"
    )
    
    recorded_at = models.DateTimeField(
        default=timezone.now,
        help_text="When the uptime record was created"
    )
    
    class Meta:
        verbose_name = "Uptime Record"
        verbose_name_plural = "Uptime Records"
        ordering = ['-recorded_at']
        indexes = [
            models.Index(fields=['status', 'recorded_at']),
            models.Index(fields=['-recorded_at']),
        ]
    
    def __str__(self):
        return f"{self.status} at {self.recorded_at}"


class Incident(models.Model):
    """One operational incident (spec 09 task 1/5). Opened by a failed synthetic check, a
    critical admin alert, or by staff. Moves open -> acknowledged -> resolved; after it is
    resolved staff may add a post-incident review. Behind the `incident_center` switch."""

    SEVERITY_CHOICES = [("info", "Info"), ("warning", "Warning"), ("high", "High"), ("critical", "Critical")]
    STATUS_CHOICES = [("open", "Open"), ("acknowledged", "Acknowledged"), ("resolved", "Resolved")]
    SOURCE_CHOICES = [("synthetic", "Synthetic check"), ("alert", "Critical alert"), ("manual", "Opened by staff")]

    title = models.CharField(max_length=200)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, db_index=True)
    status = models.CharField(max_length=14, choices=STATUS_CHOICES, default="open", db_index=True)
    source = models.CharField(max_length=12, choices=SOURCE_CHOICES, default="manual")
    dedupe_key = models.CharField(max_length=200, blank=True, default="", db_index=True)
    opened_at = models.DateTimeField(default=timezone.now)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # post-incident review (filled after resolve)
    review_summary = models.TextField(blank=True, default="")
    review_root_cause = models.TextField(blank=True, default="")
    review_follow_ups = models.TextField(blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-opened_at']
        indexes = [models.Index(fields=['status', 'dedupe_key'])]
        constraints = [
            models.UniqueConstraint(
                fields=['dedupe_key'], condition=~models.Q(status='resolved') & ~models.Q(dedupe_key=''),
                name='monitoring_incident_open_dedupe'),
        ]

    def __str__(self):
        return f"#{self.pk} {self.severity} {self.title}"


class IncidentEntry(models.Model):
    """One line of an incident timeline."""

    KIND_CHOICES = [("opened", "Opened"), ("auto", "Automatic update"), ("note", "Note"),
                    ("status", "Status change"), ("review", "Review")]

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name='entries')
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default="note")
    text = models.TextField()
    author = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created_at', 'id']


class Issue(models.Model):
    """Bug and issue center (Super Admin spec). Filled by synthetic checks, error tracking, signed-in
    users ("report a problem") and staff. Behind the `issue_center` switch."""

    SEVERITY_CHOICES = [("info", "Info"), ("warning", "Warning"), ("high", "High"), ("critical", "Critical")]
    SOURCE_CHOICES = [("synthetic", "Synthetic check"), ("error", "Error tracking"),
                      ("user-report", "User report"), ("admin", "Staff")]
    STATUS_CHOICES = [("open", "Open"), ("triaged", "Triaged"), ("fixed", "Fixed"), ("wontfix", "Won't fix")]

    title = models.CharField(max_length=200)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default="warning", db_index=True)
    source = models.CharField(max_length=12, choices=SOURCE_CHOICES, default="admin", db_index=True)
    status = models.CharField(max_length=8, choices=STATUS_CHOICES, default="open", db_index=True)
    incident = models.ForeignKey(Incident, on_delete=models.SET_NULL, null=True, blank=True, related_name="issues")
    assignee = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='+')
    notes_en = models.TextField(blank=True, default="")
    notes_ar = models.TextField(blank=True, default="")
    # user reports: only the user id, the page and the text they typed
    reporter = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='+')
    page_url = models.CharField(max_length=500, blank=True, default="")
    report_text = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    # M18.3: where and when the problem shows up, and how many people it touches
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=80, blank=True, default="")
    build_commit = models.CharField(max_length=40, blank=True, default="", help_text="Build or commit the problem was seen on")
    affected_users = models.PositiveIntegerField(default=0, help_text="How many users are affected (0 = not known)")
    impact = models.CharField(max_length=300, blank=True, default="", help_text="Short description of the impact")
    # M18.4: a known issue keeps its alerts quiet until it expires (empty = until staff end it)
    known_issue = models.BooleanField(default=False, db_index=True)
    known_until = models.DateTimeField(null=True, blank=True)
    alert_key = models.CharField(max_length=200, blank=True, default="", db_index=True,
                                 help_text="Dedupe key of the staff alert this known issue covers")

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"#{self.pk} {self.title}"

    def save(self, *args, **kwargs):
        now = timezone.now()
        if self.first_seen_at is None:
            self.first_seen_at = self.created_at or now
        if self.last_seen_at is None:
            self.last_seen_at = self.first_seen_at
        super().save(*args, **kwargs)

    @property
    def known_active(self) -> bool:
        return bool(self.known_issue and (self.known_until is None or self.known_until > timezone.now()))


class MaintenanceWindow(models.Model):
    """Planned maintenance (M17.2b). Staff alerts raised inside an active window are still recorded but nobody is
    emailed. `categories` is a comma list of alert categories; empty covers all of them."""

    name = models.CharField(max_length=120)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    categories = models.CharField(max_length=200, blank=True, default="",
                                  help_text="Comma list of alert categories (health, scraping, ...). Empty = all.")
    reason = models.CharField(max_length=300, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-starts_at']

    def __str__(self):
        return self.name

    @classmethod
    def covering(cls, category: str, now=None):
        now = now or timezone.now()
        for w in cls.objects.filter(is_active=True, starts_at__lte=now, ends_at__gt=now):
            cats = [c.strip() for c in w.categories.split(",") if c.strip()]
            if not cats or category in cats:
                return w
        return None


class OnCallContact(models.Model):
    """Who gets an email for a high or critical staff alert when nobody is assigned to it (M17.2b)."""

    name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} <{self.email}>"


class TestRun(models.Model):
    """One imported CI test run (JUnit XML)."""

    __test__ = False  # not a pytest class

    sha = models.CharField(max_length=40, db_index=True)
    label = models.CharField(max_length=100, blank=True, default="")
    passed = models.PositiveIntegerField(default=0)
    failed = models.PositiveIntegerField(default=0)
    skipped = models.PositiveIntegerField(default=0)
    duration_seconds = models.FloatField(default=0)
    imported_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-imported_at', '-id']


class TestFailure(models.Model):
    __test__ = False

    run = models.ForeignKey(TestRun, on_delete=models.CASCADE, related_name='failures')
    test_id = models.CharField(max_length=300, db_index=True)
    kind = models.CharField(max_length=7, default="failure")  # failure | error
    message = models.CharField(max_length=500, blank=True, default="")


class TestFlake(models.Model):
    """A test that failed in one run and passed in a later run of the same commit."""

    __test__ = False

    sha = models.CharField(max_length=40, db_index=True)
    test_id = models.CharField(max_length=300, db_index=True)
    failed_run = models.ForeignKey(TestRun, on_delete=models.CASCADE, related_name='+')
    passed_run = models.ForeignKey(TestRun, on_delete=models.CASCADE, related_name='+')
    detected_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['sha', 'test_id'], name='monitoring_flake_once')]


class SecuritySummaryRun(models.Model):
    """One run of the scheduled security summary that found something (spec 09 req 2.3).
    `findings` = [{"rule", "severity", "count", "lines"}]; the window lets staff open the audit rows."""

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    window_start = models.DateTimeField()
    window_end = models.DateTimeField()
    severity = models.CharField(max_length=10, default="info")
    findings = models.JSONField(default=list)
    notification_id = models.IntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ['-created_at', '-id']


class ScanReport(models.Model):
    """A dependency or secret scan result (pip-audit, npm-audit, gitleaks). No secret value is stored."""

    KIND_CHOICES = [("pip-audit", "pip-audit"), ("npm-audit", "npm audit"), ("gitleaks", "gitleaks")]

    kind = models.CharField(max_length=10, choices=KIND_CHOICES, db_index=True)
    label = models.CharField(max_length=100, blank=True, default="")
    imported_at = models.DateTimeField(default=timezone.now)
    total = models.PositiveIntegerField(default=0)
    critical = models.PositiveIntegerField(default=0)
    high = models.PositiveIntegerField(default=0)
    moderate = models.PositiveIntegerField(default=0)
    low = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-imported_at', '-id']


class ScanFinding(models.Model):
    report = models.ForeignKey(ScanReport, on_delete=models.CASCADE, related_name='findings')
    severity = models.CharField(max_length=10, default="moderate")
    identifier = models.CharField(max_length=120)  # CVE/GHSA id, advisory title key or gitleaks rule id
    location = models.CharField(max_length=300, blank=True, default="")  # package@version or file:line
    detail = models.CharField(max_length=300, blank=True, default="")  # fixed in ... / short title


class RestoreDrill(models.Model):
    """A backup restore drill staff ran (date, how long, result)."""

    RESULT_CHOICES = [("ok", "Worked"), ("partial", "Worked with problems"), ("failed", "Failed")]

    performed_on = models.DateField()
    duration_minutes = models.PositiveIntegerField()
    result = models.CharField(max_length=8, choices=RESULT_CHOICES)
    notes = models.TextField(blank=True, default="")
    recorded_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-performed_on', '-id']
