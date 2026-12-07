"""Spec 08 tracking coverage: one test per event added on the server, the PII scrub, consent, dashboards."""
import datetime
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analytics import product_events
from apps.analytics.views_events import EventIngestView  # noqa: F401  (imported to keep the route loaded)
from apps.career.models import CareerProfile
from apps.core.models import FeatureFlag
from apps.events.emitter import emit, scrub_event_data
from apps.events.models import EventLog
from apps.jobs.models import Company, Job
from apps.legal.models import CookieConsent

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _user(email="pe@example.test"):
    return User.objects.create_user(email=email, password="TestPass123!", role="jobseeker")


def _events(name, user=None):
    qs = EventLog.objects.filter(event_type=name)
    return qs.filter(user=user) if user else qs


def _job(slug="pe-job", **kw):
    company = Company.objects.get_or_create(name="Acme", slug="acme")[0]
    return Job.objects.create(
        company=company, title="Role", slug=slug, location="Remote", location_type="remote", industry="technology",
        experience_level="mid", description="d", source_url="https://b.test/" + slug,
        posted_at=datetime.date.today(), quality_state="active", **kw)


def _has_no_pii(row):
    text = repr(row.data).lower()
    return "@" not in text and "email" not in row.data and "message" not in row.data


# ── first login ─────────────────────────────────────────────────────────

def test_first_login_is_emitted_once_with_the_login_event():
    u = _user()
    c = APIClient()
    for _ in range(2):
        assert c.post("/api/v1/auth/login/", {"email": u.email, "password": "TestPass123!"}, format="json").status_code == 200
    assert _events("first_login", u).count() == 1
    assert _events("user_logged_in", u).count() == 2
    assert _events("first_login", u).get().data == {"role": "jobseeker"}


# ── profile completed ───────────────────────────────────────────────────

def test_profile_completed_once_when_the_score_first_reaches_the_line():
    u = _user("pc@example.test")
    profile = CareerProfile.objects.create(user=u, completeness_score=0.3)
    profile.completeness_score = 0.6
    profile.save()
    assert _events("profile_completed", u).count() == 0
    profile.completeness_score = 0.85
    profile.save()
    assert _events("profile_completed", u).count() == 1
    profile.completeness_score = 0.9
    profile.save()
    profile.completeness_score = 0.5
    profile.save()
    profile.completeness_score = 0.95
    profile.save()
    assert _events("profile_completed", u).count() == 1  # only the first time


# ── interviews ──────────────────────────────────────────────────────────

def test_interview_started_and_completed_helpers_carry_enums_only():
    from apps.interviews.models import InterviewSession

    u = _user("iv@example.test")
    s = InterviewSession.objects.create(user=u, interview_type="technical", target_role="Secret Role Name",
                                        difficulty="medium", mode="text", status="in_progress")
    product_events.interview_started(u, s)
    product_events.interview_completed(u, s, 82)
    a, b = _events("interview_session_started", u).get(), _events("interview_session_completed", u).get()
    assert a.data == {"interview_type": "technical", "difficulty": "medium"}
    assert b.data == {"interview_type": "technical", "score_band": "high"}
    assert "Secret" not in repr(a.data) + repr(b.data)


# ── cover letter and CV tailor ──────────────────────────────────────────

def test_cover_letter_endpoint_emits_one_event():
    u = _user("cl@example.test")
    job = _job("cl-job", status="active")
    c = APIClient()
    c.force_authenticate(u)
    fake = {"content": "Dear team", "confidence": 0.9, "word_count": 2}
    with mock.patch("apps.career.views_cover_letter.cover_letter_service.generate_cover_letter", return_value=fake):
        r = c.post(f"/api/v1/career/cover-letter/{job.uuid}/", {"tone": "formal"}, format="json")
    assert r.status_code in (200, 201), r.content
    ev = _events("cover_letter_generated", u).get()
    assert ev.data == {"version": 1} and ev.target_id == str(job.pk)


def test_cv_tailor_flow_counts_one_server_event_not_two():
    u = _user("ct@example.test")
    job = _job("ct-job")
    c = APIClient()
    c.force_authenticate(u)
    with mock.patch("apps.career.cv_tailor_service.cv_tailor_service.tailor_for_job", return_value={"ok": True}):
        r = c.post(f"/api/v1/career/jobs/{job.uuid}/tailor/", {}, format="json")
    assert r.status_code == 200, r.content
    with mock.patch("apps.career.views_cv_tailor.cv_tailor_service.analyze", return_value={"ok": True}):
        r = c.post(f"/api/v1/career/cv-tailor/{job.uuid}/", {}, format="json")
    assert r.status_code == 200, r.content
    assert _events("cv_tailored", u).get().data == {"source": "server"}  # only the tailor endpoint counts


# ── upgrade prompt ──────────────────────────────────────────────────────

