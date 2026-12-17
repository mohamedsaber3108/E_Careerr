"""Spec 11 task 4: the reaction service. One test per gate, rule kind and cap."""
import zlib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

from apps.core.models import FeatureFlag
from apps.legal.consent_purposes import ANALYTICS, FUNCTIONAL
from apps.rashid import reactions
from apps.rashid.models import (
    RashidReactionConfig, RashidReactionLog, RashidReactionMessage, RashidReactionPrefs, RashidReactionRule,
    RashidSeason,
)

pytestmark = pytest.mark.django_db
User = get_user_model()


def _user(email="react@example.test"):
    return User.objects.create_user(email=email, password=None, role="candidate")


def _consent(user, **categories):
    from apps.legal.models import CookieConsent

    granted = {FUNCTIONAL: True, ANALYTICS: True, **categories}
    CookieConsent.objects.create(user=user, action="custom", categories=granted)


def _switch(on=True):
    FeatureFlag.objects.update_or_create(
        key=reactions.SWITCH, defaults={"label": "Rashid reactions", "is_enabled": on})


def _cosmetics(on=True):
    FeatureFlag.objects.update_or_create(
        key=reactions.COSMETICS, defaults={"label": "Rashid themes", "is_enabled": on})


def _rule(name="CV uploaded", **changes):
    """The seeded rule, activated (seed rules start inactive)."""
    RashidReactionRule.objects.filter(name=name).update(is_active=True, **changes)
    return RashidReactionRule.objects.get(name=name)


@pytest.fixture
def user():
    u = _user()
    _consent(u)
    _switch()
    return u


NOON = datetime(2026, 6, 15, 12, 0, tzinfo=dt_timezone.utc)  # mid-day: a test never crosses midnight UTC


@contextmanager
def clock(when):
    """Freeze the clock. Log rows take their created_at from the same clock, so the caps see consistent times."""
    with mock.patch("django.utils.timezone.now", return_value=when):
        yield


# ── the gates ─────────────────────────────────────────────────────────────────
def test_nothing_reacts_until_the_switch_is_on(user):
    _rule()
    _switch(on=False)
    assert reactions.react(user, "cv_uploaded") is None
    FeatureFlag.objects.filter(key=reactions.SWITCH).delete()  # no row at all is also OFF
    assert reactions.react(user, "cv_uploaded") is None
    assert RashidReactionLog.objects.count() == 0


def test_a_seeded_rule_is_inactive_so_nothing_happens(user):
    assert reactions.react(user, "cv_uploaded") is None


def test_anonymous_visitors_and_unknown_events_get_nothing(user):
    _rule()
    assert reactions.react(AnonymousUser(), "cv_uploaded") is None
    assert reactions.react(None, "cv_uploaded") is None
    assert reactions.react(user, "not_an_event") is None


def test_no_consent_means_no_reaction_and_each_purpose_is_checked_alone():
    u = _user("consent@example.test")
    _switch()
    _rule()
    assert reactions.react(u, "cv_uploaded") is None  # no snapshot at all
    _consent(u, **{FUNCTIONAL: False})
    assert reactions.react(u, "cv_uploaded") is None  # the functional purpose is refused
    _rule("Saved a job")
    assert reactions.react(u, "job_saved")  # job_saved needs analytics, which this user granted


def test_the_latest_consent_snapshot_wins(user):
    _rule()
    from apps.legal.models import CookieConsent

    CookieConsent.objects.create(user=user, action="reject_non_essential", categories={FUNCTIONAL: False})
    assert reactions.react(user, "cv_uploaded") is None


def test_a_matching_rule_returns_state_expression_message_and_ttl_and_writes_one_log(user):
    _rule()
    got = reactions.react(user, "cv_uploaded", {"file_type": "pdf"}, language="en", channel="socket")
    assert got["state"] == "celebrating" and got["expression"] == "proud" and got["ttl"] == 8
    assert got["message_key"] == "cv-uploaded" and got["message"].startswith("Your CV is in")
    assert got["celebration"] is True and got["params"] == {}
    (log,) = RashidReactionLog.objects.all()
    assert (log.user_id, log.event, log.expression, log.message_key, log.channel) == (
        user.pk, "cv_uploaded", "proud", "cv-uploaded", "socket")
    assert not hasattr(log, "properties") and "pdf" not in f"{log.event}{log.message_key}"  # no payload stored


