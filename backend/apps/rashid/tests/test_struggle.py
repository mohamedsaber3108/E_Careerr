"""Spec 11 task 6 (R5): the server side of struggle detection: two events, two seed rules, one config route."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analytics import taxonomy
from apps.core.models import FeatureFlag
from apps.legal.consent_purposes import ANALYTICS, FUNCTIONAL
from apps.rashid import reactions
from apps.rashid.models import (
    RashidReactionConfig, RashidReactionLog, RashidReactionMessage, RashidReactionPrefs, RashidReactionRule,
)

pytestmark = pytest.mark.django_db
User = get_user_model()
CONFIG = "/api/v1/rashid/reactions/config/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _user(email="struggle@example.test"):
    from apps.legal.models import CookieConsent

    u = User.objects.create_user(email=email, password=None, role="candidate")
    CookieConsent.objects.create(user=u, action="custom", categories={FUNCTIONAL: True, ANALYTICS: True})
    return u


def _switch(on=True):
    FeatureFlag.objects.update_or_create(key=reactions.SWITCH, defaults={"label": "Rashid reactions", "is_enabled": on})


def _api(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


# ── the events ────────────────────────────────────────────────────────────────
def test_both_events_are_in_the_taxonomy_with_the_analytics_purpose():
    for name in ("step_stuck", "client_error"):
        spec, props = taxonomy.validate_event(name, {"step": "cv-builder/step-2"})
        assert spec.purpose == ANALYTICS and props == {"step": "cv-builder/step-2"}
    assert taxonomy.validate_event("step_stuck", {"step": "s", "seconds": 130})[1]["seconds"] == 130
    assert taxonomy.validate_event("client_error", {"step": "s", "surface": "page"})[1]["surface"] == "page"


def test_the_events_refuse_field_values_missing_steps_and_unknown_keys():
    for name in ("step_stuck", "client_error"):
        with pytest.raises(taxonomy.TaxonomyError):
            taxonomy.validate_event(name, {})  # no step
        with pytest.raises(taxonomy.TaxonomyError):
            taxonomy.validate_event(name, {"step": "s", "field_value": "my phone number"})


def test_a_step_is_a_short_route_like_key_and_nothing_else():
    longest = "/".join(["a" * 32, "b" * 32, "c" * 32])  # 98 characters: inside the 100 the whole taxonomy allows
    ok = ["onboarding/skills", "a", "jobs", "cv_builder/step-2", "a" * 32, "a/b/c", longest, "step-1234"]
    assert len(longest) <= taxonomy.MAX_STR_LEN
    bad = ["", "Onboarding", "my name is Sam", "sam@example.com", "-start", "/jobs", "jobs/üñ", "a" * 33, "شاشة",
           "a\n", "a\r\n", "jobs\n", "a/b/c/d", "a//b", "jane-doe-01234567890", "jobs/12345", "a/", "a" * 101]
    for name in ("step_stuck", "client_error"):
        for step in ok:
            assert taxonomy.validate_event(name, {"step": step})[1]["step"] == step, step
        for step in bad:
            with pytest.raises(taxonomy.TaxonomyError):
                taxonomy.validate_event(name, {"step": step})


def test_the_longest_step_key_the_browser_can_build_is_accepted_by_the_ingest_route():
    """A key over 100 characters would fail the whole batch of events, so the shapes must agree."""
    u = _user("longkey@example.test")
    longest = "/".join(["a" * 32, "b" * 32, "c" * 32])
    resp = _api(u).post("/api/v1/analytics/events/", {"events": [
        {"name": "step_stuck", "properties": {"step": longest, "seconds": 120}},
        {"name": "client_error", "properties": {"step": longest, "surface": "boundary"}}]}, format="json")
    assert resp.status_code == 202 and resp.data["data"]["accepted"] == 2


def test_seconds_and_surface_have_bounds():
    for seconds in (0, 120, 3600, 99.5):
        taxonomy.validate_event("step_stuck", {"step": "s", "seconds": seconds})
    for seconds in (-1, 3601, 10 ** 9, True, "120"):
        with pytest.raises(taxonomy.TaxonomyError):
            taxonomy.validate_event("step_stuck", {"step": "s", "seconds": seconds})
    for surface in ("page", "boundary"):
        taxonomy.validate_event("client_error", {"step": "s", "surface": surface})
    for surface in ("modal", "", "<b>"):
        with pytest.raises(taxonomy.TaxonomyError):
            taxonomy.validate_event("client_error", {"step": "s", "surface": surface})


def test_the_migration_moves_an_old_out_of_range_time_to_the_edge():
    import importlib

    from django.apps import apps as live_apps

    migration = importlib.import_module("apps.rashid.migrations.0011_struggle_seconds_limits")
    cfg = RashidReactionConfig.get()
    for stored, expected in ((1, 10), (9, 10), (10, 10), (120, 120), (3600, 3600), (5000, 3600)):
        RashidReactionConfig.objects.filter(pk=cfg.pk).update(struggle_seconds=stored)
        migration.clamp(live_apps, None)
        assert RashidReactionConfig.objects.get(pk=cfg.pk).struggle_seconds == expected, stored


def test_the_admin_time_has_limits():
    from django.core.exceptions import ValidationError

    cfg = RashidReactionConfig.get()
    for bad in (0, 5, 3601, 10 ** 8):
        cfg.struggle_seconds = bad
        with pytest.raises(ValidationError):
            cfg.full_clean()
    for good in (10, 120, 3600):
        cfg.struggle_seconds = good
        cfg.full_clean()


# ── the seed ──────────────────────────────────────────────────────────────────
def test_two_inactive_seed_rules_and_their_texts_exist_in_both_languages():
    stuck = RashidReactionRule.objects.get(name="Stuck on a step")
    error = RashidReactionRule.objects.get(name="Error on a step")
    assert (stuck.event, stuck.expression, stuck.is_active) == ("step_stuck", "concerned", False)
    assert (error.event, error.expression, error.is_active) == ("client_error", "empathetic", False)
    for key in ("struggle-offer", "error-offer"):
        got = set(RashidReactionMessage.objects.filter(key=key).values_list("language", "dialect"))
        assert {("en", ""), ("ar", ""), ("ar", "egyptian")} <= got, key


# ── the config route ──────────────────────────────────────────────────────────
def test_the_config_needs_a_signed_in_user():
    assert APIClient().get(CONFIG).status_code in (401, 403)


def test_the_config_is_off_by_default_and_on_with_the_switch():
    u = _user()
    data = _api(u).get(CONFIG).data["data"]
    assert data == {"enabled": False, "struggle_seconds": 120}
    _switch()
    assert _api(u).get(CONFIG).data["data"]["enabled"] is True


def test_the_config_follows_the_user_choices_and_the_admin_time():
    u = _user()
    _switch()
    RashidReactionPrefs.objects.create(user=u, talkativeness="silent")
    assert _api(u).get(CONFIG).data["data"]["enabled"] is False
    RashidReactionPrefs.objects.filter(user=u).update(talkativeness="helpful", enabled=False)
    assert _api(u).get(CONFIG).data["data"]["enabled"] is False
    RashidReactionPrefs.objects.filter(user=u).update(enabled=True)
    cfg = RashidReactionConfig.get()
    cfg.struggle_seconds = 45
    cfg.save()
    assert _api(u).get(CONFIG).data["data"] == {"enabled": True, "struggle_seconds": 45}


def test_the_config_is_off_while_rashid_itself_is_switched_off():
    u = _user()
    _switch()
    FeatureFlag.objects.update_or_create(key="rashid", defaults={"label": "Rashid", "is_enabled": False})
    assert _api(u).get(CONFIG).data["data"]["enabled"] is False


def test_the_config_is_off_without_the_analytics_choice_and_when_the_category_is_muted():
    from apps.legal.models import CookieConsent

    u = _user()
    _switch()
    CookieConsent.objects.create(user=u, action="custom", categories={FUNCTIONAL: True, ANALYTICS: False})
    assert _api(u).get(CONFIG).data["data"]["enabled"] is False  # the server would drop the events: no timers
    CookieConsent.objects.create(user=u, action="custom", categories={FUNCTIONAL: True, ANALYTICS: True})
    assert _api(u).get(CONFIG).data["data"]["enabled"] is True
    RashidReactionPrefs.objects.create(user=u, muted_categories=["user"])
    assert _api(u).get(CONFIG).data["data"]["enabled"] is False


# ── the answer ────────────────────────────────────────────────────────────────
def test_the_master_rashid_switch_stops_every_reaction_not_only_the_config():
    u = _user()
    _switch()
    RashidReactionRule.objects.filter(name="CV uploaded").update(is_active=True)
    assert reactions.react(u, "cv_uploaded") is not None
    RashidReactionLog.objects.all().delete()
    FeatureFlag.objects.update_or_create(key="rashid", defaults={"label": "Rashid", "is_enabled": False})
    assert reactions.react(u, "cv_uploaded") is None


def test_a_stuck_step_before_the_admin_time_or_without_seconds_gets_nothing():
    u = _user()
    _switch()
    RashidReactionRule.objects.filter(name="Stuck on a step").update(is_active=True)
    for props in ({"step": "cv/2"}, {"step": "cv/2", "seconds": 5}, {"step": "cv/2", "seconds": 119},
                  {"step": "cv/2", "seconds": "soon"}):
        assert reactions.react(u, "step_stuck", props) is None, props
    assert RashidReactionLog.objects.count() == 0
    assert reactions.react(u, "step_stuck", {"step": "cv/2", "seconds": 120}) is not None  # exactly the time counts
    cfg = RashidReactionConfig.get()
    cfg.struggle_seconds = 300
    cfg.save()
    RashidReactionLog.objects.all().delete()
    assert reactions.react(u, "step_stuck", {"step": "cv/2", "seconds": 130}) is None  # the admin raised the time


def test_a_stuck_step_gets_the_offer_and_the_rule_cooldown_alone_blocks_the_second():
    u = _user()
    _switch()
    RashidReactionConfig.objects.all().update(min_gap_seconds=0)  # so the 3 minute gap cannot be the reason
    RashidReactionRule.objects.filter(name="Stuck on a step").update(is_active=True)
    got = reactions.react(u, "step_stuck", {"step": "cv/2", "seconds": 121})
    assert got["expression"] == "concerned" and got["message"] == "Stuck on this step? I can help."
    assert reactions.react(u, "step_stuck", {"step": "cv/2", "seconds": 121}) is None  # the 600 s cooldown
    assert RashidReactionLog.objects.filter(event="step_stuck").count() == 1


def test_the_browser_post_of_a_stuck_step_comes_back_with_the_offer():
    u = _user()
    _switch()
    RashidReactionRule.objects.filter(name="Stuck on a step").update(is_active=True)
    resp = _api(u).post("/api/v1/analytics/events/",
                        {"events": [{"name": "step_stuck",
                                     "properties": {"step": "onboarding/skills", "seconds": 120}}],
                         "language": "ar"}, format="json")
    got = resp.data["data"]["reaction"]
    assert got["expression"] == "concerned" and got["message"] == "هل أساعدك في هذه الخطوة؟"


def test_a_client_error_gets_the_empathetic_offer():
    u = _user()
    _switch()
    RashidReactionRule.objects.filter(name="Error on a step").update(is_active=True)
    got = reactions.react(u, "client_error", {"step": "cv/2", "surface": "page"})
    assert got["expression"] == "empathetic" and got["message_key"] == "error-offer"
    assert "<" not in got["message"]
