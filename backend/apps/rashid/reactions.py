"""Spec 11 (R2, R4, R6, R7, R8): the engine that turns a first-party product event into a Rashid reaction.

`react(user, event, properties)` answers with one small dict for the client, or None. It never raises, so an event
that cannot get a reaction never blocks the request that reported it. Rashid reacts only when every gate is open:

  1. the `rashid_reactions` feature switch is on (it is OFF until an admin turns it on);
  2. the event is in apps/analytics/taxonomy.py and the user granted that event's consent purpose (decision 0010);
  3. the user's own choices allow it: reactions on, not silent, the event's category not muted (R6, R7);
  4. an ACTIVE rule exists for the event, inside its season dates, whose conditions hold and whose talkativeness fits;
  5. the caps hold, counted from RashidReactionLog with one query and edited in the admin (R4, R8): a rule that is in
     its own cooldown steps aside for the next rule; the short gap between appearances (celebrations skip it) and the
     daily cap (nothing skips it) stop every rule: when the top rule is blocked by the gap, a weaker celebration rule
     does not answer either. One event gets at most one reaction.

The text comes from the message library (AR/EN, dialect variants), never from a model (R3). The library text is
plain text: the admin form refuses angle brackets, and the client must still show it as text, never as HTML. The log
row holds the rule, the event name and the message key only: no event properties and no message text. Rows older
than 30 days (or than the longest cooldown) are deleted by `purge_log`, run daily.
"""
from __future__ import annotations

import asyncio
import logging
import zlib
from datetime import timedelta, timezone as dt_timezone
from itertools import islice

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

SWITCH = "rashid_reactions"
LOCK_FEATURE = 2111  # the high half of the advisory-lock key, so it never meets another feature's lock
TALK_RANK = {"silent": 0, "helpful": 1, "chatty": 2}


def has_consent(user, purpose: str) -> bool:
    """The user's latest cookie-consent snapshot grants the purpose. No snapshot means no (same rule as ingestion)."""
    from apps.legal.models import CookieConsent

    latest = CookieConsent.objects.filter(user=user).order_by("-created_at", "-pk").first()
    return bool(latest and (latest.categories or {}).get(purpose) is True)


def _prefs(user):
    from apps.rashid.models import RashidReactionPrefs

    return RashidReactionPrefs.objects.filter(user=user).first() or RashidReactionPrefs(user=user)  # defaults, unsaved


COSMETICS = "rashid_cosmetics"  # the catalogue feature that gates seasonal and cosmetic themes


PLAN_CACHE_SECONDS = 60  # a plan answer is kept this long (the admin switch is never cached)


def _plan_allows(user, key: str) -> bool:
    """The plan and the grants allow the feature. Always True while plan limits are off (`entitlements.mode()` is
    "off"). In "shadow" nothing is refused (the check only counts), in "enforce" a refusal means False. The answer is
    kept for a minute: the check reads the plan and the grants, about 16 queries. Any error means False."""
    from django.core.cache import cache

    from apps.payments import entitlements

    try:
        mode = entitlements.mode()
        if mode == "off":
            return True
        # Only "enforce" is cached. "shadow" must run the check every time, because each check is one counted
        # would-be refusal (a pricing input for the owner) and a cache would count a user once a minute.
        cache_key = f"rashid:plan:{int(user.pk)}:{key}" if mode == "enforce" else None
        if cache_key:
            try:
                known = cache.get(cache_key)
            except Exception:  # a cache outage must not turn every reaction off: fall back to the real check
                known = None
            if known is not None:
                return known
        try:
            entitlements.check_user(user, key)
            allowed = True
        except entitlements.EntitlementDenied:
            allowed = False
        if cache_key:
            try:
                cache.set(cache_key, allowed, PLAN_CACHE_SECONDS)
            except Exception:
                logger.warning("rashid_plan_cache_failed key=%s", key)
        return allowed
    except Exception as exc:
        logger.warning("rashid_plan_check_failed key=%s error=%s", key, type(exc).__name__)  # class only: no flood
        return False


def entitled(user, key: str) -> bool:
    """The catalogue lets this user have the feature: its admin switch is on (a missing row means OFF, in every plan
    mode) and the plan allows it. Anything unclear means no: Rashid shows less, never more."""
    from apps.core.flags import is_enabled

    return bool(is_enabled(key, user=user, default=False)) and _plan_allows(user, key)


def prefs_for(user):
    """The user's saved choices, or the defaults (unsaved) when they never set any."""
    return _prefs(user)


def _season_open(rule, today) -> bool:
    """A season runs on UTC calendar dates, like the daily cap (Cairo is 2 to 3 hours ahead of UTC)."""
    season = rule.season
    return season is None or (season.is_active and season.starts_on <= today <= season.ends_on)


MAX_PROPS, MAX_KEY, MAX_VALUE = 10, 60, 200


