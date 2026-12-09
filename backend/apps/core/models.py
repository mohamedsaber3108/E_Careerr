import uuid
import random
from django.db import models
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class TimeStampedModel(models.Model):
    """Abstract base model providing created_at and updated_at timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDModel(TimeStampedModel):
    """Abstract base model providing uuid as a public-facing identifier."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)

    class Meta:
        abstract = True


class SoftDeleteModel(UUIDModel):
    """Abstract base model providing soft-delete functionality."""

    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True

    def soft_delete(self):
        from django.utils import timezone
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=["is_deleted", "deleted_at"])




class ActivityLog(models.Model):
    """Admin audit log for tracking user actions."""

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    action = models.CharField(max_length=200, db_index=True)
    target_type = models.CharField(max_length=100, blank=True, db_index=True)
    target_id = models.CharField(max_length=100, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "core_activitylog"
        ordering = ["-created_at"]
        verbose_name = "Activity Log"
        verbose_name_plural = "Activity Logs"

    def __str__(self):
        return f"{self.action} by {self.user} at {self.created_at}"


def media_upload_path(instance, filename):
    return f"media/{instance.uuid}/{filename}"


class Media(UUIDModel):
    """Uploaded media files (images, etc.)."""

    MIME_TYPE_CHOICES = [
        ("image/jpeg", "JPEG Image"),
        ("image/png", "PNG Image"),
        ("image/gif", "GIF Image"),
        ("image/webp", "WebP Image"),
        ("image/svg+xml", "SVG Image"),
        ("application/pdf", "PDF Document"),
    ]

    filename = models.CharField(max_length=255)
    file = models.FileField(upload_to=media_upload_path)
    size = models.PositiveIntegerField(help_text="File size in bytes")
    mime_type = models.CharField(max_length=100)
    uploaded_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_media",
    )

    class Meta:
        db_table = "core_media"
        ordering = ["-created_at"]
        verbose_name = "Media"
        verbose_name_plural = "Media"

    def __str__(self):
        return self.filename


class PlatformConfig(models.Model):
    """
    Single-row global platform configuration.
    All settings editable from admin.
    """
    
    # Scraping configuration
    scrape_interval_hours = models.IntegerField(
        default=6,
        help_text="How often to run full scrape"
    )
    url_verify_interval_h = models.IntegerField(
        default=24,
        help_text="How often to verify apply URLs"
    )
    legitimacy_threshold = models.FloatField(
        default=0.6,
        help_text="Minimum legitimacy score (0.0-1.0)"
    )
    max_job_age_days = models.IntegerField(
        default=90,
        help_text="Auto-expire jobs older than this"
    )
    
    # Recommendation engine
    min_match_score_alert = models.IntegerField(
        default=70,
        help_text="Minimum score to trigger job alert"
    )
    max_alerts_per_day = models.IntegerField(
        default=5,
        help_text="Maximum job alerts per user per day"
    )
    match_weights = models.JSONField(
        default=dict,
        help_text="Scoring weights by dimension"
    )
    
    # Email configuration
    email_rotation_mode = models.CharField(
        max_length=20,
        default='round_robin',
        choices=[
            ('round_robin', 'Round Robin'),
            ('least_used', 'Least Used'),
            ('priority', 'Priority Order'),
        ]
    )
    digest_weekday = models.IntegerField(
        default=1,
        help_text="1=Monday, 7=Sunday"
    )
    digest_hour = models.IntegerField(
        default=9,
        help_text="Hour to send digest (0-23)"
    )
    re_engagement_days = models.IntegerField(
        default=7,
        help_text="Send re-engagement email after X days inactive"
    )
    
    # Platform controls
    require_admin_job_review = models.BooleanField(
        default=False,
        help_text="Require admin approval for employer-posted jobs"
    )
    maintenance_mode = models.BooleanField(default=False)
    
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        blank=True,
        related_name='platform_config_updates'
    )
    
    class Meta:
        verbose_name = 'Platform Configuration'
        verbose_name_plural = 'Platform Configuration'
    
    def save(self, *args, **kwargs):
        # Enforce single row
        self.pk = 1
        super().save(*args, **kwargs)
    
    def __str__(self):
        return "Platform Configuration"


