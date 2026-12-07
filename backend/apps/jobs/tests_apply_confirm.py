"""Extension confirms an Apply click after the user submitted on the ATS page (product rule: user submits, we track)."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.extension_tokens import ExtensionToken
from apps.core.models import AuditEvent
from apps.employers.models import JobApplication
from apps.jobs.models import ApplyClick, Company, Job

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/jobs/apply-clicks/confirm/"
HOST = "boards.greenhouse.io"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _setup(email="conf@example.com", scopes=None):
    user = User.objects.create_user(email=email, password="pw-12345-Ok")
    company = Company.objects.create(name="Acme", slug=f"acme-{email.split('@')[0]}")
    job = Job.objects.create(
        company=company, title="Backend Engineer", slug=f"conf-{email.split('@')[0]}", location="Remote",
        location_type="remote", industry="technology", experience_level="mid", description="d",
        source_url="https://board.example/x", direct_apply_url=f"https://{HOST}/acme/jobs/1",
        apply_url_verified=True, posted_at=datetime.date.today(), quality_state="direct_verified",
    )
    click = ApplyClick.objects.create(user=user, job=job, channel="assisted")
    _, raw = ExtensionToken.create_token(user, "t", scopes=scopes)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"ExtToken {raw}")
    return user, job, click, c


def test_confirms_click_and_tracks_application_audited():
    user, job, click, c = _setup()
    r = c.post(URL, {"host": HOST, "click_id": click.pk}, format="json")
    assert r.status_code == 200, r.content
    data = r.json()["data"]
    assert data["confirmed"] and not data["already"] and data["application_recorded"]
    app = JobApplication.objects.get(user=user, job=job)
    assert app.status == "applied" and app.custom_form_responses["confirmed_by"] == "extension"
    click.refresh_from_db()
    assert click.outcome == "finished"
    assert AuditEvent.objects.filter(action="jobs.apply_click.confirm", actor=user).count() == 1
    from apps.events.models import EventLog

    ev = EventLog.objects.get(event_type="job_apply_confirmed", user=user)
    assert ev.target_id == job.slug and ev.data["click_id"] == click.pk and ev.data["host"] == HOST


def test_idempotent_second_call_makes_no_second_application_or_audit_row():
    user, job, click, c = _setup("idem@example.com")
    c.post(URL, {"host": HOST}, format="json")
    r = c.post(URL, {"host": HOST}, format="json")
    assert r.status_code == 200 and r.json()["data"]["already"] is True
    assert JobApplication.objects.filter(user=user, job=job).count() == 1
    assert AuditEvent.objects.filter(action="jobs.apply_click.confirm").count() == 1
    from apps.events.models import EventLog

    assert EventLog.objects.filter(event_type="job_apply_confirmed").count() == 1


def test_upgrades_a_self_reported_application_to_confirmed():
    user, job, click, c = _setup("self@example.com")
    JobApplication.objects.create(user=user, job=job, status="applied", custom_form_responses={"method": "apply_click_assisted"})
    r = c.post(URL, {"host": HOST}, format="json")
    assert r.status_code == 200 and r.json()["data"]["application_recorded"] is False
    assert JobApplication.objects.get(user=user, job=job).custom_form_responses["confirmed_by"] == "extension"


@pytest.mark.parametrize("body", [{"host": "evil.example"}, {"host": ""}, {"host": "boards.greenhouse.io.evil.io"}])
def test_wrong_host_does_not_confirm(body):
    user, job, click, c = _setup("host@example.com")
    assert c.post(URL, body, format="json").status_code == 404
    assert not JobApplication.objects.filter(user=user).exists()


def test_old_click_and_other_users_click_do_not_confirm():
    user, job, click, c = _setup("old@example.com")
    ApplyClick.objects.filter(pk=click.pk).update(clicked_at=click.clicked_at - datetime.timedelta(hours=72))
    assert c.post(URL, {"host": HOST}, format="json").status_code == 404
    other, _, other_click, _ = _setup("other@example.com")
    assert c.post(URL, {"host": HOST, "click_id": other_click.pk}, format="json").status_code == 404


def test_requires_extension_token_with_scope():
    _, _, click, _ = _setup("scope@example.com", scopes=["profile_read"])
    assert APIClient().post(URL, {"host": HOST}, format="json").status_code in (401, 403)
    u2, _, _, c2 = _setup("noscope@example.com", scopes=["profile_read"])
    assert c2.post(URL, {"host": HOST}, format="json").status_code == 403
    jwt = APIClient()
    jwt.force_authenticate(u2)
    assert jwt.post(URL, {"host": HOST}, format="json").status_code in (401, 403)


def test_rate_limited():
    _, _, _, c = _setup("rate@example.com")
    codes = [c.post(URL, {"host": "x.example"}, format="json").status_code for _ in range(32)]
    assert codes[:30] == [404] * 30 and codes[30] == 429


# ── tracked automatically, and "Did you apply?" for clicks nobody confirmed ──────────────────────

PENDING = "/api/v1/jobs/apply-clicks/pending/"


def _seeker(email):
    user = User.objects.create_user(email=email, password="pw-12345-Ok")
    c = APIClient()
    c.force_authenticate(user)
    return user, c


def test_confirm_creates_one_applied_application_with_source_extension_and_lists_it():
    user, job, click, c = _setup("track@example.com")
    c.post(URL, {"host": HOST}, format="json")
    c.post(URL, {"host": HOST}, format="json")
    app = JobApplication.objects.get(user=user, job=job)
    assert app.status == "applied" and app.custom_form_responses["source"] == "extension"
    seeker = APIClient()
    seeker.force_authenticate(user)
    body = seeker.get("/api/v1/users/me/applications/").json()
    rows = body["data"]["results"] if "data" in body else body["results"]
    assert len(rows) == 1 and rows[0]["status"] == "applied"
    assert rows[0]["custom_form_responses"]["confirmed_by"] == "extension"


def test_click_without_confirm_is_pending_and_yes_creates_one_application():
    user, job, click, _ = _setup("pend@example.com")
    c = APIClient()
    c.force_authenticate(user)
    rows = c.get(PENDING).json()["data"]
    assert [r["click_id"] for r in rows] == [click.pk] and rows[0]["job"]["slug"] == job.slug
    url = f"/api/v1/jobs/{job.slug}/apply-followup/"
    assert c.post(url, {"click_id": click.pk, "finished": True}, format="json").status_code == 200
    c.post(url, {"click_id": click.pk, "finished": True}, format="json")
    assert JobApplication.objects.filter(user=user, job=job, status="applied").count() == 1
    assert c.get(PENDING).json()["data"] == []


def test_no_answer_removes_it_from_pending_without_an_application():
    user, job, click, _ = _setup("pendno@example.com")
    c = APIClient()
    c.force_authenticate(user)
    c.post(f"/api/v1/jobs/{job.slug}/apply-followup/", {"click_id": click.pk, "finished": False}, format="json")
    assert c.get(PENDING).json()["data"] == []
    assert not JobApplication.objects.filter(user=user, job=job).exists()


def test_confirmed_click_is_not_pending_and_other_users_clicks_are_hidden():
    user, job, click, ext = _setup("pendconf@example.com")
    ext.post(URL, {"host": HOST}, format="json")
    c = APIClient()
    c.force_authenticate(user)
    assert c.get(PENDING).json()["data"] == []
    other, oc = _seeker("nobody@example.com")
    assert oc.get(PENDING).json()["data"] == []
    assert APIClient().get(PENDING).status_code in (401, 403)


def test_two_clicks_on_one_job_show_one_pending_row():
    user, job, click, _ = _setup("pend2@example.com")
    ApplyClick.objects.filter(pk=click.pk).update(clicked_at=click.clicked_at - datetime.timedelta(hours=5))
    ApplyClick.objects.create(user=user, job=job, channel="external")
    c = APIClient()
    c.force_authenticate(user)
    assert len(c.get(PENDING).json()["data"]) == 1


def test_direct_apply_link_switch_off_refuses_confirm_and_pending():
    from apps.core.models import FeatureFlag

    user, job, click, c = _setup(email="switch@example.com")
    FeatureFlag.objects.update_or_create(key="direct_apply_link", defaults={"label": "x", "is_enabled": False})
    cache.clear()
    assert c.post(URL, {"host": HOST, "click_id": click.pk}, format="json").status_code == 403
    web = APIClient()
    web.force_authenticate(user)
    assert web.get("/api/v1/jobs/apply-clicks/pending/").status_code == 403
    FeatureFlag.objects.update_or_create(key="direct_apply_link", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    assert web.get("/api/v1/jobs/apply-clicks/pending/").status_code == 200
