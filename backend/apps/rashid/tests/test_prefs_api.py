"""Spec 11 task 7 (R6, R7): the user's own Rashid choices and the "what Rashid knows" list."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.legal.consent_purposes import ANALYTICS, FUNCTIONAL
from apps.rashid import reactions
from apps.rashid.models import RashidReactionPrefs, RashidReactionRule, RashidSeason

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/rashid/reactions/prefs/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _user(email="prefs@example.test", consent=None):
    from apps.legal.models import CookieConsent

    u = User.objects.create_user(email=email, password=None, role="candidate")
    if consent is not None:
        CookieConsent.objects.create(user=u, action="custom", categories=consent)
    return u


def _api(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _flag(key, on=True):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on})
    cache.clear()


def _body(r):
    j = r.json()
    return j.get("data", j)


def test_anonymous_gets_401():
    assert APIClient().get(URL).status_code == 401
    assert APIClient().patch(URL, {"enabled": False}, format="json").status_code == 401


def test_get_returns_the_defaults_without_saving_anything():
    u = _user()
    r = _api(u).get(URL)
    assert r.status_code == 200
    body = _body(r)
    assert body["prefs"] == {
        "enabled": True, "talkativeness": "helpful", "position": "end", "size": "m", "voice": False,
        "dialect": "msa", "cosmetic_theme": "", "muted_categories": [],
    }
    assert body["options"]["talkativeness"] == ["silent", "helpful", "chatty"]
    assert body["voice_available"] is False
    assert not RashidReactionPrefs.objects.filter(user=u).exists()


def test_patch_saves_the_choices_and_get_returns_them():
    u = _user("save@example.test")
    c = _api(u)
    r = c.patch(URL, {"talkativeness": "chatty", "position": "start", "size": "l", "dialect": "egyptian",
                      "enabled": False}, format="json")
    assert r.status_code == 200, r.content
    saved = RashidReactionPrefs.objects.get(user=u)
    assert (saved.talkativeness, saved.position, saved.size, saved.dialect, saved.enabled) == (
        "chatty", "start", "l", "egyptian", False)
    assert _body(c.get(URL))["prefs"]["talkativeness"] == "chatty"


@pytest.mark.parametrize("payload,field", [
    ({"talkativeness": "screaming"}, "talkativeness"),
    ({"position": "middle"}, "position"),
    ({"size": "xxl"}, "size"),
    ({"dialect": "klingon"}, "dialect"),
    ({"enabled": "yes"}, "enabled"),
    ({"voice": 1}, "voice"),
    ({"muted_categories": "user"}, "muted_categories"),
    ({"muted_categories": ["nonsense"]}, "muted_categories"),
    ({"muted_categories": [3]}, "muted_categories"),
    ({"cosmetic_theme": 5}, "cosmetic_theme"),
    ({"user": 1}, "user"),
    ({"id": 1}, "id"),
])
def test_bad_values_are_refused_with_the_field_name_and_nothing_is_saved(payload, field):
    u = _user("bad@example.test")
    r = _api(u).patch(URL, payload, format="json")
    assert r.status_code == 400
    assert r.json()["errors"]["field"] == field
    assert not RashidReactionPrefs.objects.filter(user=u).exists()


def test_a_person_changes_only_their_own_row():
    a, b = _user("a@example.test"), _user("b@example.test")
    _api(a).patch(URL, {"talkativeness": "silent"}, format="json")
    assert RashidReactionPrefs.objects.filter(user=a).count() == 1
    assert not RashidReactionPrefs.objects.filter(user=b).exists()
    assert _body(_api(b).get(URL))["prefs"]["talkativeness"] == "helpful"


def test_muting_a_category_is_saved_sorted_and_without_duplicates():
    u = _user("mute@example.test")
    r = _api(u).patch(URL, {"muted_categories": ["search", "user", "search"]}, format="json")
    assert r.status_code == 200
    assert RashidReactionPrefs.objects.get(user=u).muted_categories == ["search", "user"]


def test_a_muted_category_stops_the_reaction_engine():
    """The saved choice is the one the engine reads: a muted category means no reaction for its events."""
    from apps.analytics.taxonomy import EVENTS

    u = _user("engine@example.test", consent={FUNCTIONAL: True, ANALYTICS: True})
    _api(u).patch(URL, {"muted_categories": [EVENTS["step_stuck"].category]}, format="json")
    prefs = reactions.prefs_for(u)
    assert EVENTS["step_stuck"].category in prefs.muted_categories


def test_voice_cannot_be_switched_on_while_the_voice_feature_is_off():
    u = _user("voice@example.test")
    r = _api(u).patch(URL, {"voice": True}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["field"] == "voice"
    assert _api(u).patch(URL, {"voice": False}, format="json").status_code == 200
    _flag("voice_interviews", True)
    assert _body(_api(u).get(URL))["voice_available"] is True
    assert _api(u).patch(URL, {"voice": True}, format="json").status_code == 200


def _season(theme="ramadan", active=True):
    today = datetime.date.today()
    return RashidSeason.objects.create(
        key=theme, name_en=theme, name_ar=theme, starts_on=today - datetime.timedelta(days=1),
        ends_on=today + datetime.timedelta(days=5), theme=theme, is_active=active)


def test_a_theme_needs_the_cosmetics_feature_and_an_active_season():
    u = _user("theme@example.test")
    _season()
    c = _api(u)
    assert c.patch(URL, {"cosmetic_theme": "ramadan"}, format="json").status_code == 400  # feature is off
    _flag(reactions.COSMETICS, True)
    assert _body(c.get(URL))["options"]["cosmetic_themes"] == ["ramadan"]
    assert c.patch(URL, {"cosmetic_theme": "ramadan"}, format="json").status_code == 200
    assert c.patch(URL, {"cosmetic_theme": "unknown"}, format="json").status_code == 400
    assert c.patch(URL, {"cosmetic_theme": ""}, format="json").status_code == 200  # no theme is always allowed


def test_a_theme_of_an_inactive_season_is_refused():
    u = _user("theme2@example.test")
    _season("eid", active=False)
    _flag(reactions.COSMETICS, True)
    assert _api(u).patch(URL, {"cosmetic_theme": "eid"}, format="json").status_code == 400


def test_what_rashid_knows_lists_categories_with_consent_and_the_persons_switch():
    from apps.analytics.taxonomy import EVENTS

    u = _user("knows@example.test", consent={FUNCTIONAL: True, ANALYTICS: False})
    RashidReactionRule.objects.create(name="r1", event="step_stuck", message_key="k", is_active=True)
    cat = EVENTS["step_stuck"].category
    knows = {k["category"]: k for k in _body(_api(u).get(URL))["knows"]}
    assert cat in knows
    row = knows[cat]
    assert row["purpose"] == ANALYTICS and row["consent_granted"] is False
    assert row["in_use"] is True and row["muted"] is False
    assert row["label_en"] and row["label_ar"]
    _api(u).patch(URL, {"muted_categories": [cat]}, format="json")
    knows = {k["category"]: k for k in _body(_api(u).get(URL))["knows"]}
    assert knows[cat]["muted"] is True


def test_the_list_holds_no_event_contents():
    u = _user("nocontent@example.test", consent={FUNCTIONAL: True, ANALYTICS: True})
    text = _api(u).get(URL).content.decode()
    assert "properties" not in text and "email" not in text


def test_with_no_active_rule_the_struggle_category_is_listed_as_not_in_use_by_rules():
    u = _user("norule@example.test")
    knows = _body(_api(u).get(URL))["knows"]
    assert knows and all(k["in_use"] is False for k in knows)


def test_it_says_whether_reactions_are_on():
    u = _user("on@example.test")
    assert _body(_api(u).get(URL))["reactions_enabled"] is False
    _flag(reactions.SWITCH, True)
    assert _body(_api(u).get(URL))["reactions_enabled"] is True
