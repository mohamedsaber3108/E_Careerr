"""Spec 11 task 4: the reaction service. One test per gate, rule kind and cap."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone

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
    FeatureFlag.objects.update_or_create(key=reactions.SWITCH, defaults={"label": "Rashid reactions",
                                                                        "is_enabled": on})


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
    now = timezone.now()
    assert reactions.react(user, "cv_uploaded", now=now)
    assert reactions.react(user, "cv_uploaded", now=now + timedelta(seconds=599)) is None
    assert reactions.react(user, "cv_uploaded", now=now + timedelta(seconds=601))


def test_the_short_gap_blocks_a_second_appearance_but_not_a_celebration(user):
    _rule("Saved a job", cooldown_seconds=1)  # a normal reaction
    _rule("CV uploaded", cooldown_seconds=1)  # a celebration (seeded as one)
    now = timezone.now()
    assert reactions.react(user, "job_saved", now=now)
    assert reactions.react(user, "onboarding_step_completed", now=now) is None  # inactive rule, nothing
    _rule("Onboarding step done", cooldown_seconds=1)
    assert reactions.react(user, "onboarding_step_completed", {"step": "1"},
                           now=now + timedelta(seconds=60)) is None  # a normal reaction inside the 180 s gap
    assert reactions.react(user, "cv_uploaded", now=now + timedelta(seconds=60))  # a celebration skips the gap
    assert reactions.react(user, "onboarding_step_completed", {"step": "1"}, now=now + timedelta(seconds=400))


def test_the_daily_cap_stops_everything_even_celebrations(user):
    _rule(cooldown_seconds=1)
    config = RashidReactionConfig.get()
    config.daily_cap = 2
    config.save()
    now = timezone.now()
    for i in range(2):
        RashidReactionLog.objects.create(user=user, event="job_saved", expression="happy", message_key="job-saved")
    assert reactions.react(user, "cv_uploaded", now=now + timedelta(seconds=10)) is None


def test_the_daily_cap_resets_the_next_day_and_is_per_user(user):
    _rule(cooldown_seconds=1)
    RashidReactionConfig.objects.update(daily_cap=1)
    other = _user("other@example.test")
    _consent(other)
    now = timezone.now()
    assert reactions.react(user, "cv_uploaded", now=now)
    assert reactions.react(user, "cv_uploaded", now=now + timedelta(seconds=5)) is None  # cap reached today
    assert reactions.react(other, "cv_uploaded", now=now)  # another person has their own count
    assert reactions.react(user, "cv_uploaded", now=now + timedelta(days=1, seconds=5))  # a new day


def test_admin_edited_caps_are_used(user):
    _rule("Saved a job", cooldown_seconds=1)
    _rule("Onboarding step done", cooldown_seconds=1)
    RashidReactionConfig.objects.update(min_gap_seconds=5)
    now = timezone.now()
    assert reactions.react(user, "job_saved", now=now)
    assert reactions.react(user, "onboarding_step_completed", {"step": "1"}, now=now + timedelta(seconds=6))


# ── rules: season, conditions, priority, A/B ─────────────────────────────────
def test_a_seasonal_rule_only_fires_inside_its_dates_and_returns_the_theme(user):
    today = timezone.now().date()
    season = RashidSeason.objects.create(key="ramadan-test", name_en="Ramadan", name_ar="رمضان",
                                         starts_on=today - timedelta(days=1), ends_on=today + timedelta(days=1),
                                         theme="ramadan", is_active=True)
    _rule(season=season)
    assert reactions.react(user, "cv_uploaded")["theme"] == "ramadan"
    RashidReactionLog.objects.all().delete()
    season.is_active = False
    season.save()
    assert reactions.react(user, "cv_uploaded") is None  # switched off
    season.is_active = True
    season.starts_on, season.ends_on = today + timedelta(days=5), today + timedelta(days=9)
    season.save()
    assert reactions.react(user, "cv_uploaded") is None  # not yet
    assert reactions.react(user, "cv_uploaded", now=timezone.now() + timedelta(days=6))  # inside the window


def test_conditions_decide_whether_a_rule_matches(user):
    _rule("Applied to a job", conditions={"field": "mode", "operator": "eq", "value": "quick"}, cooldown_seconds=1)
    assert reactions.react(user, "apply_redirected", {"job_id": "7", "mode": "direct"}) is None
    assert reactions.react(user, "apply_redirected", {"job_id": "7", "mode": "quick"})


def test_a_broken_condition_never_fires_and_never_raises(user):
    _rule(conditions={"field": "x", "operator": "no_such_operator", "value": 1})
    assert reactions.react(user, "cv_uploaded") is None


def test_the_higher_priority_rule_wins_and_a_capped_top_rule_shows_nothing(user):
    low = _rule(priority=0, cooldown_seconds=1)
    top = RashidReactionRule.objects.create(name="CV top", event="cv_uploaded", expression="celebrating",
                                            message_key="applied", priority=10, is_active=True,
                                            is_celebration=True, cooldown_seconds=3600)
    now = timezone.now()
    first = reactions.react(user, "cv_uploaded", now=now)
    assert first["message_key"] == "applied"  # the top rule
    again = reactions.react(user, "cv_uploaded", now=now + timedelta(seconds=30))
    assert again is None  # the top rule is on cooldown: no fall-through to the weaker rule
    assert low.pk != top.pk


def test_a_b_variant_is_stable_per_user_and_logged(user):
    RashidReactionMessage.objects.create(key="cv-variant", language="en", dialect="", text="Variant text")
    _rule(variant_message_key="cv-variant", variant_percent=100)
    first = reactions.react(user, "cv_uploaded")
    assert first["message_key"] == "cv-variant" and first["message"] == "Variant text"
    assert RashidReactionLog.objects.get().variant is True
    RashidReactionRule.objects.update(variant_percent=0)
    RashidReactionLog.objects.all().delete()
    assert reactions.react(user, "cv_uploaded")["message_key"] == "cv-uploaded"
    # the split is a pure function of rule and user: two calls agree
    rule = RashidReactionRule.objects.get(name="CV uploaded")
    rule.variant_message_key, rule.variant_percent = "cv-variant", 50
    assert reactions._use_variant(rule, user) == reactions._use_variant(rule, user)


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