class ProxyPool(models.Model):
    """
    Proxy rotation pool for scrapers.
    Used for sources that require proxies (LinkedIn, Indeed).
    """
    host = models.CharField(max_length=200)
    port = models.IntegerField()
    username = models.CharField(max_length=100, blank=True)
    password = models.CharField(max_length=100, blank=True)
    
    is_active = models.BooleanField(default=True)
    last_used = models.DateTimeField(null=True, blank=True)
    fail_count = models.IntegerField(default=0)
    
    added_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = 'Proxy'
        verbose_name_plural = 'Proxy Pool'
    
    def __str__(self):
        return f"{self.host}:{self.port}"


class PipelineHealth(models.Model):
    """
    Tracks health status of each background task.
    Visible in admin dashboard.
    """
    task_name = models.CharField(max_length=100, unique=True)
    
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_status = models.CharField(
        max_length=20,
        default='never',
        choices=[
            ('never', 'Never Run'),
            ('running', 'Running'),
            ('success', 'Success'),
            ('failed', 'Failed'),
        ]
    )
    last_duration = models.FloatField(
        null=True,
        blank=True,
        help_text="Duration in seconds"
    )
    last_error = models.TextField(blank=True)
    
    run_count = models.IntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = 'Pipeline Health'
        verbose_name_plural = 'Pipeline Health'
        ordering = ['task_name']
    
    def __str__(self):
        return f"{self.task_name} - {self.last_status}"


# ============================================================================
# Rule Engine (Week 13)
# ============================================================================