def test_a_plan_refusal_emits_upgrade_prompt_shown_with_feature_and_reason_only():
    from rest_framework.test import APIRequestFactory
    from rest_framework.request import Request

    from apps.core.exceptions import custom_exception_handler
    from apps.payments.entitlements import EntitlementDenied

    from django.core.cache import cache

    cache.clear()
    u = _user("up@example.test")
    req = Request(APIRequestFactory().get("/x/"))
    req.user = u
    denied = EntitlementDenied({"code": "upgrade_required", "reason": "limit_reached", "feature": "cv_tailor",
                                "message": "You have reached your plan limit.", "upgrade_options": []}, 402)
    resp = custom_exception_handler(denied, {"request": req})
    assert resp.status_code == 402
    ev = _events("upgrade_prompt_shown", u).get()
    assert ev.data == {"reason": "limit_reached"} and ev.target_id == "cv_tailor"
    off = EntitlementDenied({"code": "feature_disabled", "feature": "x", "message": "off", "upgrade_options": []}, 403)
    custom_exception_handler(off, {"request": req})
    assert _events("upgrade_prompt_shown", u).count() == 1  # a switched-off feature is not an upgrade prompt


def test_repeated_plan_refusals_write_one_event_per_user_and_feature_per_hour():
    from django.core.cache import cache

    from apps.analytics import product_events

    cache.clear()
    u, other = _user("thr@example.test"), _user("thr2@example.test")
    for _ in range(5):
        product_events.upgrade_prompt_shown(u, "cv_tailor", "limit_reached")
    product_events.upgrade_prompt_shown(u, "ai_credits", "limit_reached")
    product_events.upgrade_prompt_shown(other, "cv_tailor", "limit_reached")
    assert _events("upgrade_prompt_shown", u).count() == 2
    assert _events("upgrade_prompt_shown", other).count() == 1


# ── rashid over the socket ──────────────────────────────────────────────

def test_rashid_message_helper_stores_the_length_not_the_text():
    u = _user("rm@example.test")
    product_events.rashid_message(u, "conv-1", "my phone is 0100 123 4567", "ws")
    ev = _events("ai_message_sent", u).get()
    assert ev.data == {"chars": 25, "channel": "ws"} and "0100" not in repr(ev.data)


# ── PII scrub, consent, origin, dashboards ──────────────────────────────

def test_emit_drops_person_identifying_keys_everywhere():
    u = _user("sc@example.test")
    emit(event_type="user_registered", category="user", user=u,
         data={"email": "a@b.test", "source": "register_view", "candidate_name": "X Y", "nested": {"phone": "1", "ok": 2},
               "message": "hello", "filename": "cv-sara.pdf", "company": "Acme"})
    row = _events("user_registered").get()
    assert row.data == {"source": "register_view", "nested": {"ok": 2}, "company": "Acme"}
    assert scrub_event_data({"Email": "x", "n": 1}) == {"n": 1}


def test_an_explicit_analytics_refusal_stops_server_events_and_strict_mode_needs_a_yes(settings):
    u = _user("co@example.test")
    assert product_events.allowed(u) is True  # no choice recorded yet
    CookieConsent.objects.create(user=u, action="reject_non_essential", categories={"necessary": True, "analytics": False})
    assert product_events.allowed(u) is False
    product_events.profile_completed(u)
    assert _events("profile_completed", u).count() == 0
    CookieConsent.objects.create(user=u, action="accept_all", categories={"necessary": True, "analytics": True})
    assert product_events.allowed(u) is True
    v = _user("co2@example.test")
    settings.ANALYTICS_SERVER_EVENTS_REQUIRE_CONSENT = True
    assert product_events.allowed(v) is False


def test_browser_events_are_marked_and_dashboards_count_server_events_only():
    from apps.analytics import dashboards

    u = _user("db@example.test")
    CookieConsent.objects.create(user=u, action="accept_all", categories={"analytics": True})
    c = APIClient()
    c.force_authenticate(u)
    r = c.post("/api/v1/analytics/events/", {"events": [{"name": "job_viewed", "properties": {"job_id": "1"}}]}, format="json")
    assert r.status_code == 202
    assert _events("job_viewed", u).get().data == {"job_id": "1", "origin": "client"}
    EventLog.objects.create(event_type="job_viewed", category="job", user=u, data={"source": "job_detail"})
    EventLog.objects.create(event_type="job_applied", category="job", user=u, data={"source": "job_apply_view"})
    EventLog.objects.create(event_type="job_applied", category="job", user=u, data={"source": "submit_application"})
    for name in ("first_login", "profile_completed", "cover_letter_generated", "interview_session_started",
                 "ai_message_sent", "upgrade_prompt_shown", "checkout_started"):
        EventLog.objects.create(event_type=name, category="user", user=u)
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)
    m = dashboards._candidate(since)
    assert m["job_views"] == 1 and m["apply_clicks"] == 1 and m["apply_confirmed"] == 1
    assert (m["first_logins"], m["profiles_completed"], m["cover_letters"], m["interviews_started"],
            m["rashid_messages"], m["upgrade_prompts"], m["checkouts_started"]) == (1,) * 7


def test_upgrade_clicked_is_a_client_event():
    from apps.analytics import taxonomy

    spec, props = taxonomy.validate_event("upgrade_clicked", {"feature": "cv_tailor"})
    assert spec.purpose == taxonomy.ANALYTICS and props == {"feature": "cv_tailor"}
