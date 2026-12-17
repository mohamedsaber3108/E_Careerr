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
def test_both_events_are_in_the_taxonomy_with_the_functional_purpose():
    for name in ("step_stuck", "client_error"):
        spec, props = taxonomy.validate_event(name, {"step": "cv-builder/step-2"})
        assert spec.purpose == FUNCTIONAL and props == {"step": "cv-builder/step-2"}
    assert taxonomy.validate_event("step_stuck", {"step": "s", "seconds": 130})[1]["seconds"] == 130
    assert taxonomy.validate_event("client_error", {"step": "s", "surface": "page"})[1]["surface"] == "page"


def test_the_events_refuse_field_values_missing_steps_and_unknown_keys():
    for name in ("step_stuck", "client_error"):
        with pytest.raises(taxonomy.TaxonomyError):
            taxonomy.validate_event(name, {})  # no step
        with pytest.raises(taxonomy.TaxonomyError):
            taxonomy.validate_event(name, {"step": "s", "field_value": "my phone number"})
        with pytest.raises(taxonomy.TaxonomyError):
            taxonomy.validate_event(name, {"step": "s" * 500})  # too long to be a step key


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


# ── the answer ────────────────────────────────────────────────────────────────
def test_a_stuck_step_gets_the_offer_once_and_not_again_inside_the_cooldown():
    u = _user()
    _switch()
    RashidReactionRule.objects.filter(name="Stuck on a step").update(is_active=True)
    got = reactions.react(u, "step_stuck", {"step": "cv/2", "seconds": 121})
    assert got["expression"] == "concerned" and got["message"] == "Stuck on this step? I can help."
    assert reactions.react(u, "step_stuck", {"step": "cv/2"}) is None  # the rule's own cooldown (and the 3 min gap)
    assert RashidReactionLog.objects.filter(event="step_stuck").count() == 1


def test_the_browser_post_of_a_stuck_step_comes_back_with_the_offer():
    u = _user()
    _switch()
    RashidReactionRule.objects.filter(name="Stuck on a step").update(is_active=True)
    resp = _api(u).post("/api/v1/analytics/events/",
                        {"events": [{"name": "step_stuck", "properties": {"step": "onboarding/skills"}}],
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