class Rule(UUIDModel):
    """
    Configurable rule for automated actions based on conditions.
    
    Rules are evaluated against context data and can trigger actions
    like recommendations, alerts, flags, reminders, or celebrations.
    
    Fields:
        name: Human-readable rule name
        description: Detailed explanation of what the rule does
        category: Classification (job, user, career, notification, etc.)
        conditions: JSONB with condition tree (ALL/ANY/NOT operators)
        action_type: Type of action to execute
        action_params: Parameters for the action
        is_active: Whether the rule is currently active
        priority: Evaluation order (higher = evaluated first)
    """
    
    CATEGORY_CHOICES = [
        ('job', 'Job Quality'),
        ('user', 'User Profile'),
        ('career', 'Career Progression'),
        ('notification', 'Notifications'),
        ('employer', 'Employer Actions'),
        ('celebration', 'Milestones'),
    ]
    
    ACTION_TYPE_CHOICES = [
        ('recommend', 'Recommend'),
        ('alert', 'Alert'),
        ('flag', 'Flag'),
        ('remind', 'Remind'),
        ('celebrate', 'Celebrate'),
        ('recommend_employer', 'Recommend to Employer'),
        ('request_cv_update', 'Request CV Update'),
    ]
    
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=30,
        choices=CATEGORY_CHOICES,
        db_index=True
    )
    
    conditions = models.JSONField(
        default=dict,
        help_text="Condition tree: {operator: 'ALL'|'ANY'|'NOT', conditions: [...], field, operator, value}"
    )
    
    action_type = models.CharField(
        max_length=30,
        choices=ACTION_TYPE_CHOICES,
        db_index=True
    )
    
    action_params = models.JSONField(
        default=dict,
        help_text="Action-specific parameters"
    )
    
    is_active = models.BooleanField(default=True, db_index=True)
    priority = models.IntegerField(default=0, db_index=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = "core_rule"
        ordering = ['-priority', 'name']
        verbose_name = "Rule"
        verbose_name_plural = "Rules"
    
    def __str__(self):
        return f"{self.name} ({self.category})"


# ============================================================================
# Enhanced FeatureFlag (Week 13)
# ============================================================================

class FeatureFlag(UUIDModel):
    """Enhanced feature flags with A/B testing and targeting."""
    
    key = models.CharField(max_length=100, unique=True, db_index=True)
    label = models.CharField(max_length=200)
    description = models.TextField(blank=True, null=True)
    is_enabled = models.BooleanField(default=False)
    
    # Enhanced fields
    enabled_for_users = models.JSONField(
        default=list,
        help_text="List of user IDs who have this feature enabled"
    )
    enabled_percentage = models.IntegerField(
        default=0,
        help_text="Percentage of users to enable this feature for (0-100)"
    )
    regions = models.JSONField(
        default=list,
        help_text="List of regions where this feature is enabled"
    )
    employer_only = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    category = models.CharField(
        max_length=50,
        blank=True,
        help_text="Feature category for grouping"
    )
    
    metadata = models.JSONField(default=dict, blank=True)

    MATURITY_CONCEPT = "concept"
    MATURITY_BETA = "beta"
    MATURITY_LIVE = "live"
    MATURITY_CHOICES = [
        (MATURITY_CONCEPT, _("Concept")),
        (MATURITY_BETA, _("Beta")),
        (MATURITY_LIVE, _("Live")),
    ]
    maturity = models.CharField(
        max_length=10, choices=MATURITY_CHOICES, default=MATURITY_LIVE,
        help_text=_("How finished the feature is. The public site shows a Beta label for beta features."),
    )

    class Meta:
        db_table = "core_featureflag"
        ordering = ["key"]
        verbose_name = "Feature Flag"
        verbose_name_plural = "Feature Flags"
    
    def __str__(self):
        return f"{self.label} ({'on' if self.is_enabled else 'off'})"
    
    def is_available_for_user(self, user=None):
        """Check if feature is available for a specific user."""
        import random
        
        # Check if expired
        if self.expires_at and timezone.now() > self.expires_at:
            return False
        
        # Check if enabled
        if not self.is_enabled:
            return False
        
        # Check employer-only flag
        if self.employer_only and (not user or not user.is_employer):
            return False
        
        # Check user-specific override
        if user and user.id and str(user.id) in self.enabled_for_users:
            return True
        
        # Check percentage-based A/B
        if self.enabled_percentage > 0:
            if user and user.id:
                # Deterministic based on user ID
                hash_val = hash(str(user.id) + self.key) % 100
                return hash_val < self.enabled_percentage
            else:
                # Random for anonymous
                return random.random() * 100 < self.enabled_percentage
        
        # Check region
        if self.regions and user and hasattr(user, 'profile') and user.profile:
            user_region = user.profile.country or user.profile.city
            if user_region and user_region not in self.regions:
                return False
        
        return True


class FeatureOverride(models.Model):
    """Spec 01 task 4: switch one feature on or off for one scope.

    The global switch is FeatureFlag.is_enabled and it is the kill switch: when
    it is off the feature is off for everybody. An override can switch the
    feature OFF for a scope at any time, or ON for a scope while the global
    switch is on. Order: user, company, plan, audience.
    """

    SCOPE_USER = "user"
    SCOPE_COMPANY = "company"
    SCOPE_PLAN = "plan"
    SCOPE_AUDIENCE = "audience"
    SCOPE_CHOICES = [
        (SCOPE_USER, "User"), (SCOPE_COMPANY, "Company"), (SCOPE_PLAN, "Plan"), (SCOPE_AUDIENCE, "Audience"),
    ]

    flag = models.ForeignKey(FeatureFlag, on_delete=models.CASCADE, related_name="overrides")
    scope_type = models.CharField(max_length=10, choices=SCOPE_CHOICES)
    scope_id = models.CharField(max_length=64, help_text="User id, company uuid, plan key, or audience name")
    enabled = models.BooleanField()
    reason = models.CharField(max_length=300, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_feature_override"
        constraints = [
            models.UniqueConstraint(fields=["flag", "scope_type", "scope_id"], name="core_flag_override_unique"),
        ]
        ordering = ["flag_id", "scope_type", "scope_id"]

    def __str__(self):
        return f"{self.flag.key} {self.scope_type}:{self.scope_id} -> {'on' if self.enabled else 'off'}"


# ============================================================================
# GitHub Integration (Week 13)
# ============================================================================

class GitHubConnection(UUIDModel):
    """
    GitHub OAuth connection for a user.
    
    Stores GitHub OAuth tokens and connection metadata.
    """
    
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='github_connections',
        db_index=True
    )
    
    # GitHub connection details
    github_id = models.CharField(max_length=100, unique=True)
    username = models.CharField(max_length=100)
    access_token = models.TextField()  # Encrypted in production
    refresh_token = models.TextField(blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    
    # Connection metadata
    avatar_url = models.URLField(blank=True)
    profile_url = models.URLField(blank=True)
    email = models.EmailField(blank=True)
    name = models.CharField(max_length=200, blank=True)
    company = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=200, blank=True)
    
    # Last sync
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_sync_status = models.CharField(
        max_length=20,
        default='pending',
        choices=[
            ('pending', 'Pending'),
            ('success', 'Success'),
            ('failed', 'Failed'),
        ]
    )
    last_sync_error = models.TextField(blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = "core_github_connection"
        verbose_name = "GitHub Connection"
        verbose_name_plural = "GitHub Connections"
    
    def __str__(self):
        return f"{self.username} ({self.user.email})"


class PortfolioAnalysis(UUIDModel):
    """
    Analysis of a user's portfolio URL.
    
    Stores AI-analyzed portfolio data including technologies,
    projects, and quality metrics.
    """
    
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='portfolio_analyses',
        db_index=True
    )
    
    # Portfolio URL
    url = models.URLField()
    domain = models.CharField(max_length=200, blank=True)
    
    # Analysis results
    technologies = models.JSONField(
        default=list,
        help_text="List of technologies detected"
    )
    projects = models.JSONField(
        default=list,
        help_text="List of projects with details"
    )
    quality_score = models.FloatField(
        null=True,
        blank=True,
        help_text="AI-calculated quality score (0-1)"
    )
    completeness_score = models.FloatField(
        null=True,
        blank=True,
        help_text="How complete the portfolio is (0-1)"
    )
    
    # Detailed analysis
    tech_stack = models.JSONField(
        default=dict,
        help_text="Detailed tech stack breakdown"
    )
    project_count = models.IntegerField(default=0)
    star_count = models.IntegerField(default=0)
    contribution_count = models.IntegerField(default=0)
    
    # AI observations
    observations = models.JSONField(
        default=dict,
        help_text="AI-generated observations about the portfolio"
    )
    
    # Status
    status = models.CharField(
        max_length=20,
        default='pending',
        choices=[
            ('pending', 'Pending'),
            ('analyzing', 'Analyzing'),
            ('completed', 'Completed'),
            ('failed', 'Failed'),
        ]
    )
    error_message = models.TextField(blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = "core_portfolio_analysis"
        verbose_name = "Portfolio Analysis"
        verbose_name_plural = "Portfolio Analyses"
    
    def __str__(self):
        return f"Portfolio: {self.url} ({self.status})"


# ============================================================================
# Packages / Entitlements (Phase 7b.2)
# ============================================================================

class SubscriptionPlan(UUIDModel):
    """
    Defines what a plan unlocks — feature flags, limits, AI access.
    No payment/billing fields: pure entitlement bookkeeping.
    """

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    feature_flags = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Feature gating map {feature_key: bool}. An explicit False disables "
            "that feature for the plan; unset keys stay enabled (so new features "
            "aren't silently locked out). A legacy list of enabled keys is still "
            "honored for backward compatibility."
        ),
    )
    job_posting_limit = models.IntegerField(
        default=5,
        help_text="Max active job postings. 0 = unlimited.",
    )
    candidate_search_limit = models.IntegerField(
        default=50,
        help_text="Max candidate discoveries per month. 0 = unlimited.",
    )
    seat_limit = models.IntegerField(
        default=0,
        help_text="Max active team seats for a company on this plan. 0 = unlimited.",
    )
    ai_features_enabled = models.BooleanField(
        default=False,
        help_text="Whether AI-powered features (ranking, matching) are available",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "core_subscription_plan"
        ordering = ["name"]

    def __str__(self):
        return self.name


class CompanySubscription(UUIDModel):
    """
    Links a Company to a SubscriptionPlan with a status lifecycle.
    """

    STATUS_CHOICES = [
        ("trial", "Trial"),
        ("active", "Active"),
        ("suspended", "Suspended"),
        ("cancelled", "Cancelled"),
    ]

    company = models.ForeignKey(
        "jobs.Company",
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="trial")
    started_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "core_company_subscription"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.company} — {self.plan.name} ({self.status})"


