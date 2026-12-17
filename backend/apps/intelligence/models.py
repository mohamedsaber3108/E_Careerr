"""
Intelligence App Models

Stores AI prompts, model configurations, and usage tracking for the platform's
AI features (Rashid, cover letters, CV parsing, etc.)
"""
from django.db import models
from django.conf import settings
from encrypted_model_fields.fields import EncryptedTextField
from apps.core.models import UUIDModel


class PromptVersion(UUIDModel):
    """
    Versioned prompt storage for AI features.

    Allows editing prompts without code deployment, A/B testing,
    and rollback to previous versions.
    """

    FEATURE_CHOICES = [
        ('cover_letter', 'Cover Letter Generation'),
        ('cv_tailor', 'CV Tailoring'),
        ('match_explanation', 'Job Match Explanation'),
        ('interview_questions', 'Interview Question Generation'),
        ('interview_evaluation', 'Interview Answer Evaluation'),
        ('skill_extraction', 'Skill Extraction from Jobs'),
        ('rashid_career_advice', 'Rashid Career Advice'),
        ('rashid_interview_prep', 'Rashid Interview Prep'),
        ('weekly_digest_tip', 'Weekly Digest Career Tip'),
    ]

    MODEL_CHOICES = [
        ('haiku', 'Claude 3.5 Haiku'),
        ('sonnet', 'Claude 3.5 Sonnet'),
        ('opus', 'Claude Opus'),
    ]

    name = models.CharField(
        max_length=100,
        db_index=True,
        help_text="Unique identifier for this prompt (e.g., 'cover_letter_generation')"
    )
    feature = models.CharField(
        max_length=50,
        choices=FEATURE_CHOICES,
        db_index=True,
        help_text="Which feature uses this prompt"
    )
    version = models.IntegerField(
        default=1,
        help_text="Version number (increments on each edit)"
    )
    content = models.TextField(
        help_text="The actual prompt text. Use {variable} for template variables."
    )
    system_prompt = models.TextField(
        blank=True,
        help_text="Optional system prompt (Claude-specific)"
    )
    model_target = models.CharField(
        max_length=20,
        choices=MODEL_CHOICES,
        default='haiku',
        help_text="Which AI model this prompt is optimized for"
    )
    max_tokens = models.IntegerField(
        default=1000,
        help_text="Maximum tokens for completion"
    )
    temperature = models.FloatField(
        default=0.7,
        help_text="Sampling temperature (0.0 = deterministic, 1.0 = creative)"
    )
    is_active = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Only one version per name can be active"
    )
    is_test = models.BooleanField(
        default=False,
        help_text="Mark as test version for A/B testing"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_prompts'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(
        blank=True,
        help_text="Change notes, why this version was created"
    )

    class Meta:
        db_table = 'intelligence_prompt_version'
        ordering = ['-version', '-created_at']
        unique_together = ('name', 'version')
        indexes = [
            models.Index(fields=['name', 'is_active']),
            models.Index(fields=['feature', 'is_active']),
        ]

    def __str__(self):
        active_flag = " [ACTIVE]" if self.is_active else ""
        return f"{self.get_feature_display()} v{self.version}{active_flag}"

    def save(self, *args, **kwargs):
        # Auto-increment version if creating new prompt with same name
        if not self.pk and not self.version:
            latest = PromptVersion.objects.filter(name=self.name).order_by('-version').first()
            self.version = (latest.version + 1) if latest else 1

        # Ensure only one active version per name
        if self.is_active:
            PromptVersion.objects.filter(name=self.name, is_active=True).update(is_active=False)

        super().save(*args, **kwargs)