def _clean_properties(properties) -> dict:
    """What a rule condition may see: a few short scalar values. The client controls these values, so anything else
    (nested data, long text) is dropped before the rule engine runs. The ingestion taxonomy limits them too."""
    clean = {}
    if not isinstance(properties, dict):
        return clean
    for key, value in islice(properties.items(), 200):  # look at 200 entries at most; keep the first 10 good ones
        if len(clean) >= MAX_PROPS:
            break
        if isinstance(key, str) and len(key) <= MAX_KEY and isinstance(value, (str, int, float, bool)):
            clean[key] = value[:MAX_VALUE] if isinstance(value, str) else value
    return clean


def _conditions_hold(rule, event: str, properties: dict) -> bool:
    from apps.core.rule_engine import ConditionEvaluator

    try:
        # the real event name is last, so a property called "event" can never replace it
        context = {**_clean_properties(properties), "event": event}
        return ConditionEvaluator(context).evaluate(rule.conditions or {})
    except Exception as exc:
        # the rule id and the error class only: an error message could echo a client-supplied value into the logs
        logger.warning("rashid_rule_conditions_failed rule=%s error=%s", rule.pk, type(exc).__name__)
        return False  # a broken rule never fires


class _History:
    """One user's recent reactions, read with ONE query, with the three cap questions answered in Python.

    Times are compared with "greater than": exactly N seconds after the last appearance is allowed again. The day
    is the UTC day (the same day the seasons use)."""

    def __init__(self, user, rules, config, now):
        from apps.rashid.models import RashidReactionLog

        self.now = now
        self.day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        self.gap_start = now - timedelta(seconds=config.min_gap_seconds)
        longest = max([config.min_gap_seconds] + [r.cooldown_seconds for r in rules])
        since = min(self.day_start, now - timedelta(seconds=longest))
        self.rows = list(RashidReactionLog.objects.filter(user=user, created_at__gte=since)
                         .values_list("rule_id", "created_at"))

    def today(self) -> int:
        return sum(1 for _, at in self.rows if at >= self.day_start)

    def in_gap(self) -> bool:
        return any(at > self.gap_start for _, at in self.rows)

    def cooling_down(self, rule) -> bool:
        start = self.now - timedelta(seconds=rule.cooldown_seconds)
        return any(rule_id == rule.pk and at > start for rule_id, at in self.rows)


def _lock(user) -> None:
    """One decision per user at a time, so two fast events cannot both pass the same cap. On PostgreSQL this is a
    transaction-scoped advisory lock (it does not lock the user's row, so login and profile writes are not held up).
    SQLite, used by the unit tests, has no such lock: the race is covered by the lock in production only."""
    from django.db import connection

    if connection.vendor == "postgresql":
        try:
            with transaction.atomic():  # a savepoint: a failed lock statement must not abort the outer transaction
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_lock_key(user)])
        except Exception as exc:
            # No lock only means two simultaneous events could both pass a cap; the reaction itself still works.
            logger.warning("rashid_lock_failed error=%s", type(exc).__name__)


def _lock_key(user) -> int:
    """One bigint lock key per user: a feature id in the high 32 bits, the user's id (low 32 bits) below it. The
    two-argument lock form takes int4 values, which a BigAutoField user id could outgrow."""
    return (LOCK_FEATURE << 32) | (int(user.pk) & 0xFFFFFFFF)


def _use_variant(rule, user) -> bool:
    """A stable A/B split: the same user always lands on the same side of one rule."""
    if not rule.variant_percent or not rule.variant_message_key:
        return False
    return zlib.crc32(f"{rule.pk}:{user.pk}".encode()) % 100 < rule.variant_percent


LOG_DAYS = 30  # the log is a short timeline for the caps, not a history: older rows are deleted


def purge_log(now=None) -> int:
    """Delete log rows older than LOG_DAYS, or older than the longest rule cooldown if that is longer, so a cap
    never loses a row it still needs. Returns the number of rows deleted."""
    from django.db.models import Max

    from apps.rashid.models import RashidReactionLog, RashidReactionRule

    now = now or timezone.now()
    longest = RashidReactionRule.objects.aggregate(m=Max("cooldown_seconds"))["m"] or 0
    keep = max(timedelta(days=LOG_DAYS), timedelta(seconds=longest))
    deleted, _ = RashidReactionLog.objects.filter(created_at__lt=now - keep).delete()
    return deleted


def message_text(key: str, language: str, dialect: str = "") -> str:
    """The library text for a key. Arabic prefers the user's dialect, then the plain Arabic text. Any missing language
    falls back to English, then to an empty string (the client then shows nothing rather than a raw key)."""
    from apps.rashid.models import RashidReactionMessage

    rows = {(m.language, m.dialect): m.text for m in RashidReactionMessage.objects.filter(key=key)}
    language = "ar" if (language or "")[:2] == "ar" else "en"
    order = [("ar", dialect), ("ar", "")] if language == "ar" and dialect else [(language, "")]
    for pick in order + [(language, ""), ("en", "")]:
        if rows.get(pick):
            return rows[pick]
    return ""


DELIVER_TIMEOUT = 0.5  # seconds a socket push may take inside the event request