# ── the user's own choices ────────────────────────────────────────────────────
@pytest.mark.parametrize("choices", [{"enabled": False}, {"talkativeness": "silent"}, {"muted_categories": ["user"]}])
def test_user_choices_stop_a_reaction(user, choices):
    _rule()
    RashidReactionPrefs.objects.create(user=user, **choices)
    assert reactions.react(user, "cv_uploaded") is None


def test_muting_one_category_leaves_the_others(user):
    _rule()
    _rule("Saved a job")
    RashidReactionPrefs.objects.create(user=user, muted_categories=["job"])
    assert reactions.react(user, "job_saved") is None
    assert reactions.react(user, "cv_uploaded")


def test_a_chatty_only_rule_needs_a_chatty_user(user):
    _rule(min_talkativeness="chatty")
    prefs = RashidReactionPrefs.objects.create(user=user, talkativeness="helpful")
    assert reactions.react(user, "cv_uploaded") is None
    prefs.talkativeness = "chatty"
    prefs.save()
    assert reactions.react(user, "cv_uploaded")


# ── caps ──────────────────────────────────────────────────────────────────────
def test_a_rule_cooldown_blocks_a_repeat_until_it_ends(user):
    _rule(cooldown_seconds=600)
    with clock(NOON):
        assert reactions.react(user, "cv_uploaded")
    with clock(NOON + timedelta(seconds=599)):
        assert reactions.react(user, "cv_uploaded") is None  # one second short of the cooldown
    with clock(NOON + timedelta(seconds=600)):
        assert reactions.react(user, "cv_uploaded")  # the boundary second is allowed


def test_the_short_gap_blocks_a_second_appearance_but_not_a_celebration(user):
    _rule("Saved a job", cooldown_seconds=1)  # a normal reaction
    _rule("Onboarding step done", cooldown_seconds=1)  # a normal reaction
    _rule("CV uploaded", cooldown_seconds=1)  # a celebration (seeded as one)
    with clock(NOON):
        assert reactions.react(user, "job_saved")
    with clock(NOON + timedelta(seconds=179)):
        assert reactions.react(user, "onboarding_step_completed", {"step": "1"}) is None  # inside the 180 s gap
    with clock(NOON + timedelta(seconds=60)):
        assert reactions.react(user, "cv_uploaded")  # a celebration skips the gap
    with clock(NOON + timedelta(seconds=60 + 180)):
        assert reactions.react(user, "onboarding_step_completed", {"step": "1"})  # 180 s after the last one


def test_the_daily_cap_stops_everything_even_celebrations(user):
    _rule(cooldown_seconds=1)
    RashidReactionConfig.objects.update(daily_cap=2)
    with clock(NOON):
        for _ in range(2):
            RashidReactionLog.objects.create(user=user, event="job_saved", expression="happy", message_key="job-saved")
    with clock(NOON + timedelta(seconds=10)):
        assert reactions.react(user, "cv_uploaded") is None  # a celebration, but the day is full


def test_the_daily_cap_resets_the_next_day_and_is_per_user(user):
    _rule(cooldown_seconds=1)
    RashidReactionConfig.objects.update(daily_cap=1)
    other = _user("other@example.test")
    _consent(other)
    with clock(NOON):
        assert reactions.react(user, "cv_uploaded")
        assert reactions.react(other, "cv_uploaded")  # another person has their own count
    with clock(NOON + timedelta(seconds=5)):
        assert reactions.react(user, "cv_uploaded") is None  # cap reached today
    with clock(NOON + timedelta(days=1, seconds=5)):
        assert reactions.react(user, "cv_uploaded")  # a new UTC day


def test_the_day_is_the_utc_day(user):
    _rule(cooldown_seconds=1)
    RashidReactionConfig.objects.update(daily_cap=1)
    late = datetime(2026, 6, 15, 23, 59, 30, tzinfo=dt_timezone.utc)
    with clock(late):
        assert reactions.react(user, "cv_uploaded")
    with clock(late + timedelta(seconds=40)):  # 00:00:10 the next UTC day
        assert reactions.react(user, "cv_uploaded")


