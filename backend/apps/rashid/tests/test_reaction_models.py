"""Spec 11 task 3: reaction tables, seed (rules inactive), validation and admin."""
import datetime

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.analytics.taxonomy import EVENTS, SERVER_EVENTS
from apps.rashid.models import (
    RashidReactionConfig, RashidReactionLog, RashidReactionMessage, RashidReactionPrefs, RashidReactionRule,
    RashidSeason,
)
from apps.rashid.models_reactions import EXPRESSIONS

pytestmark = pytest.mark.django_db
User = get_user_model()
FRONTEND_EXPRESSIONS = ["neutral", "happy", "encouraging", "focused", "curious", "proud", "concerned",
                        "celebrating", "sleepy", "alert", "empathetic", "thinking"]


def test_expressions_match_the_frontend_store():
    assert [k for k, _ in EXPRESSIONS] == FRONTEND_EXPRESSIONS


def test_seed_rules_are_all_inactive_and_use_real_events():
    rules = list(RashidReactionRule.objects.all())
    assert len(rules) >= 8
    assert not any(r.is_active for r in rules)
    for r in rules:
        assert r.event in EVENTS or r.event in SERVER_EVENTS


def test_every_seeded_rule_has_an_english_and_an_arabic_message():
    for r in RashidReactionRule.objects.all():
        assert RashidReactionMessage.objects.filter(key=r.message_key, language="en", dialect="").exists()
        assert RashidReactionMessage.objects.filter(key=r.message_key, language="ar", dialect="").exists()
    assert RashidReactionMessage.objects.filter(key="struggle-offer", language="ar", dialect="egyptian").exists()


def test_caps_row_has_the_spec_defaults():
    cfg = RashidReactionConfig.get()
    assert (cfg.min_gap_seconds, cfg.daily_cap, cfg.struggle_seconds) == (180, 8, 120)
    assert RashidReactionConfig.get().pk == cfg.pk  # one row


def test_rule_refuses_an_unknown_event_and_a_bad_variant():
    r = RashidReactionRule(name="x", event="made_up_event", message_key="k")
    with pytest.raises(ValidationError):
        r.full_clean()
    r = RashidReactionRule(name="y", event="job_saved", message_key="k", variant_percent=30)
    with pytest.raises(ValidationError):
        r.full_clean()
    r.variant_message_key = "k2"
    r.full_clean()
    r.variant_percent = 101
    with pytest.raises(ValidationError):
        r.full_clean()


def test_message_dialect_is_for_arabic_only():
    with pytest.raises(ValidationError):
        RashidReactionMessage(key="k", language="en", dialect="gulf", text="hi").full_clean()
    RashidReactionMessage(key="k", language="ar", dialect="gulf", text="هلا").full_clean()


def test_season_window_must_be_in_order():
    s = RashidSeason(key="ramadan", name_en="Ramadan", name_ar="رمضان", theme="lantern",
                     starts_on=datetime.date(2027, 2, 10), ends_on=datetime.date(2027, 2, 1))
    with pytest.raises(ValidationError):
        s.full_clean()


def test_prefs_defaults_and_log_rows():
    u = User.objects.create_user(email="prefs@example.test", password="x-123456789")
    p = RashidReactionPrefs.objects.create(user=u)
    assert (p.enabled, p.talkativeness, p.dialect, p.voice, p.muted_categories) == (True, "helpful", "msa", False, [])
    rule = RashidReactionRule.objects.first()
    RashidReactionLog.objects.create(user=u, rule=rule, event=rule.event, expression=rule.expression,
                                     message_key=rule.message_key)
    assert RashidReactionLog.objects.filter(user=u).count() == 1
    rule.delete()
    assert RashidReactionLog.objects.get(user=u).rule is None  # the log outlives a deleted rule


def test_rule_talkativeness_ttl_and_season():
    tip = RashidReactionRule.objects.get(name="Search tip (at most daily)")
    assert tip.min_talkativeness == "chatty"
    assert RashidReactionRule.objects.exclude(pk=tip.pk).filter(min_talkativeness="helpful").count() >= 7
    assert all(r.ttl_seconds == 8 and r.season is None for r in RashidReactionRule.objects.all())
    eid = RashidSeason.objects.create(key="eid", name_en="Eid", name_ar="العيد", theme="eid",
                                      starts_on=datetime.date(2027, 3, 20), ends_on=datetime.date(2027, 3, 23))
    tip.season = eid
    tip.save()
    eid.delete()
    tip.refresh_from_db()
    assert tip.season is None  # deleting a season never deletes a rule
    tip.ttl_seconds = 1
    with pytest.raises(ValidationError):
        tip.full_clean()


@pytest.mark.parametrize("field", ["min_gap_seconds", "daily_cap", "struggle_seconds"])
def test_caps_cannot_be_zero(field):
    cfg = RashidReactionConfig.get()
    setattr(cfg, field, 0)
    with pytest.raises(ValidationError):
        cfg.full_clean()


def test_seed_arabic_does_not_address_the_user_in_the_masculine():
    """Product review: the user base includes women, so seed lines avoid masculine-only forms."""
    texts = " ".join(RashidReactionMessage.objects.filter(language="ar").values_list("text", flat=True))
    for word in ("أحسنت", "خذ وقتك", "هل توقفت", "واقف هنا", "قدّمت", "احتجت", "ستجدها", "ستجده", "هتلاقيه", "أهلاً بك"):
        assert word not in texts


def test_config_admin_allows_one_row_and_no_delete(rf):
    req = rf.get("/")
    req.user = User.objects.create_superuser(email="cfg@example.test", password="x-123456789")
    ma = admin.site._registry[RashidReactionConfig]
    RashidReactionConfig.get()
    assert not ma.has_add_permission(req) and not ma.has_delete_permission(req)


def test_admin_registers_every_table_and_keeps_prefs_and_log_read_only(rf):
    for model in (RashidReactionRule, RashidReactionMessage, RashidSeason, RashidReactionConfig,
                  RashidReactionPrefs, RashidReactionLog):
        assert model in admin.site._registry
    req = rf.get("/")
    req.user = User.objects.create_superuser(email="root@example.test", password="x-123456789")
    for model in (RashidReactionPrefs, RashidReactionLog):
        ma = admin.site._registry[model]
        assert not ma.has_add_permission(req) and not ma.has_change_permission(req)
        assert not ma.has_delete_permission(req)
