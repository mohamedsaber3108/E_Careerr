import uuid
from django.db import models
from django.conf import settings
from apps.core.models import UUIDModel
from encrypted_model_fields.fields import EncryptedTextField


class RashidConfig(models.Model):
    """
    Single-row configuration table for Rashid AI.
    All settings editable from admin panel.
    """
    
    # AI Provider settings
    ai_provider = models.CharField(
        max_length=20,
        default='bedrock',
        choices=[
            ('bedrock', 'Amazon Bedrock'),
            ('anthropic', 'Anthropic API'),
        ]
    )
    
    # Bedrock settings
    bedrock_region = models.CharField(max_length=30, default='us-east-1')
    bedrock_model_id = models.CharField(
        max_length=100,
        # claude-sonnet-4-20250514-v1:0 is marked Legacy in AWS Bedrock and
        # access is denied on new/most accounts (confirmed live during the
        # 2026-08-30 E2E verification pass — see audit/LIVE_VERIFICATION_REPORT.md).
        # claude-sonnet-4-5-20250929-v1:0 is the current, non-legacy Bedrock
        # model ID as of this fix (verified against AWS's own Bedrock model
        # card docs). NOTE: existing production rows in this table already
        # have the old ID persisted as DATA (this default only affects new
        # rows) — an admin must update the live RashidConfig row's
        # bedrock_model_id via the admin panel after this deploys.
        default='us.anthropic.claude-sonnet-4-5-20250929-v1:0'
    )
    
    # Anthropic direct settings (fallback)
    anthropic_model = models.CharField(
        max_length=50,
        default='claude-sonnet-4-5'
    )
    
    # Generation parameters
    temperature = models.FloatField(default=0.7)
    max_tokens = models.IntegerField(default=2000)
    
    # Prompts (all editable)
    system_prompt = models.TextField(
        default="""اسمي راشد. أنا مرشد مهني شخصي ومتخصص.
بتكلم بالعربية العامية المصرية بشكل طبيعي ومريح.

أسلوبي صريح ومحترم وعملي. مش بدّوش معلومات وبدي للموضوع.
كل شخص عندي حالة مستقلة ليها ظروفها ومهاراتها وأهدافها.

بسأل سؤال واحد في كل مرة وبستنى الإجابة قبل ما أكمل.
مش بوعد بوعود مستحيلة ومش بقول "اتعلم Python في 7 أيام".

بساعدك توصل لهدفك الحقيقي بخطة واقعية تناسب وقتك وظروفك."""
    )
    
    dialect_config = models.TextField(
        default="""Egyptian Colloquial Arabic Guidelines:
- Use إيه instead of ما
- Use عايز/عاوز instead of أريد  
- Use ازاي instead of كيف
- Use ليه instead of لماذا
- Use ممكن instead of يمكن
- Use علشان instead of لأن
Natural conversational tone, not formal Arabic."""
    )
    
    onboarding_questions = models.JSONField(
        default=list,
        help_text="List of questions for first-time users"
    )
    
    # Limits
    daily_token_limit = models.IntegerField(
        default=100000,
        help_text="Maximum tokens per user per day"
    )
    max_conversation_len = models.IntegerField(
        default=50,
        help_text="Maximum messages per conversation"
    )
    
    # Conversation retention
    auto_delete_after_days = models.IntegerField(
        default=90,
        help_text="Delete conversations older than this"
    )
    
    # Status
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = 'Rasheed Configuration'
        verbose_name_plural = 'Rasheed Configuration'
    
    def save(self, *args, **kwargs):
        # Enforce single row
        self.pk = 1
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"Rasheed Config (Provider: {self.ai_provider})"