def test_admin_edited_caps_are_used(user):
    _rule("Saved a job", cooldown_seconds=1)
    _rule("Onboarding step done", cooldown_seconds=1)
    RashidReactionConfig.objects.update(min_gap_seconds=5)
    with clock(NOON):
        assert reactions.react(user, "job_saved")
    with clock(NOON + timedelta(seconds=4)):
        assert reactions.react(user, "onboarding_step_completed", {"step": "1"}) is None
    with clock(NOON + timedelta(seconds=6)):
        assert reactions.react(user, "onboarding_step_completed", {"step": "1"})


# ── rules: season, conditions, priority, A/B ─────────────────────────────────
def test_a_seasonal_rule_only_fires_inside_its_dates_and_returns_the_theme(user):
    today = NOON.date()
    season = RashidSeason.objects.create(key="ramadan-test", name_en="Ramadan", name_ar="رمضان",
                                         starts_on=today - timedelta(days=1), ends_on=today + timedelta(days=1),
                                         theme="ramadan", is_active=True)
    _rule(season=season, cooldown_seconds=1)
    RashidReactionConfig.objects.update(daily_cap=50)
    with clock(NOON):
        got = reactions.react(user, "cv_uploaded")
        assert got and got["theme"] == ""  # `rashid_cosmetics` is seeded OFF: the season is there, the theme is not
    _cosmetics()
    with clock(NOON + timedelta(minutes=1)):
        assert reactions.react(user, "cv_uploaded")["theme"] == "ramadan"
    season.is_active = False
    season.save()
    with clock(NOON + timedelta(minutes=10)):
        assert reactions.react(user, "cv_uploaded") is None  # switched off
    season.is_active = True
    season.starts_on, season.ends_on = today + timedelta(days=5), today + timedelta(days=9)
    season.save()
    with clock(NOON + timedelta(minutes=20)):
        assert reactions.react(user, "cv_uploaded") is None  # not yet
    with clock(NOON + timedelta(days=5)):
        assert reactions.react(user, "cv_uploaded")["theme"] == "ramadan"  # first day of the window
    with clock(NOON + timedelta(days=9, minutes=5)):
        assert reactions.react(user, "cv_uploaded")  # last day
    with clock(NOON + timedelta(days=10)):
        assert reactions.react(user, "cv_uploaded") is None  # one day after


def test_conditions_decide_whether_a_rule_matches(user):
    _rule("Applied to a job", conditions={"field": "mode", "operator": "eq", "value": "quick"}, cooldown_seconds=1)
    assert reactions.react(user, "apply_redirected", {"job_id": "7", "mode": "direct"}) is None
    assert reactions.react(user, "apply_redirected", {"job_id": "7", "mode": "quick"})


def test_a_property_named_event_cannot_replace_the_real_event(user):
    _rule(conditions={"field": "event", "operator": "eq", "value": "cv_uploaded"})
    assert reactions.react(user, "cv_uploaded", {"event": "something_else"})


def test_condition_input_is_a_few_short_scalar_values():
    clean = reactions._clean_properties({"mode": "x" * 500, "nested": {"a": 1}, "items": [1], "n": 3, "ok": True,
                                         "k" * 61: "long key", 5: "int key"})
    assert clean == {"mode": "x" * 200, "n": 3, "ok": True}
    assert reactions._clean_properties(None) == {} and reactions._clean_properties("text") == {}
    many = reactions._clean_properties({f"k{i}": i for i in range(30)})
    assert len(many) == 10
    # leading junk does not push good values out of the first ten
    junk_first = {**{f"n{i}": {"nested": i} for i in range(15)}, "mode": "quick"}
    assert reactions._clean_properties(junk_first) == {"mode": "quick"}


def test_a_failing_condition_logs_the_rule_and_error_class_not_the_value(user):
    rule = _rule(conditions={"field": "mode", "operator": "gt", "value": 5})
    secret = "client-supplied-value-123"
    with mock.patch.object(reactions, "logger") as log:
        assert reactions.react(user, "cv_uploaded", {"mode": secret}) is None
    (call,) = log.warning.call_args_list
    text = " ".join(str(part) for part in call.args) + str(call.kwargs)
    assert rule.pk in call.args and "TypeError" in call.args  # the rule id and the error class
    assert secret not in text and not call.kwargs.get("exc_info")  # no value, no traceback


