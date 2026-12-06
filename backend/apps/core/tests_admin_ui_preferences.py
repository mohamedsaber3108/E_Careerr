"""P01: console preferences saved per staff user."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag, StaffUiPreference

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/admin-api/me/preferences/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def flag_on():
    FeatureFlag.objects.update_or_create(key="admin_ui_preferences", defaults={"label": "x", "is_enabled": True})


@pytest.fixture
def staff():
    return User.objects.create_user(email="pref-a@example.test", password=None, role="admin")


def test_flag_off_refuses(staff):
    assert _client(staff).get(URL).status_code == 403


def test_candidate_refused(flag_on):
    u = User.objects.create_user(email="pref-c@example.test", password=None, role="jobseeker")
    assert _client(u).get(URL).status_code == 403


def test_first_read_is_empty_then_saved_values_come_back(flag_on, staff):
    c = _client(staff)
    assert c.get(URL).json()["data"] == {"language": None, "theme": None, "sidebar_collapsed": None}
    r = c.put(URL, {"language": "ar", "theme": "dark", "sidebar_collapsed": True}, format="json")
    assert r.status_code == 200
    assert c.get(URL).json()["data"] == {"language": "ar", "theme": "dark", "sidebar_collapsed": True}


def test_partial_update_changes_only_the_keys_sent(flag_on, staff):
    c = _client(staff)
    c.put(URL, {"language": "ar", "theme": "dark"}, format="json")
    c.put(URL, {"theme": "system"}, format="json")
    assert c.get(URL).json()["data"]["language"] == "ar"
    assert StaffUiPreference.objects.filter(user=staff).count() == 1


def test_preferences_are_per_user(flag_on, staff):
    other = User.objects.create_user(email="pref-b@example.test", password=None, role="admin")
    _client(staff).put(URL, {"language": "ar"}, format="json")
    assert _client(other).get(URL).json()["data"]["language"] is None


@pytest.mark.parametrize("body", [{"language": "fr"}, {"theme": "blue"}, {"sidebar_collapsed": "yes"}])
def test_bad_values_refused(flag_on, staff, body):
    assert _client(staff).put(URL, body, format="json").status_code == 400
