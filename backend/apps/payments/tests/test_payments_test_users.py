"""PAYMENTS_TEST_USERS: while set, only those emails can start a checkout (staff sandbox payment)."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()
URLS = ["/api/v1/payments/checkout/", "/api/v1/payments/mpgs/session/"]


def _client(email):
    c = APIClient()
    c.force_authenticate(User.objects.create_user(email=email, password=None, role="jobseeker"))
    return c


@pytest.mark.django_db
@pytest.mark.parametrize("url", URLS)
def test_user_outside_the_allowlist_gets_payments_disabled(settings, url):
    settings.PAYMENTS_ENABLED = True
    settings.PAYMENTS_TEST_USERS = ["staff@example.test"]
    r = _client("someone@example.test").post(url, {"package": "x", "order": "x"}, format="json")
    assert r.status_code == 503
    assert r.json()["errors"]["code"] == "payments_disabled"


@pytest.mark.django_db
@pytest.mark.parametrize("url", URLS)
def test_listed_user_passes_the_gate_case_insensitively(settings, url):
    settings.PAYMENTS_ENABLED = True
    settings.PAYMENTS_TEST_USERS = ["staff@example.test"]
    r = _client("Staff@Example.test").post(url, {"package": "nope", "order": "nope"}, format="json")
    # Past the gate: the view answers about the package/order, not "payments_disabled".
    assert r.status_code in (400, 403, 404)
    assert (r.json().get("errors") or {}).get("code") != "payments_disabled"


@pytest.mark.django_db
def test_empty_allowlist_changes_nothing(settings):
    settings.PAYMENTS_ENABLED = True
    settings.PAYMENTS_TEST_USERS = []
    r = _client("anyone@example.test").post(URLS[0], {"package": "nope"}, format="json")
    assert (r.json().get("errors") or {}).get("code") != "payments_disabled"


@pytest.mark.django_db
def test_allowlist_does_not_open_payments_when_they_are_off(settings):
    settings.PAYMENTS_ENABLED = False
    settings.PAYMENTS_TEST_USERS = ["staff@example.test"]
    r = _client("staff@example.test").post(URLS[0], {"package": "x"}, format="json")
    assert r.status_code == 503