def group_name(user) -> str:
    """The Channels group of one user's open Rashid sockets (the pk is a number, so the name is always valid)."""
    return f"rashid_reactions_{int(user.pk)}"


def deliver(user, reaction: dict | None) -> bool:
    """Push a reaction to the user's open Rashid sockets. Best effort: a missing layer or Redis outage is logged and
    returns False. The same reaction is also in the HTTP response of the event post, so nothing depends on this."""
    if not reaction:
        return False
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer

        layer = get_channel_layer()
        if layer is None:
            return False

        async def send():
            # A slow Redis must not hold the event request: give up after DELIVER_TIMEOUT seconds.
            await asyncio.wait_for(
                layer.group_send(group_name(user), {"type": "rashid.reaction", "reaction": reaction}),
                DELIVER_TIMEOUT)

        async_to_sync(send)()
        return True
    except Exception:
        logger.warning("rashid_deliver_failed", exc_info=True)
        return False


def _theme(rule, themes_ok: bool) -> str:
    """The seasonal theme of the rule, only when the catalogue feature `rashid_cosmetics` allows this user."""
    return rule.season.theme if themes_ok and rule.season else ""


def react(user, event: str, properties: dict | None = None, *, language: str = "en", channel: str = "poll",
          now=None) -> dict | None:
    """The reaction for this event, or None. On success it also writes one log row (which is what the caps count)."""
    try:
        return _react(user, event, properties or {}, language, channel, now or timezone.now())
    except Exception:
        logger.exception("rashid_react_failed event=%r", event)  # %r: a client string cannot add a log line
        return None


def _react(user, event, properties, language, channel, now):
    from apps.analytics.taxonomy import EVENTS, SERVER_EVENTS
    from apps.core.flags import is_enabled
    from apps.rashid.models import RashidReactionConfig, RashidReactionLog, RashidReactionRule

    now = now.astimezone(dt_timezone.utc)  # the day and the seasons are UTC, whatever zone the caller's clock has
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    if not is_enabled(SWITCH, user=user, default=False):
        return None
    spec = EVENTS.get(event) or SERVER_EVENTS.get(event)
    if spec is None or not has_consent(user, spec.purpose):
        return None
    config = None  # read once, only when this event needs it
    if event == "step_stuck":
        # R5: "longer than the admin time". The seconds are what the browser declares: this stops a stale or odd
        # client (and an admin who just raised the time), not a modified one, which can only affect its own user's
        # bubble and is still bound by the caps, the cooldown and consent.
        try:
            waited = float(properties.get("seconds") if isinstance(properties, dict) else None)
        except (TypeError, ValueError):
            return None
        config = RashidReactionConfig.get()
        if waited < config.struggle_seconds:
            return None
    prefs = _prefs(user)
    if not prefs.enabled or prefs.talkativeness == "silent" or spec.category in (prefs.muted_categories or []):
        return None

    today = now.date()
    candidates = [
        rule for rule in (RashidReactionRule.objects.filter(event=event, is_active=True).select_related("season")
                          .order_by("-priority", "name"))
        if TALK_RANK[prefs.talkativeness] >= TALK_RANK[rule.min_talkativeness]
        and _season_open(rule, today) and _conditions_hold(rule, event, properties)
    ]
    if not candidates:
        return None  # no rule for this event: no lock and no history query
    if not is_enabled("rashid", user=user):
        return None  # Rashid itself is switched off (checked here so the early exits above stay cheap)
    if not _plan_allows(user, SWITCH):  # the switch was read at the top of this function
        return None  # the plan does not include reactions (only once plan limits are enforced)
    # The theme is decided before the lock, so no plan query runs while the lock is held.
    themes_ok = any(r.season and r.season.theme for r in candidates) and entitled(user, COSMETICS)
    config = config or RashidReactionConfig.get()
    with transaction.atomic():
        _lock(user)
        history = _History(user, candidates, config, now)
        for rule in candidates:  # best rule first; one event gets at most one reaction
            if history.cooling_down(rule):
                continue  # this rule's own cooldown: the next rule may still answer the event
            if history.today() >= config.daily_cap:
                return None  # the day is full for everyone, celebrations included
            if not rule.is_celebration and history.in_gap():
                return None  # too soon after the last appearance (celebrations skip this gap)
            variant = _use_variant(rule, user)
            key = rule.variant_message_key if variant else rule.message_key
            text = message_text(key, language, prefs.dialect)
            if not text and variant:  # the variant has no text in the library: use the rule's own message
                variant, key = False, rule.message_key
                text = message_text(key, language, prefs.dialect)
            if not text:
                return None  # nothing to show, so nothing is logged and no cap is used up
            row = RashidReactionLog.objects.create(user=user, rule=rule, event=event, expression=rule.expression,
                                                   message_key=key, variant=variant, channel=channel)
            return {"id": row.pk, "state": rule.body_state, "expression": rule.expression, "message_key": key,
                    "message": text, "params": {}, "ttl": rule.ttl_seconds,
                    "celebration": rule.is_celebration, "theme": _theme(rule, themes_ok)}
    return None
