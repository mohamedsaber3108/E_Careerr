"""Spec 01 task 4: feature flags, kill switches and overrides."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.core import flags
from apps.core.models import FeatureFlag, FeatureOverride

User = get_user_model()
SEEDED = ["scraping", "rashid", "voice", "recommendations", "assisted_apply", "checkout", "campaigns", "admin_agent"]


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(key="f1", on=True, **kw):
    return FeatureFlag.objects.create(key=key, label=key, is_enabled=on, **kw)


def _user(email="fl@example.test", role="jobseeker"):
    return User.objects.create_user(email=email, password=None, role=role)


@pytest.mark.django_db
def test_core_flags_are_seeded_and_on():
    for key in SEEDED:
        # payments start OFF (they also need PAYMENTS_ENABLED); everything else is live today
        assert FeatureFlag.objects.filter(key=key, is_enabled=(key != "checkout")).exists(), key


@pytest.mark.django_db
def test_unknown_key_uses_default():
    assert flags.is_enabled("nope") is True
    assert flags.is_enabled("nope", default=False) is False


@pytest.mark.django_db
def test_global_off_is_a_kill_switch_even_with_an_on_override():
    f = _flag(on=False)
    u = _user()
    FeatureOverride.objects.create(flag=f, scope_type="user", scope_id=str(u.pk), enabled=True)
    assert flags.is_enabled("f1", user=u) is False


@pytest.mark.django_db
def test_override_off_for_one_user_only():
    f = _flag()
    a, b = _user("a@example.test"), _user("b@example.test")
    FeatureOverride.objects.create(flag=f, scope_type="user", scope_id=str(a.pk), enabled=False)
    assert flags.is_enabled("f1", user=a) is False
    assert flags.is_enabled("f1", user=b) is True


@pytest.mark.django_db
def test_precedence_user_beats_audience():
    f = _flag()
    u = _user()
    FeatureOverride.objects.create(flag=f, scope_type="audience", scope_id="candidate", enabled=False)
    assert flags.is_enabled("f1", user=u) is False
    FeatureOverride.objects.create(flag=f, scope_type="user", scope_id=str(u.pk), enabled=True)
    assert flags.is_enabled("f1", user=u) is True


@pytest.mark.django_db
def test_company_and_plan_scopes():
    f = _flag()
    FeatureOverride.objects.create(flag=f, scope_type="company", scope_id="c-1", enabled=False)
    FeatureOverride.objects.create(flag=f, scope_type="plan", scope_id="free", enabled=False)
    assert flags.is_enabled("f1", company="c-1") is False
    assert flags.is_enabled("f1", company="c-2") is True
    assert flags.is_enabled("f1", plan="free") is False
    assert flags.is_enabled("f1", plan="pro") is True


@pytest.mark.django_db
def test_expired_override_is_ignored():
    f = _flag()
    u = _user()
    FeatureOverride.objects.create(flag=f, scope_type="user", scope_id=str(u.pk), enabled=False,
                                   expires_at=timezone.now() - timedelta(minutes=1))
    assert flags.is_enabled("f1", user=u) is True


@pytest.mark.django_db
def test_cache_is_cleared_when_the_switch_changes():
    f = _flag()
    assert flags.is_enabled("f1") is True
    f.is_enabled = False
    f.save()
    assert flags.is_enabled("f1") is False


@pytest.mark.django_db
def test_percentage_rollout_is_stable_per_user():
    _flag(enabled_percentage=50)
    u = _user()
    first = flags.is_enabled("f1", user=u)
    cache.clear()
    assert all(flags.is_enabled("f1", user=u) is first for _ in range(5))


@pytest.mark.django_db
def test_employer_only_flag_hides_from_candidates():
    _flag(employer_only=True)
    assert flags.is_enabled("f1", user=_user("c@example.test")) is False
    assert flags.is_enabled("f1", user=_user("e@example.test", role="employer")) is True


@pytest.mark.django_db
def test_permission_class_refuses_with_feature_disabled_code():
    _flag(key="gate", on=False)
    perm = flags.FeatureEnabled("gate")()

    class R:
        user = _user("p@example.test")

    assert perm.has_permission(R(), None) is False
    assert perm.message["code"] == "feature_disabled"


@pytest.mark.django_db
def test_government_tile_switch_is_seeded_off_and_public():
    from rest_framework.test import APIClient

    assert FeatureFlag.objects.filter(key="government_audience", is_enabled=False).exists()
    c = APIClient()
    r = c.get("/api/v1/core/public-switches/")
    assert r.status_code == 200 and r.json()["data"] == {"government_audience": False, "redirects_manager": False, "issue_center": False}
    FeatureFlag.objects.filter(key="government_audience").update(is_enabled=True)
    cache.clear()
    assert c.get("/api/v1/core/public-switches/").json()["data"] == {"government_audience": True, "redirects_manager": False, "issue_center": False}


@pytest.mark.django_db
def test_public_switches_never_expose_other_keys():
    from rest_framework.test import APIClient

    _flag(key="secret_internal", on=True)
    assert set(APIClient().get("/api/v1/core/public-switches/").json()["data"]) == {"government_audience", "redirects_manager", "issue_center"}