class UserSubscription(UUIDModel):
    """
    Links an individual User to a SubscriptionPlan with a status lifecycle.

    Deliberately mirrors CompanySubscription field-for-field so the entitlement
    engine treats an individual and an organization as the SAME kind of subject
    (one plan definition, one gating path) — the only difference is which column
    the subscription hangs off. This keeps the entitlement logic unified instead
    of forking into a parallel individual-only code path.
    """

    STATUS_CHOICES = CompanySubscription.STATUS_CHOICES

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="user_subscriptions",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="trial")
    started_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "core_user_subscription"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.user} — {self.plan.name} ({self.status})"


class AdminRoleAssignment(models.Model):
    """A-01: one admin role (bundle in apps/core/rbac.py) given to one user.

    role="admin" users and superusers hold their bundle without a row; rows
    are for every other role. Unique per user and role.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_roles"
    )
    role = models.CharField(max_length=40, db_index=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="admin_roles_granted",
    )
    reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Spec 01 task 1.3: a role can expire. Null means it never expires.
    expires_at = models.DateTimeField(null=True, blank=True)
    # Spec 01 6.2 resource-level restriction: {"sources": [uuid, ...], "companies": [uuid, ...]}. A kind that is
    # missing or empty means no limit for that kind. Read through rbac.resource_limit / rbac.assigned_ids.
    resource_limits = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "core_admin_role_assignment"
        constraints = [
            models.UniqueConstraint(fields=["user", "role"], name="core_admin_role_unique_user_role"),
        ]
        ordering = ["user_id", "role"]

    def __str__(self):
        return f"{self.user_id}: {self.role}"


class CustomRole(models.Model):
    """Spec 01 task 1.3: a staff role made from catalogue permissions in the admin UI.

    It is given with AdminRoleAssignment.role = "custom:<id>". Editing bumps
    `version` and keeps the old permission list in `history`. Built-in bundles
    stay in rbac.ROLE_BUNDLES; rows with is_template=True are editable copies.
    """

    name = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=300, blank=True)
    permissions = models.JSONField(default=list)
    version = models.PositiveIntegerField(default=1)
    history = models.JSONField(default=list, blank=True)
    is_template = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    # Spec 01 6.1 scope and context per permission: {"sources.run": {"scope": "assigned"},
    # "finance.refund": {"max_amount": 5000}}. A code that is not listed means scope all, no threshold.
    scopes = models.JSONField(default=dict, blank=True)
    # Spec 01 6.3: a row with builtin_key set is the editable copy of ROLE_BUNDLES[builtin_key]. rbac reads it for
    # every holder of the built-in role and falls back to the code constant when no row exists.
    builtin_key = models.CharField(max_length=40, blank=True, default="", db_index=True)
    cloned_from = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="clones"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="custom_roles_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "core_custom_role"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} v{self.version}"


class ApprovalRequest(models.Model):
    """Spec 01 task 2.3: a sensitive action waits here for a second person.

    `action` is a key in apps.core.approvals.ACTIONS. The requester can never
    approve their own request. Permissions are checked again when it runs.
    """

    STATUS_CHOICES = [
        ("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"),
        ("expired", "Expired"), ("executed", "Executed"), ("failed", "Failed"),
    ]

    action = models.CharField(max_length=80, db_index=True)
    summary = models.CharField(max_length=300)
    payload = models.JSONField(default=dict)
    risk = models.CharField(max_length=10, default="medium")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending", db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="approval_requests",
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="approval_decisions",
    )
    decision_note = models.CharField(max_length=500, blank=True)
    result = models.JSONField(null=True, blank=True)
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "core_approval_request"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} ({self.status})"


class AdminNotification(models.Model):
    """Spec 01 task 6: an alert for staff. Repeats of the same dedupe_key raise `count`, not new rows."""

    SEVERITY_CHOICES = [("info", "Info"), ("warning", "Warning"), ("high", "High"), ("critical", "Critical")]
    STATUS_CHOICES = [
        ("open", "Open"), ("acknowledged", "Acknowledged"), ("snoozed", "Snoozed"), ("resolved", "Resolved"),
    ]
    CATEGORY_CHOICES = [
        ("payments", "Payments"), ("users", "Users"), ("scraping", "Scraping and sources"),
        ("apply_links", "Broken apply links"), ("health", "Technical health"), ("security", "Security"),
        ("ai", "AI budget and failures"), ("approvals", "Approvals"),
    ]

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, db_index=True)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, db_index=True)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    dedupe_key = models.CharField(max_length=200, db_index=True)
    entity_ref = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=14, choices=STATUS_CHOICES, default="open", db_index=True)
    count = models.PositiveIntegerField(default=1)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(default=timezone.now)
    snoozed_until = models.DateTimeField(null=True, blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_notifications",
    )
    notes = models.JSONField(default=list, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    # M17.2b: email delivery of high and critical alerts, and reopening
    delivery_status = models.CharField(max_length=24, blank=True, default="")  # sent, failed, no_recipients, maintenance, known_issue
    delivered_at = models.DateTimeField(null=True, blank=True)
    reopened_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "core_admin_notification"
        ordering = ["-last_seen"]
        constraints = [
            models.UniqueConstraint(
                fields=["dedupe_key"], condition=~models.Q(status="resolved"),
                name="core_admin_notification_open_dedupe",
            ),
        ]

    def __str__(self):
        return f"[{self.severity}] {self.title}"


class ExportJob(models.Model):
    """Spec 01 task 8: a controlled data export (reason, preview count, masking, expiry, audit)."""

    STATUS_CHOICES = [
        ("awaiting_approval", "Awaiting approval"), ("queued", "Queued"), ("running", "Running"),
        ("done", "Done"), ("failed", "Failed"), ("expired", "Expired"),
    ]

    kind = models.CharField(max_length=40)
    params = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="queued", db_index=True)
    row_count = models.PositiveIntegerField(default=0)
    file_path = models.CharField(max_length=500, blank=True)
    error = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="export_jobs",
    )
    approval = models.ForeignKey(ApprovalRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "core_export_job"
        ordering = ["-created_at"]


class AdminUserNote(models.Model):
    """Spec 01 task 7: an internal note on a user, visible to staff only."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_notes")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+",
    )
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "core_admin_user_note"
        ordering = ["-created_at"]


