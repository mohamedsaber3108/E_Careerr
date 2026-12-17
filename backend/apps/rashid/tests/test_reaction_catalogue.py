"""Spec 11 task 11: `rashid_reactions` and `rashid_cosmetics` are catalogue features. Each has a kill switch (OFF),
plan values, an admin screen entry, a place in the go-live inventory, and the reaction engine obeys them."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command

from apps.core import go_live
from apps.core.models import FeatureFlag
from apps.legal.consent_purposes import ANALYTICS, FUNCTIONAL
from apps.payments.models import Feature, PlanFeature
from apps.rashid import reactions
from apps.rashid.models import RashidReactionRule, RashidSeason

pytestmark = pytest.mark.django_db
User = get_user_model()
KEYS = ("rashid_reactions", "rashid_cosmetics")


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()  # the plan answer is cached for a minute
    yield
    cache.clear()


def _user(email="cat@example.test"):
    from apps.legal.models import CookieConsent

    u = User.objects.create_user(email=email, password=None, role="candidate")
    CookieConsent.objects.create(user=u, action="custom", categories={FUNCTIONAL: True, ANALYTICS: True})
    return u


def _flag(key, on):
    FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": on, "category": "catalogue"})


def _season_rule():
    from datetime import timedelta

    from django.utils import timezone

    today = timezone.now().date()
    season = RashidSeason.objects.create(key="cat-season", name_en="S", name_ar="س", theme="ramadan", is_active=True,
                                         starts_on=today - timedelta(days=1), ends_on=today + timedelta(days=1))
    RashidReactionRule.objects.filter(name="CV uploaded").update(is_active=True, season=season)


def test_both_features_exist_in_the_catalogue_with_labels_in_both_languages():
    for key in KEYS:
        f = Feature.objects.get(key=key)
        assert (f.type, f.audience, f.is_active) == ("bool", "individual", True)
        assert f.label_en and f.label_ar and f.label_ar != f.label_en


def test_both_switches_exist_and_start_off():
    for key in KEYS:
        row = FeatureFlag.objects.get(key=key)
        assert row.is_enabled is False and row.category == "catalogue"


def test_the_plans_carry_the_suggested_values_pending_owner_approval():
    call_command("seed_pricing_catalog", verbosity=0)
    cell = {(c.plan.slug, c.feature.key): c for c in PlanFeature.objects.filter(feature__key__in=KEYS)}
    for plan in ("individual-free", "individual-pro", "individual-plus"):
        assert cell[(plan, "rashid_reactions")].value_json is True
    assert [cell[(p, "rashid_cosmetics")].value_json for p in
            ("individual-free", "individual-pro", "individual-plus")] == [False, True, True]
    assert {c.source for c in cell.values()} == {"suggested_pending_owner_approval"}
    assert not any(k[0].startswith("employer") for k in cell)  # employers have no Rashid reactions


def test_the_inventory_maps_the_surfaces_to_the_reaction_feature():
    inv = go_live.load_inventory()
    assert go_live.map_value(inv, "api", "api/v1/rashid/reactions/config") == "rashid_reactions"
    assert go_live.map_value(inv, "beat", "apps.rashid.tasks.purge_reaction_log") == "rashid_reactions"
    assert go_live.map_value(inv, "api", "api/v1/rashid/conversations") == "rashid_assistant"  # the chat is unchanged


def test_the_admin_has_screens_for_both_features():
    from apps.core import feature_admin_map

    assert feature_admin_map.problems(go_live.load_inventory()) == []
    for key in KEYS:
        assert any(s.startswith("model:rashid.") for s in feature_admin_map.ENTRIES[key].screens), key


def test_the_kill_switch_stops_reactions_at_once_and_turning_it_on_starts_them():
    u = _user()
    RashidReactionRule.objects.filter(name="CV uploaded").update(is_active=True)
    assert reactions.react(u, "cv_uploaded") is None  # seeded OFF
    _flag("rashid_reactions", True)
    assert reactions.react(u, "cv_uploaded")
    _flag("rashid_reactions", False)
    RashidReactionRule.objects.filter(name="CV uploaded").update(cooldown_seconds=1)
    from apps.rashid.models import RashidReactionLog

    RashidReactionLog.objects.all().delete()
    assert reactions.react(u, "cv_uploaded") is None


def test_the_theme_needs_the_cosmetics_switch():
    u = _user()
    _flag("rashid_reactions", True)
    _season_rule()
    assert reactions.react(u, "cv_uploaded")["theme"] == ""  # cosmetics OFF: the reaction comes, the theme does not
    _flag("rashid_cosmetics", True)
    from apps.rashid.models import RashidReactionLog

    RashidReactionLog.objects.all().delete()
    assert reactions.react(u, "cv_uploaded")["theme"] == "ramadan"


def test_plan_cells_are_ignored_until_plan_limits_are_enforced():
    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_reactions", True)
    RashidReactionRule.objects.filter(name="CV uploaded").update(is_active=True)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key="rashid_reactions").update(value_json=False)
    assert reactions.react(u, "cv_uploaded")  # `entitlements_enforced` is OFF, so the cell does not matter yet


def test_with_plan_limits_enforced_the_plan_decides_reactions_and_themes():
    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_reactions", True)
    _flag("rashid_cosmetics", True)
    _flag("entitlements_enforced", True)
    _season_rule()
    free = PlanFeature.objects.filter(plan__slug="individual-free")
    from apps.rashid.models import RashidReactionLog

    # A suggested value limits nobody until the owner approves it (the engine ignores it): so the cells start suggested.
    got = reactions.react(u, "cv_uploaded")
    assert got and got["theme"] == "ramadan"
    free.filter(feature__key__in=KEYS).update(source="admin")  # the owner approved the suggested values
    RashidReactionLog.objects.all().delete()
    cache.clear()  # a plan answer is kept for a minute
    # the approved free plan: reactions yes, themes no
    got = reactions.react(u, "cv_uploaded")
    assert got and got["theme"] == ""
    free.filter(feature__key="rashid_cosmetics").update(value_json=True)
    RashidReactionLog.objects.all().delete()
    cache.clear()
    assert reactions.react(u, "cv_uploaded")["theme"] == "ramadan"
    free.filter(feature__key="rashid_reactions").update(value_json=False)
    RashidReactionLog.objects.all().delete()
    cache.clear()
    assert reactions.react(u, "cv_uploaded") is None  # the plan no longer includes reactions
    assert RashidReactionLog.objects.count() == 0


def test_an_error_while_checking_the_plan_shows_less_never_more():
    from unittest import mock

    u = _user()
    _flag("rashid_reactions", True)
    _flag("rashid_cosmetics", True)
    with mock.patch("apps.payments.entitlements.mode", side_effect=RuntimeError("plan lookup failed")):
        assert reactions.entitled(u, "rashid_cosmetics") is False
        assert reactions.entitled(u, "rashid_reactions") is False
        assert reactions._plan_allows(u, "rashid_reactions") is False


def test_a_missing_switch_row_means_off_in_every_plan_mode():
    u = _user()
    FeatureFlag.objects.filter(key__in=KEYS).delete()
    assert reactions.entitled(u, "rashid_cosmetics") is False and reactions.entitled(u, "rashid_reactions") is False
    _flag("entitlements_enforced", True)
    assert reactions.entitled(u, "rashid_cosmetics") is False
    FeatureFlag.objects.filter(key="entitlements_enforced").delete()
    _flag("entitlements_shadow", True)
    assert reactions.entitled(u, "rashid_cosmetics") is False
    RashidReactionRule.objects.filter(name="CV uploaded").update(is_active=True)
    assert reactions.react(u, "cv_uploaded") is None


@pytest.mark.parametrize("mode_flag", ["entitlements_enforced", "entitlements_shadow"])
def test_the_cosmetics_switch_off_means_no_theme_in_enforce_and_in_shadow_mode(mode_flag):
    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_reactions", True)
    _flag("rashid_cosmetics", False)
    _flag(mode_flag, True)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key__in=KEYS).update(
        source="admin", value_json=True)  # the plan includes themes, the switch says no
    _season_rule()
    assert reactions.react(u, "cv_uploaded")["theme"] == ""


def test_shadow_mode_counts_but_never_hides_a_reaction_or_a_theme():
    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_reactions", True)
    _flag("rashid_cosmetics", True)
    _flag("entitlements_shadow", True)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key__in=KEYS).update(
        source="admin", value_json=False)  # the plan says no to both
    _season_rule()
    got = reactions.react(u, "cv_uploaded")
    assert got and got["theme"] == "ramadan"  # watch only: nobody is refused


def test_the_old_log_rows_are_purged_even_while_the_switch_is_off():
    from datetime import timedelta

    from django.utils import timezone

    from apps.rashid.models import RashidReactionLog
    from apps.rashid.tasks import purge_reaction_log

    u = _user()
    assert FeatureFlag.objects.get(key="rashid_reactions").is_enabled is False
    row = RashidReactionLog.objects.create(user=u, event="cv_uploaded", expression="proud", message_key="cv-uploaded")
    RashidReactionLog.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(days=400))
    assert purge_reaction_log() >= 1
    assert not RashidReactionLog.objects.filter(pk=row.pk).exists()


def test_shadow_mode_counts_every_would_be_refusal_because_it_is_not_cached():
    from django.db.models import Sum

    from apps.payments.models_subscriptions import EntitlementShadowCount

    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_cosmetics", True)
    _flag("entitlements_shadow", True)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key="rashid_cosmetics").update(
        source="admin", value_json=False)
    for _ in range(3):
        assert reactions.entitled(u, "rashid_cosmetics") is True  # watch only: nobody is refused
    total = EntitlementShadowCount.objects.filter(feature_key="rashid_cosmetics").aggregate(n=Sum("count"))["n"]
    assert total == 3  # a pricing input: three checks are three counts, not one per minute


def test_a_cache_outage_falls_back_to_the_real_plan_check():
    from unittest import mock

    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_cosmetics", True)
    _flag("entitlements_enforced", True)
    free = PlanFeature.objects.filter(plan__slug="individual-free", feature__key="rashid_cosmetics")
    free.update(source="admin", value_json=True)
    real_get, real_set = cache.get, cache.set

    def flaky(real):  # only the plan answer's cache entry fails; the flag cache keeps working
        def call(key, *args, **kwargs):
            if str(key).startswith("rashid:plan:"):
                raise ConnectionError("redis down")
            return real(key, *args, **kwargs)
        return call

    with mock.patch("django.core.cache.cache.get", side_effect=flaky(real_get)), \
            mock.patch("django.core.cache.cache.set", side_effect=flaky(real_set)):
        assert reactions._plan_allows(u, "rashid_cosmetics") is True  # the plan says yes: the outage changes nothing
        free.update(value_json=False)
        assert reactions._plan_allows(u, "rashid_cosmetics") is False  # and it is not stuck on an old answer


def test_the_plan_answer_is_kept_for_a_minute_and_the_switch_is_not():
    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_cosmetics", True)
    _flag("entitlements_enforced", True)
    free = PlanFeature.objects.filter(plan__slug="individual-free", feature__key="rashid_cosmetics")
    free.update(source="admin", value_json=True)
    assert reactions.entitled(u, "rashid_cosmetics") is True
    free.update(value_json=False)
    assert reactions.entitled(u, "rashid_cosmetics") is True  # the plan answer is cached for 60 seconds
    _flag("rashid_cosmetics", False)
    assert reactions.entitled(u, "rashid_cosmetics") is False  # but the admin switch acts at once
    cache.clear()
    _flag("rashid_cosmetics", True)
    assert reactions.entitled(u, "rashid_cosmetics") is False  # a fresh read sees the new plan value


def test_a_reaction_in_enforce_mode_reads_the_plan_once_and_the_next_one_from_the_cache():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.rashid.models import RashidReactionConfig, RashidReactionLog

    call_command("seed_pricing_catalog", verbosity=0)
    u = _user()
    _flag("rashid_reactions", True)
    _flag("entitlements_enforced", True)
    RashidReactionRule.objects.filter(name="CV uploaded").update(is_active=True, cooldown_seconds=1)
    RashidReactionConfig.objects.update(min_gap_seconds=1, daily_cap=50)
    with CaptureQueriesContext(connection) as first:
        assert reactions.react(u, "cv_uploaded")
    RashidReactionLog.objects.all().delete()  # so the second call is a reaction too, and only the cost differs
    with CaptureQueriesContext(connection) as second:
        assert reactions.react(u, "cv_uploaded")
    plan_read = len(first) - len(second)
    assert plan_read >= 8, (len(first), len(second))  # the plan and the grants are read once ...
    assert len(second) <= 20  # ... and the second reaction costs what it costs with plan limits off
    assert len(first) <= 45
