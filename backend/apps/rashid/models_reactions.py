"""Spec 11 (R2, R4, R7, R8): Rashid's reactions to first-party events.

Tables only (task 3). The engine that reads them comes in task 4. Everything starts OFF: rules are seeded inactive and
nothing reacts until an admin turns a rule on and the `rashid_reactions` feature exists (task 11).

These are separate from `RashidRule`, which is a chat prompt rule, not an event-to-emotion rule.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# Same names as frontend/src/components/rashid/rasheed-state.tsx (RASHEED_EXPRESSIONS).
EXPRESSIONS = [
    ("neutral", "Neutral"), ("happy", "Happy"), ("encouraging", "Encouraging"), ("focused", "Focused"),
    ("curious", "Curious"), ("proud", "Proud"), ("concerned", "Concerned"), ("celebrating", "Celebrating"),
    ("sleepy", "Sleepy"), ("alert", "Alert"), ("empathetic", "Empathetic"), ("thinking", "Thinking"),
]
# One-shot body states (RasheedReactionKind).
BODY_STATES = [("reacting", "Reacting"), ("celebrating", "Celebrating"), ("greeting", "Greeting"),
               ("pointing", "Pointing")]
DIALECTS = [("msa", "Modern Standard Arabic"), ("egyptian", "Egyptian"), ("gulf", "Gulf")]
LANGUAGES = [("ar", "Arabic"), ("en", "English")]


def _known_event(value):
    from apps.analytics.taxonomy import EVENTS, SERVER_EVENTS

    if value not in EVENTS and value not in SERVER_EVENTS:
        raise ValidationError(f"{value} is not an event in apps/analytics/taxonomy.py")


class RashidReactionConfig(models.Model):
    """The caps (R4) and the struggle timer (R5). One row; `get()` creates it with the spec defaults."""

    # 0 is refused: to stop all reactions, turn the `rashid_reactions` feature off instead.
    min_gap_seconds = models.PositiveIntegerField(default=180, validators=[MinValueValidator(1)],
                                                  help_text="At most one appearance in this time.")
    daily_cap = models.PositiveIntegerField(default=8, validators=[MinValueValidator(1)],
                                            help_text="Appearances per user per day.")
    struggle_seconds = models.PositiveIntegerField(
        default=120, validators=[MinValueValidator(10), MaxValueValidator(3600)],
        help_text="Time on one form step before help (10 to 3600).")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Rashid reaction settings"
        verbose_name_plural = "Rashid reaction settings"

    def __str__(self):
        return f"gap {self.min_gap_seconds}s, {self.daily_cap}/day"

    @classmethod
    def get(cls):
        row = cls.objects.order_by("pk").first()
        return row or cls.objects.create()


class RashidReactionMessage(models.Model):
    """The AR/EN message library (R3, R8). Proactive bubbles use only these texts, never model output."""

    key = models.SlugField(max_length=80)
    language = models.CharField(max_length=2, choices=LANGUAGES)
    dialect = models.CharField(max_length=10, choices=DIALECTS, blank=True,
                               help_text="Arabic only. Empty = used for every dialect.")
    text = models.CharField(max_length=280)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key", "language", "dialect"]
        constraints = [models.UniqueConstraint(fields=["key", "language", "dialect"],
                                               name="rashid_reaction_message_unique")]

    def __str__(self):
        return f"{self.key} [{self.language}{'/' + self.dialect if self.dialect else ''}]"

    def clean(self):
        if self.language == "en" and self.dialect:
            raise ValidationError({"dialect": "Dialects are for Arabic messages only."})
        if "<" in (self.text or "") or ">" in (self.text or ""):
            raise ValidationError({"text": "Use plain text: angle brackets are not allowed in a Rashid message."})


class RashidReactionRule(models.Model):
    """WHEN `event` happens (and `conditions` hold) Rashid shows `expression` + `body_state` + a message (R2).

    The event's category and consent purpose come from apps/analytics/taxonomy.py (EventSpec), so they are never
    stored twice: a user's muted categories (R6) and consent (decision 0010) are checked against the taxonomy.
    """

    TALK = [("helpful", "Helpful and chatty users"), ("chatty", "Chatty users only")]

    name = models.CharField(max_length=120, unique=True)
    event = models.CharField(max_length=60, validators=[_known_event])
    conditions = models.JSONField(default=dict, blank=True,
                                  help_text="Condition tree (apps.core.rule_engine format). Empty means always.")
    expression = models.CharField(max_length=20, choices=EXPRESSIONS, default="happy")
    body_state = models.CharField(max_length=20, choices=BODY_STATES, default="reacting")
    message_key = models.SlugField(max_length=80)
    min_talkativeness = models.CharField(max_length=10, choices=TALK, default="helpful",
                                         help_text="Silent users never see a proactive reaction.")
    ttl_seconds = models.PositiveIntegerField(default=8, validators=[MinValueValidator(2)],
                                              help_text="How long the bubble stays on screen.")
    season = models.ForeignKey("RashidSeason", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="rules", help_text="Only inside this season's dates. Empty = all year.")
    priority = models.IntegerField(default=0, help_text="Higher first when two rules match one event.")
    cooldown_seconds = models.PositiveIntegerField(default=3600, help_text="Per user, for this rule.")
    is_celebration = models.BooleanField(default=False, help_text="Skips the short gap cap, never the daily cap.")
    # A/B (R8): this share of users gets the variant message instead.
    variant_message_key = models.SlugField(max_length=80, blank=True)
    variant_percent = models.PositiveSmallIntegerField(default=0, help_text="0 to 100.")
    is_active = models.BooleanField(default=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event", "-priority", "name"]
        indexes = [models.Index(fields=["event", "is_active"])]

    def __str__(self):
        return self.name

    def clean(self):
        if self.variant_percent > 100:
            raise ValidationError({"variant_percent": "Use 0 to 100."})
        if self.variant_percent and not self.variant_message_key:
            raise ValidationError({"variant_message_key": "A variant share needs a variant message."})


class RashidSeason(models.Model):
    """Seasonal themes (Ramadan, Eid, national days) with a date window (R8)."""

    key = models.SlugField(max_length=40, unique=True)
    name_en = models.CharField(max_length=80)
    name_ar = models.CharField(max_length=80)
    starts_on = models.DateField()
    ends_on = models.DateField()
    theme = models.SlugField(max_length=40, help_text="Cosmetic theme the renderer shows in this window.")
    is_active = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_on"]

    def __str__(self):
        return self.name_en

    def clean(self):
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({"ends_on": "The end date is before the start date."})


class RashidReactionPrefs(models.Model):
    """One user's choices (R7). Written by the user (task 7); the admin only reads them."""

    TALK = [("silent", "Silent"), ("helpful", "Helpful"), ("chatty", "Chatty")]
    POSITIONS = [("end", "End side"), ("start", "Start side")]
    SIZES = [("s", "Small"), ("m", "Medium"), ("l", "Large")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="rashid_reaction_prefs")
    enabled = models.BooleanField(default=True)
    talkativeness = models.CharField(max_length=10, choices=TALK, default="helpful")
    position = models.CharField(max_length=5, choices=POSITIONS, default="end")
    size = models.CharField(max_length=1, choices=SIZES, default="m")
    voice = models.BooleanField(default=False)
    dialect = models.CharField(max_length=10, choices=DIALECTS, default="msa")
    cosmetic_theme = models.SlugField(max_length=40, blank=True)
    # event categories from apps/analytics/taxonomy.py the user switched off (R6)
    muted_categories = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Rashid reaction preferences"
        verbose_name_plural = "Rashid reaction preferences"

    def __str__(self):
        return f"prefs {self.user_id}"


class RashidReactionLog(models.Model):
    """One reaction shown to a user. Caps and cooldowns count these rows. No message text, no event payload."""

    CHANNELS = [("socket", "WebSocket"), ("poll", "Polling")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    rule = models.ForeignKey(RashidReactionRule, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    event = models.CharField(max_length=60)
    expression = models.CharField(max_length=20)
    message_key = models.SlugField(max_length=80)
    variant = models.BooleanField(default=False)
    channel = models.CharField(max_length=6, choices=CHANNELS, default="poll")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"]),
                   models.Index(fields=["user", "rule", "-created_at"])]

    def __str__(self):
        return f"{self.user_id} {self.event} -> {self.expression}"