class AuditQuerySet(models.QuerySet):
    """CAR-ADM-03: audit rows are insert-only; bulk update and delete are refused."""

    def update(self, **kwargs):
        raise PermissionError("AuditEvent rows cannot be updated")

    def delete(self):
        raise PermissionError("AuditEvent rows cannot be deleted")


class AuditEvent(models.Model):
    """One admin action or denied attempt (apps/core/audit.py). Insert-only."""

    RESULT_CHOICES = [("allowed", "Allowed"), ("denied", "Denied"), ("error", "Error")]

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="audit_events",
    )
    actor_email = models.CharField(max_length=254, blank=True)
    action = models.CharField(max_length=120, db_index=True)
    target = models.CharField(max_length=300, blank=True)
    method = models.CharField(max_length=10, blank=True)
    path = models.CharField(max_length=500, blank=True)
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    result = models.CharField(max_length=10, choices=RESULT_CHOICES, db_index=True)
    ip = models.CharField(max_length=45, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        db_table = "core_audit_event"
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("AuditEvent rows cannot be updated")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("AuditEvent rows cannot be deleted")

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor_email} {self.action} ({self.result})"


from apps.core.models_cms import CmsBlock, CmsVersion  # noqa: E402,F401  (spec 04 task 5)
from apps.core.saved_views import SavedView  # noqa: E402,F401  (P01 saved views)
from apps.core.redirects import Redirect  # noqa: E402,F401  (P01 redirects)
from apps.core.permission_denies import StaffPermissionDeny  # noqa: E402,F401  (P01 deny rules)
from apps.core.ui_preferences import StaffUiPreference  # noqa: E402,F401  (P01 console preferences)
from apps.core.models_admin_job import AdminJob  # noqa: E402,F401  (M4.4 background admin jobs)