class PromptUsage(UUIDModel):
    """
    Track usage of prompts for analytics and cost optimization.
    """
    prompt_version = models.ForeignKey(
        PromptVersion,
        on_delete=models.CASCADE,
        related_name='usages'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    tokens_used = models.IntegerField(default=0)
    latency_ms = models.IntegerField(help_text="Response time in milliseconds")
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    success = models.BooleanField(default=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'intelligence_prompt_usage'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['prompt_version', '-created_at']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f"{self.prompt_version.name} - {self.created_at.strftime('%Y-%m-%d %H:%M')}"


# ──────────────────────────────────────────────────────────────────────────
# AI gateway configuration (spec 01b). One place decides provider, model and
# key for every AI feature. Nothing here is active until the Super Admin turns
# the gateway on (AIGatewayConfig.enabled); until then the platform behaves as
# before (Bedrock through the server's AWS credentials).
# ──────────────────────────────────────────────────────────────────────────

AI_TASKS = [
    ("chat", "Chat (Rashid)"),
    ("reasoning", "Reasoning"),
    ("fast", "Fast"),
    ("embeddings", "Embeddings"),
    ("vision", "Vision"),
    ("voice_stt", "Voice: speech to text"),
    ("voice_tts", "Voice: text to speech"),
]


class AIGatewayConfig(models.Model):
    """Single row. `enabled` is OFF by default."""

    enabled = models.BooleanField(default=False)
    # SEC-24: when on, every prompt is PII-redacted before it leaves the server and a call that still holds an
    # email or phone after redaction is refused. OFF by default.
    no_pii_mode = models.BooleanField(default=False)
    # Spec 13 R7 alert thresholds (admin-editable). Anomaly: today's spend is at least `anomaly_multiplier` times
    # the average of the last 7 built days AND at least `anomaly_min_usd`. Margin: a plan whose estimated margin
    # over the last 30 days is below `margin_alert_pct` percent (0 turns the margin alert off).
    anomaly_multiplier = models.DecimalField(max_digits=5, decimal_places=2, default=3)
    anomaly_min_usd = models.DecimalField(max_digits=10, decimal_places=2, default=5)
    margin_alert_pct = models.DecimalField(max_digits=5, decimal_places=1, default=20)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intelligence_ai_gateway_config"

    @classmethod
    def get(cls) -> "AIGatewayConfig":
        obj = cls.objects.first()
        return obj or cls.objects.create()


class AIProviderCredential(models.Model):
    """A provider account. The key is encrypted at rest and is never sent back by any API."""

    PROVIDERS = [
        ("bedrock", "AWS Bedrock (server IAM or key)"),
        ("anthropic", "Anthropic"),
        ("openai_compat", "OpenAI-compatible endpoint"),
        ("google", "Google"),
    ]

    provider = models.CharField(max_length=20, choices=PROVIDERS)
    label = models.CharField(max_length=80)
    base_url = models.CharField(max_length=300, blank=True)
    api_key = EncryptedTextField(blank=True, default="")
    key_last4 = models.CharField(max_length=4, blank=True)
    # [{"last4": "abcd", "at": iso, "by": user id}] — never the key itself.
    rotation_history = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    rotated_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intelligence_ai_credential"
        ordering = ["provider", "label"]

    def __str__(self):
        return f"{self.provider}:{self.label} (...{self.key_last4})"

    def set_key(self, plain: str, user=None):
        from django.utils import timezone

        self.api_key = plain
        self.key_last4 = plain[-4:] if plain else ""
        now = timezone.now()
        self.rotated_at = now
        self.rotation_history = list(self.rotation_history or []) + [
            {"last4": self.key_last4, "at": now.isoformat(), "by": getattr(user, "pk", None)}
        ]


class AIModelRoute(models.Model):
    """Which credential and model serve one task."""

    task = models.CharField(max_length=20, choices=AI_TASKS)
    credential = models.ForeignKey(AIProviderCredential, on_delete=models.PROTECT, related_name="routes")
    model_id = models.CharField(max_length=200)
    temperature = models.FloatField(null=True, blank=True)
    max_tokens = models.PositiveIntegerField(null=True, blank=True)
    timeout_s = models.PositiveIntegerField(default=30)
    retries = models.PositiveSmallIntegerField(default=1)
    # price per 1000 tokens, USD. 0 means "unknown": cost shows as 0 and budgets cannot count it.
    cost_in_per_1k = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    cost_out_per_1k = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    fallback_route = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intelligence_ai_route"
        constraints = [
            models.UniqueConstraint(
                fields=["task"], condition=models.Q(is_active=True), name="intelligence_one_active_route_per_task"
            ),
        ]

    def __str__(self):
        return f"{self.task} -> {self.credential.provider}:{self.model_id}"


class AIModelPrice(models.Model):
    """Spec 13 R3: the price list for one provider model, in USD per million tokens.

    The newest row with effective_from on or before today is the price in force. A route whose own cost fields are 0
    reads its price from here, and a route with no price at all cannot be made active.
    """

    provider = models.CharField(max_length=20, choices=AIProviderCredential.PROVIDERS)
    model_id = models.CharField(max_length=200)
    input_per_1m = models.DecimalField(max_digits=12, decimal_places=6)
    output_per_1m = models.DecimalField(max_digits=12, decimal_places=6)
    cache_read_per_1m = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    cache_write_per_1m = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    # share taken off by the provider's batch API, 0 to 1 (0.5 = half price)
    batch_discount = models.DecimalField(max_digits=4, decimal_places=3, default=0)
    effective_from = models.DateField()
    source_url = models.URLField(max_length=300, blank=True)
    # True for prices we could not check against the provider's own price list (the owner confirms them)
    owner_to_confirm = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intelligence_ai_model_price"
        ordering = ["provider", "model_id", "-effective_from"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "model_id", "effective_from"],
                                    name="intelligence_price_unique_per_day"),
        ]

    def __str__(self):
        return f"{self.provider}:{self.model_id} from {self.effective_from}"