def test_a_broken_condition_never_fires_and_never_raises(user):
    _rule(conditions={"field": "x", "operator": "no_such_operator", "value": 1})
    assert reactions.react(user, "cv_uploaded") is None


def _two_rules():
    low = _rule(priority=0, cooldown_seconds=1)  # the seeded "CV uploaded" rule: a celebration
    top = RashidReactionRule.objects.create(name="CV top", event="cv_uploaded", expression="celebrating",
                                            message_key="applied", priority=10, is_active=True,
                                            is_celebration=True, cooldown_seconds=3600)
    return low, top


def test_the_higher_priority_rule_wins(user):
    low, top = _two_rules()
    with clock(NOON):
        first = reactions.react(user, "cv_uploaded")
    assert first["message_key"] == "applied"  # the top rule, not the seeded one
    log = RashidReactionLog.objects.get()
    assert log.rule_id == top.pk  # exactly one reaction for one event


def test_a_rule_in_its_own_cooldown_steps_aside_for_the_next_rule(user):
    low, top = _two_rules()
    with clock(NOON):
        reactions.react(user, "cv_uploaded")
    with clock(NOON + timedelta(seconds=30)):
        again = reactions.react(user, "cv_uploaded")
    assert again["message_key"] == "cv-uploaded"  # the top rule is cooling down for an hour: the weaker one answers
    assert list(RashidReactionLog.objects.order_by("pk").values_list("rule_id", flat=True)) == [top.pk, low.pk]


def test_the_gap_and_the_daily_cap_stop_every_rule_not_only_the_top_one(user):
    low, top = _two_rules()
    low.is_celebration = False
    low.save()
    top.is_celebration = False
    top.save()
    RashidReactionConfig.objects.update(min_gap_seconds=180)
    with clock(NOON):
        assert reactions.react(user, "cv_uploaded")["message_key"] == "applied"
    with clock(NOON + timedelta(seconds=30)):
        assert reactions.react(user, "cv_uploaded") is None  # inside the gap: no rule may answer


def test_a_b_variant_is_stable_per_user_and_logged(user):
    RashidReactionMessage.objects.create(key="cv-variant", language="en", dialect="", text="Variant text")
    _rule(variant_message_key="cv-variant", variant_percent=100)
    first = reactions.react(user, "cv_uploaded")
    assert first["message_key"] == "cv-variant" and first["message"] == "Variant text"
    assert RashidReactionLog.objects.get().variant is True
    RashidReactionRule.objects.update(variant_percent=0)
    RashidReactionLog.objects.all().delete()
    assert reactions.react(user, "cv_uploaded")["message_key"] == "cv-uploaded"


def test_the_variant_split_boundary_and_share():
    """crc32("rule:user") % 100 is the user's bucket; a user is in the variant when bucket < percent."""
    rule = SimpleNamespace(pk=1, variant_message_key="v", variant_percent=0)
    person = SimpleNamespace(pk=7)
    bucket = zlib.crc32(b"1:7") % 100
    rule.variant_percent = bucket
    assert reactions._use_variant(rule, person) is False  # the boundary: equal is not inside
    rule.variant_percent = bucket + 1
    assert reactions._use_variant(rule, person) is True
    rule.variant_percent = 0
    assert reactions._use_variant(rule, person) is False
    rule.variant_percent, rule.variant_message_key = 100, ""
    assert reactions._use_variant(rule, person) is False  # no variant text, no variant
    rule.variant_message_key = "v"
    rule.variant_percent = 30
    share = sum(reactions._use_variant(rule, SimpleNamespace(pk=n)) for n in range(2000)) / 2000
    assert 0.25 < share < 0.35  # about 30 percent of people


def test_a_variant_without_library_text_falls_back_to_the_rules_own_message(user):
    _rule(variant_message_key="no-such-text", variant_percent=100)
    got = reactions.react(user, "cv_uploaded")
    assert got["message_key"] == "cv-uploaded" and RashidReactionLog.objects.get().variant is False


def test_nothing_is_logged_when_there_is_no_text_to_show(user):
    _rule()
    RashidReactionMessage.objects.filter(key="cv-uploaded").delete()
    assert reactions.react(user, "cv_uploaded") is None
    assert RashidReactionLog.objects.count() == 0  # no cap or cooldown is used up for a reaction nobody saw


