"""FT-05: the candidate's own application board."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employers.models import JobApplication
from apps.jobs.models import ApplyClick, Company, Job, TrackerCard

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/jobs/tracker/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _job(slug):
    company = Company.objects.get_or_create(name="Acme", slug="acme-trk")[0]
    return Job.objects.create(
        company=company, title=f"Role {slug}", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url=f"https://b.example/{slug}",
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )


def _client(email):
    user = User.objects.create_user(email=email, password="pw-12345-Ok")
    c = APIClient()
    c.force_authenticate(user)
    return user, c


def test_click_makes_opened_card_never_applied():
    user, c = _client("trk1@example.com")
    ApplyClick.objects.create(user=user, job=_job("trk-a"))
    r = c.get(URL)
    assert r.status_code == 200, r.content
    cards = r.json()["data"]["cards"]
    assert [x["stage"] for x in cards] == ["opened"]
    assert not JobApplication.objects.filter(user=user).exists()


def test_existing_application_puts_card_in_applied_and_sync_never_moves_back():
    user, c = _client("trk2@example.com")
    job = _job("trk-b")
    ApplyClick.objects.create(user=user, job=job)
    JobApplication.objects.create(user=user, job=job)
    assert c.get(URL).json()["data"]["cards"][0]["stage"] == "applied"
    TrackerCard.objects.filter(user=user).update(stage="interview")
    assert c.get(URL).json()["data"]["cards"][0]["stage"] == "interview"


def test_i_applied_records_application_once_and_notes_and_stage_patch():
    user, c = _client("trk3@example.com")
    job = _job("trk-c")
    ApplyClick.objects.create(user=user, job=job)
    card_id = c.get(URL).json()["data"]["cards"][0]["id"]
    r = c.patch(f"{URL}{card_id}/", {"stage": "applied", "notes": "Spoke to HR"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["stage"] == "applied" and r.json()["data"]["notes"] == "Spoke to HR"
    assert JobApplication.objects.filter(user=user, job=job).count() == 1
    c.patch(f"{URL}{card_id}/", {"stage": "interview"}, format="json")
    assert JobApplication.objects.filter(user=user, job=job).count() == 1


def test_bad_stage_rejected():
    user, c = _client("trk4@example.com")
    ApplyClick.objects.create(user=user, job=_job("trk-d"))
    card_id = c.get(URL).json()["data"]["cards"][0]["id"]
    assert c.patch(f"{URL}{card_id}/", {"stage": "hired"}, format="json").status_code == 400


def test_owner_only_idor_and_board_lists_only_own():
    owner, oc = _client("own@example.com")
    other, xc = _client("other@example.com")
    ApplyClick.objects.create(user=owner, job=_job("trk-e"))
    card_id = oc.get(URL).json()["data"]["cards"][0]["id"]
    assert xc.patch(f"{URL}{card_id}/", {"stage": "offer", "notes": "x"}, format="json").status_code == 404
    assert TrackerCard.objects.get(pk=card_id).stage == "opened"
    assert xc.get(URL).json()["data"]["cards"] == []
    assert APIClient().get(URL).status_code in (401, 403)


def test_reminder_creates_notification_once_and_resets_when_changed():
    from apps.jobs.tracker import send_due_reminders
    from apps.notifications.models import UserNotification

    user, c = _client("trk5@example.com")
    ApplyClick.objects.create(user=user, job=_job("trk-f"))
    card_id = c.get(URL).json()["data"]["cards"][0]["id"]
    past = (timezone.now() - datetime.timedelta(hours=1)).isoformat()
    assert c.patch(f"{URL}{card_id}/", {"reminder_at": past}, format="json").status_code == 200
    before = UserNotification.objects.filter(user=user).count()
    assert send_due_reminders() == 1
    assert send_due_reminders() == 0
    assert UserNotification.objects.filter(user=user).count() == before + 1
    c.patch(f"{URL}{card_id}/", {"reminder_at": past}, format="json")
    assert TrackerCard.objects.get(pk=card_id).reminder_sent_at is None


def test_future_reminder_not_sent():
    from apps.jobs.tracker import send_due_reminders

    user, c = _client("trk6@example.com")
    ApplyClick.objects.create(user=user, job=_job("trk-g"))
    card_id = c.get(URL).json()["data"]["cards"][0]["id"]
    future = (timezone.now() + datetime.timedelta(days=2)).isoformat()
    c.patch(f"{URL}{card_id}/", {"reminder_at": future}, format="json")
    assert send_due_reminders() == 0