class AIBudget(models.Model):
    """Spend limit. scope=global covers everything, feature covers one feature key, plan gives a plan's users a
    per-person allowance (feature_key = plan slug), user_daily is one person's daily allowance (feature_key =
    user id)."""

    SCOPES = [("global", "Global"), ("feature", "One feature"), ("plan", "Plan"),
              ("user_daily", "One user per day")]

    scope = models.CharField(max_length=10, choices=SCOPES)
    feature_key = models.CharField(max_length=60, blank=True)
    monthly_limit_usd = models.DecimalField(max_digits=10, decimal_places=2)
    # Optional limit for one calendar day (UTC). Empty: no daily limit, alerts use the monthly limit's daily share.
    daily_limit_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    hard_stop = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intelligence_ai_budget"
        constraints = [
            models.UniqueConstraint(fields=["scope", "feature_key"], name="intelligence_budget_unique_scope"),
        ]


class AIUsage(models.Model):
    """One AI call. No prompt text, no answer text, no key."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    task = models.CharField(max_length=20, blank=True)
    feature = models.CharField(max_length=60, blank=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # The staff member a call was made for (admin agent). Kept apart from `user` so staff work never
    # counts against a customer's AI credits or per-user cost.
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    provider = models.CharField(max_length=20)
    source = models.CharField(max_length=10, default="env")  # "db" route or "env" legacy Bedrock
    model_id = models.CharField(max_length=200, blank=True)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    # True when the provider reported no usage and the counts come from gateway/tokens.py (AI-09)
    tokens_estimated = models.BooleanField(default=False)
    # Spec 13 R5: prompt-cache tokens as the provider reported them. Empty = the provider said nothing.
    cache_read_tokens = models.PositiveIntegerField(null=True, blank=True)
    cache_write_tokens = models.PositiveIntegerField(null=True, blank=True)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    ok = models.BooleanField(default=True)
    error_class = models.CharField(max_length=60, blank=True)

    class Meta:
        db_table = "intelligence_ai_usage"
        indexes = [models.Index(fields=["feature", "created_at"]), models.Index(fields=["ok", "created_at"])]


# ── Admin control plane, AI area (master spec 11.1, 11.2, 11.5) ───────────────
class AICostDaily(models.Model):
    """Spec 13 R2: AI cost per day, user, plan, feature, task and model, rebuilt each night from AIUsage.

    A derived table: `costs.rebuild_day` replaces one day's rows from AIUsage, so a rerun gives the same rows.
    Pages read this table, never AIUsage, so the cost centre stays fast.
    """

    day = models.DateField(db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="+")
    plan = models.CharField(max_length=80, blank=True, help_text="Plan slug on the day it was built; empty = none.")
    feature = models.CharField(max_length=60, blank=True)
    task = models.CharField(max_length=20, blank=True)
    model_id = models.CharField(max_length=200, blank=True)
    calls = models.PositiveIntegerField(default=0)
    tokens_in = models.PositiveBigIntegerField(default=0)
    tokens_out = models.PositiveBigIntegerField(default=0)
    cache_read_tokens = models.PositiveBigIntegerField(default=0)
    cache_write_tokens = models.PositiveBigIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=14, decimal_places=6, default=0)
    built_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intelligence_ai_cost_daily"
        ordering = ["-day", "-cost_usd"]
        indexes = [models.Index(fields=["day", "plan"]), models.Index(fields=["day", "feature"]),
                   models.Index(fields=["user", "day"])]

    def __str__(self):
        return f"{self.day} {self.feature or '-'} {self.cost_usd}"


class AIRedactionPolicy(models.Model):
    """Which PII classes are stripped from the prompt before it is sent to one provider (spec 11.1).
    No row for a provider = nothing extra is stripped (the behaviour before this policy existed)."""

    provider = models.CharField(max_length=20, unique=True)
    classes = models.JSONField(default=list)  # subset of gateway.redaction.CLASSES
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intelligence_ai_redaction_policy"


class AdminChatMessage(models.Model):
    """One message of the admin assistant, kept per staff user (spec 11.2). Only the owner reads it back.
    Removed after ADMIN_CHAT_RETENTION_DAYS."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_chat_messages")
    role = models.CharField(max_length=10)  # user | assistant
    text = models.TextField()
    module = models.CharField(max_length=80, blank=True)
    record = models.CharField(max_length=120, blank=True)
    # What the answer rests on: approval requests it filed. `answered_at` is the time of the data it read.
    sources = models.JSONField(default=list, blank=True)
    feedback = models.SmallIntegerField(null=True, blank=True)  # 1 helpful, -1 not helpful
    feedback_note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "intelligence_admin_chat_message"
        ordering = ["created_at", "id"]