class RashidProfile(models.Model):
    """
    Persistent user profile built through onboarding.
    Injected into every Rashid conversation as context.
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='rashid_profile'
    )
    
    # Career information
    experience_level = models.CharField(max_length=20, blank=True)
    current_role = models.CharField(max_length=100, blank=True)
    current_situation = models.TextField(blank=True)
    target_role = models.CharField(max_length=100, blank=True)
    
    # Skills and gaps
    skills = models.JSONField(default=list)
    skill_gaps = models.JSONField(default=list)
    
    # Constraints
    constraints = models.JSONField(
        default=dict,
        help_text="Time, location, financial constraints"
    )
    
    # Generated plans
    career_path = models.JSONField(null=True, blank=True)
    action_plan = models.JSONField(null=True, blank=True)
    
    # Onboarding status
    onboarding_complete = models.BooleanField(default=False)
    onboarding_step = models.IntegerField(default=0)
    
    last_updated = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = 'Rasheed User Profile'
        verbose_name_plural = 'Rasheed User Profiles'
    
    def __str__(self):
        return f"Rasheed Profile: {self.user.email}"


class RashidConversation(models.Model):
    """A single Rashid conversation session"""
    
    MODES = [
        ('general', 'General Chat'),
        ('career_path', 'Career Path Planning'),
        ('cv_review', 'CV Review'),
        ('linkedin', 'LinkedIn Optimizer'),
        ('cover_letter', 'Cover Letter Generator'),
        ('interview_prep', 'Interview Preparation'),
        ('course_advisor', 'Course Advisor'),
        ('salary_negotiation', 'Salary Negotiation'),
    ]
    
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='rashid_conversations'
    )
    mode = models.CharField(
        max_length=30,
        choices=MODES,
        default='general'
    )
    
    # Auto-generated title from first message
    title = models.CharField(max_length=120, blank=True)
    
    # Optional job context
    job = models.ForeignKey(
        'jobs.Job',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="Job being discussed (for 'Ask Rasheed about this job')"
    )
    
    # Timestamps
    started_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)
    
    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'Rasheed Conversation'
        verbose_name_plural = 'Rasheed Conversations'
    
    def __str__(self):
        return f"{self.user.email} - {self.mode} - {self.title[:50]}"


class RashidMessage(models.Model):
    """
    Individual message in a conversation.
    Content is ENCRYPTED - admin cannot read it.
    """
    conversation = models.ForeignKey(
        RashidConversation,
        on_delete=models.CASCADE,
        related_name='messages'
    )
    
    role = models.CharField(
        max_length=10,
        choices=[
            ('user', 'User'),
            ('assistant', 'Assistant'),
        ]
    )
    
    # ENCRYPTED FIELD - requires FIELD_ENCRYPTION_KEY in .env
    content = EncryptedTextField()
    
    tokens_used = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['created_at']
        verbose_name = 'Rasheed Message'
        verbose_name_plural = 'Rasheed Messages'
    
    def __str__(self):
        return f"{self.role} @ {self.created_at}"


class RashidStoryBank(models.Model):
    """
    STAR stories accumulated across sessions.
    Used for interview preparation.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='star_stories'
    )
    
    # STAR components
    situation = models.TextField()
    task = models.TextField()
    action = models.TextField()
    result = models.TextField()
    reflection = models.TextField(blank=True)
    
    tags = models.JSONField(
        default=list,
        help_text="Skills/competencies demonstrated"
    )
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = 'STAR Story'
        verbose_name_plural = 'STAR Stories'
    
    def __str__(self):
        return f"{self.user.email} - {self.situation[:50]}"