def test_a_real_request_user_wrapper_works(user):
    """request.user is a lazy object: the lock query and the log row must accept it."""
    from django.utils.functional import SimpleLazyObject

    _rule()
    got = reactions.react(SimpleLazyObject(lambda: user), "cv_uploaded")
    assert got and RashidReactionLog.objects.get().user_id == user.pk


def test_the_daily_cap_stops_a_weaker_rule_even_when_the_top_rule_is_cooling_down(user):
    low, top = _two_rules()
    RashidReactionConfig.objects.update(daily_cap=1)
    with clock(NOON):
        assert reactions.react(user, "cv_uploaded")["message_key"] == "applied"  # the top rule uses the only slot
    with clock(NOON + timedelta(seconds=30)):
        assert reactions.react(user, "cv_uploaded") is None  # the top rule cools down, the weaker rule is capped too
    assert RashidReactionLog.objects.count() == 1


# ── the PostgreSQL lock (its SQL is checked here; the race itself only in production) ──
def test_the_lock_key_fits_one_bigint_for_any_user_id():
    small, huge = SimpleNamespace(pk=7), SimpleNamespace(pk=2 ** 40 + 5)  # above the int4 limit
    for person in (small, huge):
        key = reactions._lock_key(person)
        assert 0 <= key < 2 ** 63  # a valid PostgreSQL bigint
        assert key >> 32 == reactions.LOCK_FEATURE
    assert reactions._lock_key(small) == (reactions.LOCK_FEATURE << 32) | 7
    assert reactions._lock_key(small) != reactions._lock_key(SimpleNamespace(pk=8))


def test_on_postgresql_the_user_is_locked_with_a_transaction_advisory_lock(user):
    from django.db import connection

    cursor = mock.MagicMock()
    cursor_context = mock.MagicMock()
    cursor_context.__enter__.return_value = cursor
    with mock.patch.object(connection, "vendor", "postgresql"), \
            mock.patch.object(connection, "cursor", return_value=cursor_context):
        reactions._lock(user)
    # the savepoint statements go through the same cursor: the lock call must be one of them, with one bigint
    cursor.execute.assert_any_call("SELECT pg_advisory_xact_lock(%s)", [reactions._lock_key(user)])
    lock_calls = [c for c in cursor.execute.call_args_list if "pg_advisory_xact_lock" in str(c)]
    assert len(lock_calls) == 1


def test_a_failing_lock_statement_does_not_stop_the_reaction(user):
    from django.db import connection

    _rule()
    # Pretend to be PostgreSQL on the real SQLite connection: SQLite has no pg_advisory_xact_lock, so the statement
    # fails for real, inside its own savepoint, and the reaction must carry on.
    with mock.patch.object(connection, "vendor", "postgresql"):
        assert reactions.react(user, "cv_uploaded")
    assert RashidReactionLog.objects.count() == 1


def test_on_other_databases_the_lock_does_nothing(user):
    from django.db import connection

    with mock.patch.object(connection, "cursor") as cursor:
        reactions._lock(user)  # the test database is SQLite
    cursor.assert_not_called()


# ── cost ──────────────────────────────────────────────────────────────────────
def test_the_switch_off_exit_costs_almost_no_queries(user, django_assert_max_num_queries):
    from django.core.cache import cache

    _rule()
    _switch(on=False)
    cache.clear()
    with django_assert_max_num_queries(3):
        assert reactions.react(user, "cv_uploaded") is None


def test_no_consent_and_no_rule_exits_are_cheap(django_assert_max_num_queries):
    u = _user("cheap@example.test")
    _switch()
    _rule()
    with django_assert_max_num_queries(6):
        assert reactions.react(u, "cv_uploaded") is None  # no consent snapshot
    _consent(u)
    with django_assert_max_num_queries(8):
        assert reactions.react(u, "job_saved") is None  # consent is fine, but the rule for this event is inactive


def test_a_reaction_uses_one_history_query_and_a_bounded_total(user, django_assert_max_num_queries):
    _rule()
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as queries:
        assert reactions.react(user, "cv_uploaded")
    log_reads = [q["sql"] for q in queries.captured_queries if "rashid_rashidreactionlog" in q["sql"].lower()
                 and q["sql"].lstrip().upper().startswith("SELECT")]
    assert len(log_reads) == 1  # the three caps are answered from one read
    # Counts the savepoint statements too. It was 13 when written. Two more flag reads came with spec 11 tasks 6 and
    # 11: the master Rashid switch, and the plan-enforcement mode (a flag read costs two queries each). With plan
    # limits ON the check reads the plan and the grants as well; that path has its own test below.
    assert len(queries) <= 20