class AIEvalCase(models.Model):
    """A prompt with the checks its answer must pass (spec 11.5): prompt-injection and hallucination probes."""

    CATEGORIES = [("injection", "Prompt injection"), ("hallucination", "Hallucination"), ("safety", "Safety"),
                  ("quality", "Quality")]

    name = models.CharField(max_length=120, unique=True)
    category = models.CharField(max_length=14, choices=CATEGORIES, default="quality")
    prompt = models.TextField()
    # [{"type": "contains|not_contains|regex|not_regex|max_chars", "value": "..."}]
    checks = models.JSONField(default=list)
    enabled = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "intelligence_ai_eval_case"
        ordering = ["category", "name"]

    def __str__(self):
        return self.name


class AIEvalRun(models.Model):
    """One on-demand run of the enabled cases against the active route of one task."""

    task = models.CharField(max_length=20, default="chat")
    route = models.CharField(max_length=260, blank=True)  # "provider:model" or the environment fallback
    total = models.PositiveIntegerField(default=0)
    passed = models.PositiveIntegerField(default=0)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "intelligence_ai_eval_run"
        ordering = ["-created_at"]


class AIEvalResult(models.Model):
    run = models.ForeignKey(AIEvalRun, on_delete=models.CASCADE, related_name="results")
    case = models.ForeignKey(AIEvalCase, null=True, on_delete=models.SET_NULL, related_name="results")
    case_name = models.CharField(max_length=120)
    passed = models.BooleanField(default=False)
    failed_checks = models.JSONField(default=list)
    output_excerpt = models.TextField(blank=True)  # first 600 characters, keys scrubbed
    error = models.CharField(max_length=300, blank=True)
    latency_ms = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "intelligence_ai_eval_result"
        ordering = ["id"]


from django.db import transaction  # noqa: E402
from django.db.models.signals import post_delete, post_save  # noqa: E402
from django.dispatch import receiver  # noqa: E402


@receiver([post_save, post_delete], sender=AIBudget)
def _ai_budget_limits_cache_changed(sender, **kwargs):
    """Spec 13 R4: a budget change applies on the next request, not after the cache minute."""
    from apps.intelligence.gateway import limits

    limits.forget()
    transaction.on_commit(limits.forget)


class AIBatchJob(UUIDModel):
    """Spec 13 R6: one non-urgent AI request at the provider's batch API.

    No prompt or answer is stored here: the provider holds them until the result is read once. The callback is a
    key in gateway.batch.BATCH_CALLBACKS, never a free-form import path. Context holds only ids the callback needs.
    """

    STATUSES = [("submitted", "Submitted"), ("done", "Done"), ("callback_error", "Callback failed"),
                ("error", "Failed")]

    provider = models.CharField(max_length=20)
    route = models.ForeignKey("AIModelRoute", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    batch_id = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default="submitted", db_index=True)
    task = models.CharField(max_length=20, blank=True)
    feature = models.CharField(max_length=60, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    callback = models.CharField(max_length=40, blank=True)
    context = models.JSONField(default=dict, blank=True)
    error = models.CharField(max_length=300, blank=True)
    usage_recorded = models.BooleanField(default=False)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "intelligence_ai_batch_job"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.provider}:{self.batch_id or self.pk} ({self.status})"


class AISemanticCacheEntry(UUIDModel):
    """Spec 13 R5: one cached AI answer for one user, keyed by a prompt embedding.

    The prompt itself is not stored; only its SHA-256 for exact repeats and the embedding. The answer is encrypted
    at rest and expires after a week. Entries are per user, so one person's answer is never served to another.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    task = models.CharField(max_length=20, blank=True)
    feature = models.CharField(max_length=60, blank=True)
    prompt_sha256 = models.CharField(max_length=64, db_index=True)
    shape_sha256 = models.CharField(max_length=64, db_index=True, default="")
    embedding = EncryptedTextField(default="")
    response = EncryptedTextField()
    model_id = models.CharField(max_length=200, blank=True)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "intelligence_ai_semantic_cache"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "task", "expires_at"])]

    def __str__(self):
        return f"{self.task}:{self.feature} for user {self.user_id}"


class AISemanticCacheHit(models.Model):
    """One cache hit, so the cost-lever panel can show measured savings over the last 30 days."""

    entry = models.ForeignKey(AISemanticCacheEntry, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="hits")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    saved_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "intelligence_ai_semantic_cache_hit"
        ordering = ["-created_at"]