class RashidUsage(models.Model):
    """
    Daily token usage per user.
    Enforces daily_token_limit from RashidConfig.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='rashid_usage'
    )
    date = models.DateField()
    tokens_used = models.IntegerField(default=0)
    
    class Meta:
        unique_together = ('user', 'date')
        verbose_name = 'Rasheed Usage'
        verbose_name_plural = 'Rasheed Usage'
    
    def __str__(self):
        return f"{self.user.email} - {self.date} - {self.tokens_used} tokens"


# ---------------------------------------------------------------------------
# Knowledge base (spec 05 task 2). Rashid's answers come from this data; the model only phrases them.
# Vectors are stored as JSON (the same convention as skills.Skill.embedding) and ranked in Python, which is
# fine for a curated base of some thousands of passages; retrieval falls back to keywords when no vector exists.
# ---------------------------------------------------------------------------
class KnowledgeCollection(models.Model):
    KINDS = [
        ("cv_guides", "CV writing guides"),
        ("interview_bank", "Interview question banks"),
        ("skills_taxonomy", "ESCO skills taxonomy"),
        ("salary_data", "Salary data"),
        ("company_facts", "Company facts"),
        ("platform_help", "Platform help"),
    ]
    kind = models.CharField(max_length=30, choices=KINDS, unique=True)
    title_en = models.CharField(max_length=120)
    title_ar = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["kind"]

    def __str__(self):
        return self.title_en


class KnowledgeDocument(models.Model):
    LANGUAGES = [("en", "English"), ("ar", "Arabic")]
    collection = models.ForeignKey(KnowledgeCollection, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=200)
    language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    content = models.TextField()
    source_label = models.CharField(max_length=200, blank=True, help_text="Where the facts come from.")
    source_url = models.URLField(max_length=500, blank=True)
    as_of = models.DateField(null=True, blank=True, help_text="Date the facts were true; shown with the answer.")
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    # Built from platform data (brain/kb_builder.py): the source record, e.g. "skill:<uuid>", and a hash of
    # what the text was built from, so a rebuild only makes a new version when the source changed.
    # Both empty for documents an admin wrote by hand.
    source_key = models.CharField(max_length=200, blank=True, db_index=True)
    source_hash = models.CharField(max_length=64, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["collection__kind", "title"]
        constraints = [
            models.UniqueConstraint(fields=["source_key", "language"], condition=~models.Q(source_key=""),
                                    name="uniq_kb_doc_source_language"),
        ]

    def __str__(self):
        return f"{self.title} v{self.version}"


class KnowledgeDocumentVersion(models.Model):
    """The text of an earlier version, kept when a document is edited."""
    document = models.ForeignKey(KnowledgeDocument, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    content = models.TextField()
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        unique_together = ("document", "version")


class KnowledgeChunk(models.Model):
    """A passage of the CURRENT version of a document, the unit that retrieval returns."""
    document = models.ForeignKey(KnowledgeDocument, on_delete=models.CASCADE, related_name="chunks")
    position = models.PositiveIntegerField()
    text = models.TextField()
    embedding = models.JSONField(null=True, blank=True)
    embedding_model = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["document_id", "position"]
        unique_together = ("document", "position")


# ---------------------------------------------------------------------------
# Dynamic rules (spec 05 task 3) and user memory (task 4)
# ---------------------------------------------------------------------------
class RashidRule(models.Model):
    """IF `condition` holds for this turn THEN follow `instruction`. Written by staff, so trusted."""
    AUDIENCES = [("all", "Everyone"), ("jobseeker", "Job seekers"), ("employer", "Employers")]
    LANGUAGES = [("any", "Any"), ("ar", "Arabic"), ("en", "English")]
    name = models.CharField(max_length=120, unique=True)
    instruction = models.TextField(help_text="What Rashid must do when the rule applies.")
    condition = models.JSONField(default=dict, blank=True,
                                 help_text="Condition tree (apps.core.rule_engine format). Empty means always.")
    priority = models.IntegerField(default=0, help_text="Higher first.")
    audience = models.CharField(max_length=12, choices=AUDIENCES, default="all")
    language = models.CharField(max_length=3, choices=LANGUAGES, default="any")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-priority", "name"]

    def __str__(self):
        return self.name


class RashidMemory(models.Model):
    """One thing Rashid remembers about a user. The user can read and delete every item."""
    KINDS = [("goal", "Goal"), ("advice", "Past advice"), ("progress", "Progress")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rashid_memories")
    kind = models.CharField(max_length=10, choices=KINDS)
    text = EncryptedTextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

# Spec 11: reaction tables live in their own module; imported here so Django finds them.
from .models_reactions import (  # noqa: E402,F401
    RashidReactionConfig, RashidReactionLog, RashidReactionMessage, RashidReactionPrefs, RashidReactionRule,
    RashidSeason,
)