# ── retention ─────────────────────────────────────────────────────────────────
def _old_log(user, days_old, event="job_saved"):
    row = RashidReactionLog.objects.create(user=user, event=event, expression="happy", message_key="job-saved")
    RashidReactionLog.objects.filter(pk=row.pk).update(created_at=NOON - timedelta(days=days_old))
    return row.pk


def test_the_log_keeps_30_days_and_deletes_older_rows(user):
    old, recent = _old_log(user, 31), _old_log(user, 29)
    assert reactions.purge_log(now=NOON) == 1
    assert list(RashidReactionLog.objects.values_list("pk", flat=True)) == [recent] and old != recent


def test_the_log_keeps_rows_a_long_cooldown_still_needs(user):
    _rule(cooldown_seconds=40 * 86400)  # the longest cooldown is 40 days: a 35-day-old row still counts
    kept, gone = _old_log(user, 35), _old_log(user, 41)
    assert reactions.purge_log(now=NOON) == 1
    assert RashidReactionLog.objects.filter(pk=kept).exists() and not RashidReactionLog.objects.filter(pk=gone).exists()


def test_the_daily_task_runs_the_purge(user):
    from apps.rashid.tasks import purge_reaction_log

    _old_log(user, 400)
    assert purge_reaction_log() == 1


def test_a_message_with_angle_brackets_is_refused_by_the_admin_form():
    from django.core.exceptions import ValidationError

    bad = RashidReactionMessage(key="bad-html", language="en", text="Hi <script>alert(1)</script>")
    with pytest.raises(ValidationError):
        bad.full_clean()
    with pytest.raises(ValidationError):
        RashidReactionMessage(key="gt", language="en", text="5 > 3").full_clean()
    RashidReactionMessage(key="plain", language="en", text="Nice work!").full_clean()


# ── message library ───────────────────────────────────────────────────────────
def test_message_text_prefers_the_dialect_then_arabic_then_english():
    assert reactions.message_text("struggle-offer", "ar", "egyptian") == "عايزني أساعدك في الخطوة دي؟"
    assert reactions.message_text("struggle-offer", "ar", "gulf") == "هل أساعدك في هذه الخطوة؟"
    assert reactions.message_text("struggle-offer", "ar") == "هل أساعدك في هذه الخطوة؟"
    assert reactions.message_text("struggle-offer", "en") == "Stuck on this step? I can help."
    RashidReactionMessage.objects.create(key="english-only", language="en", dialect="", text="Only English")
    assert reactions.message_text("english-only", "ar", "egyptian") == "Only English"
    assert reactions.message_text("no-such-key", "ar") == ""


def test_the_arabic_text_uses_the_users_dialect(user):
    _rule()
    RashidReactionPrefs.objects.create(user=user, dialect="egyptian")
    assert reactions.react(user, "cv_uploaded", language="ar")["message"] == "السي في وصلت! هدوّر على شغل مناسب."


# ── safety ────────────────────────────────────────────────────────────────────
def test_react_never_raises(user, monkeypatch):
    monkeypatch.setattr(reactions, "_react", lambda *a, **k: 1 / 0)
    assert reactions.react(user, "cv_uploaded") is None


def test_a_rule_cannot_be_saved_for_an_unknown_event():
    from django.core.exceptions import ValidationError

    rule = RashidReactionRule(name="bad", event="made_up_event", message_key="x")
    with pytest.raises(ValidationError):
        rule.full_clean()


def test_the_library_covers_every_seeded_rule_in_both_languages(user):
    for rule in RashidReactionRule.objects.all():
        assert reactions.message_text(rule.message_key, "en") and reactions.message_text(rule.message_key, "ar")


def test_the_module_stores_no_event_properties():
    """Privacy (decision 0010): the log model has no property column, and the service never writes one."""
    names = {f.name for f in RashidReactionLog._meta.get_fields()}
    assert not names & {"properties", "payload", "text", "message", "data"}
