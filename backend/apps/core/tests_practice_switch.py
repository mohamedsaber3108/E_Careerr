"""FT-25 step 2: the switch that shows or hides the three practice pages. It starts OFF."""
import pytest
from django.template.loader import render_to_string

from apps.core.flags import clear_cache, is_enabled
from apps.core.models import FeatureFlag
from apps.emails import tasks

KEY = "education_practice_visible"


@pytest.mark.django_db
def test_switch_row_exists_and_starts_off():
    flag = FeatureFlag.objects.get(key=KEY)
    assert flag.is_enabled is False
    assert flag.category == "platform"
    assert is_enabled(KEY, default=False) is False


@pytest.mark.django_db
def test_public_feature_map_leaves_the_switch_out_while_off(client):
    data = client.get("/api/v1/core/feature-maturity/").json()["data"]
    assert KEY not in data


@pytest.mark.django_db
def test_public_feature_map_shows_the_switch_once_on(client):
    FeatureFlag.objects.filter(key=KEY).update(is_enabled=True)
    clear_cache(KEY)
    data = client.get("/api/v1/core/feature-maturity/").json()["data"]
    assert KEY in data


@pytest.mark.django_db
def test_digest_flag_helper_follows_the_switch():
    assert tasks._practice_visible(None) is False
    FeatureFlag.objects.filter(key=KEY).update(is_enabled=True)
    clear_cache(KEY)
    assert tasks._practice_visible(None) is True


def _digest(show_practice):
    return render_to_string("weekly_career_digest.html", {
        "user_name": "Sara", "matching_jobs": [], "progress": {}, "skill_tip": "tip",
        "platform_url": "https://jobs.usamif.com", "show_practice": show_practice,
    })


def test_digest_hides_the_practice_button_while_off():
    assert "/app/interviews" not in _digest(False)


def test_digest_shows_the_practice_button_while_on():
    assert "/app/interviews" in _digest(True)
