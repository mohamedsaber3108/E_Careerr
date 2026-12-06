"""P01: server-side saved views per staff user per module."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, FeatureFlag, SavedView

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/saved-views/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def flag_on():
    FeatureFlag.objects.update_or_create(key="admin_saved_views", defaults={"label": "x", "is_enabled": True})


@pytest.fixture
def staff():
    u = User.objects.create_user(email="sv-a@example.test", password=None, role="admin")
    return u


@pytest.fixture
def other_staff():
    return User.objects.create_user(email="sv-b@example.test", password=None, role="admin")


def test_flag_off_refuses(staff):
    assert _client(staff).get(BASE).status_code == 403


def test_candidate_refused(flag_on):
    u = User.objects.create_user(email="sv-c@example.test", password=None, role="jobseeker")
    assert _client(u).get(BASE).status_code == 403


def test_create_list_delete_roundtrip(flag_on, staff):
    c = _client(staff)
    r = c.post(BASE, {"module": "companies", "name": "Pending EG", "params": {"state": "pending", "q": "cairo"}},
               format="json")
    assert r.status_code == 201, r.content
    row = r.json()["data"]
    assert row["params"] == {"state": "pending", "q": "cairo"}
    got = c.get(BASE + "?module=companies").json()["data"]["results"]
    assert [g["name"] for g in got] == ["Pending EG"]
    assert c.get(BASE + "?module=jobs").json()["data"]["results"] == []
    assert c.delete(f"{BASE}{row['uuid']}/").status_code == 200
    assert SavedView.objects.count() == 0


def test_views_are_private_to_their_owner(flag_on, staff, other_staff):
    row = _client(staff).post(BASE, {"module": "jobs", "name": "Mine", "params": {}}, format="json").json()["data"]
    assert _client(other_staff).get(BASE).json()["data"]["results"] == []
    assert _client(other_staff).delete(f"{BASE}{row['uuid']}/").status_code == 404
    assert SavedView.objects.count() == 1


def test_duplicate_name_is_refused(flag_on, staff):
    c = _client(staff)
    body = {"module": "jobs", "name": "Same", "params": {}}
    assert c.post(BASE, body, format="json").status_code == 201
    assert c.post(BASE, body, format="json").status_code == 409


@pytest.mark.parametrize("body", [
    {"module": "Bad Module!", "name": "x", "params": {}},
    {"module": "jobs", "name": "   ", "params": {}},
    {"module": "jobs", "name": "x", "params": {"nested": {"a": 1}}},
    {"module": "jobs", "name": "x", "params": {"bad key": "v"}},
    {"module": "jobs", "name": "x", "params": ["a"]},
])
def test_bad_input_is_refused(flag_on, staff, body):
    assert _client(staff).post(BASE, body, format="json").status_code == 400


def test_per_module_limit(flag_on, staff):
    for i in range(30):
        SavedView.objects.create(owner=staff, module="jobs", name=f"v{i}", params={})
    r = _client(staff).post(BASE, {"module": "jobs", "name": "one-more", "params": {}}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "limit_reached"
