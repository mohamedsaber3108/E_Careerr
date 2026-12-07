import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analytics.views_events import DROPPED_COUNTER_KEY, EventIngestView
from apps.events.models import EventLog
from apps.legal.models import CookieConsent

pytestmark = pytest.mark.django_db
URL = "/api/v1/analytics/events/"
User = get_user_model()


@pytest.fixture
def user():
    return User.objects.create_user(email="ev@example.com", password="pw-12345-Xy")


def _consent(user, **cats):
    CookieConsent.objects.create(
        user=user, action="custom", categories={"necessary": True, **cats}
    )


def _body(*names, **props):
    return {"events": [{"name": n, "properties": props or {"job_id": "j1"}} for n in names]}


def test_valid_event_stored(user):
    _consent(user, analytics=True)
    c = APIClient()
    c.force_authenticate(user)
    r = c.post(URL, _body("job_viewed", job_id="j1", source="search"), format="json")
    assert r.status_code == 202
    assert r.data["data"] == {"accepted": 1, "dropped": 0}
    ev = EventLog.objects.get(event_type="job_viewed")
    assert ev.user_id == user.id and ev.target_id == "j1"
    assert ev.data == {"job_id": "j1", "source": "search", "origin": "client"}


def test_unknown_event_rejected(user):
    c = APIClient()
    c.force_authenticate(user)
    assert c.post(URL, _body("hack_event"), format="json").status_code == 400


def test_oversize_batch_rejected(user):
    c = APIClient()
    c.force_authenticate(user)
    assert c.post(URL, _body(*["job_viewed"] * 21), format="json").status_code == 400


def test_no_consent_dropped_and_counted(user):
    cache.delete(DROPPED_COUNTER_KEY)
    c = APIClient()
    c.force_authenticate(user)
    r = c.post(URL, _body("job_viewed"), format="json")
    assert r.status_code == 204
    assert EventLog.objects.count() == 0
    assert cache.get(DROPPED_COUNTER_KEY) == 1


def test_declined_analytics_dropped(user):
    _consent(user, analytics=False)
    c = APIClient()
    c.force_authenticate(user)
    assert c.post(URL, _body("job_viewed"), format="json").status_code == 204


def test_anonymous_without_consent_dropped():
    assert APIClient().post(URL, _body("job_viewed"), format="json").status_code == 204
    assert EventLog.objects.count() == 0


def test_anonymous_with_session_consent_stored():
    c = APIClient()
    session = c.session
    session.save()
    CookieConsent.objects.create(
        session_key=session.session_key, action="accept_all",
        categories={"necessary": True, "analytics": True},
    )
    c.cookies["sessionid"] = session.session_key
    assert c.post(URL, _body("job_viewed"), format="json").status_code == 202
    assert EventLog.objects.filter(event_type="job_viewed", user__isnull=True).count() == 1


@pytest.mark.parametrize("props", [
    {"job_id": "j1", "email": "a@b.com"},
    {"job_id": "j1", "cv_text": "my cv"},
    {"job_id": "x" * 101},
    {"job_id": {"nested": 1}},
    {},
])
def test_pii_and_bad_properties_rejected(user, props):
    _consent(user, analytics=True)
    c = APIClient()
    c.force_authenticate(user)
    r = c.post(URL, {"events": [{"name": "job_viewed", "properties": props}]}, format="json")
    assert r.status_code == 400
    assert EventLog.objects.count() == 0


def test_throttle_scope_present():
    from django.conf import settings
    from config.settings import base

    assert EventIngestView.throttle_scope == "analytics_events"
    assert "analytics_events" in settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    assert '"analytics_events"' in open(base.__file__).read()
