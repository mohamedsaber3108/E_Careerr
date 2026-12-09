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


def _due_card(email, slug, hours_ago=1):
    user, _ = _client(email)
    card = TrackerCard.objects.create(user=user, job=_job(slug), stage="opened",
                                      reminder_at=timezone.now() - datetime.timedelta(hours=hours_ago))
    return card


def test_failing_notification_is_retried_then_stops_after_three_attempts():
    from unittest import mock

    from apps.jobs.tracker import MAX_ATTEMPTS, send_due_reminders

    card = _due_card("fail1@example.com", "trk-h")
    with mock.patch("apps.notifications.service.create_and_deliver_notification", return_value=None) as n:
        for _ in range(MAX_ATTEMPTS):
            assert send_due_reminders() == 0
        assert send_due_reminders() == 0
        assert n.call_count == MAX_ATTEMPTS  # no fourth try
    card.refresh_from_db()
    assert card.reminder_attempts == MAX_ATTEMPTS and card.reminder_sent_at is not None


def test_raising_notification_does_not_stop_the_other_cards_and_is_counted():
    from unittest import mock

    from apps.jobs.tracker import send_due_reminders

    bad = _due_card("bad@example.com", "trk-i", hours_ago=5)
    good = _due_card("good@example.com", "trk-j", hours_ago=1)
    real = __import__("apps.notifications.service", fromlist=["x"]).create_and_deliver_notification

    def flaky(user, **kw):
        if user.pk == bad.user_id:
            raise RuntimeError("boom")
        return real(user, **kw)

    with mock.patch("apps.notifications.service.create_and_deliver_notification", side_effect=flaky):
        assert send_due_reminders() == 1
    bad.refresh_from_db()
    good.refresh_from_db()
    assert bad.reminder_attempts == 1 and bad.reminder_sent_at is None
    assert good.reminder_sent_at is not None


def test_oldest_reminders_go_first_and_a_claimed_card_is_not_sent_twice():
    from unittest import mock

    from apps.jobs.tracker import send_due_reminders

    old = _due_card("old@example.com", "trk-k", hours_ago=9)
    _due_card("new@example.com", "trk-l", hours_ago=1)
    seen = []
    real = __import__("apps.notifications.service", fromlist=["x"]).create_and_deliver_notification

    def spy(user, **kw):
        seen.append(user.pk)
        return real(user, **kw)

    with mock.patch("apps.notifications.service.create_and_deliver_notification", side_effect=spy):
        send_due_reminders()
    assert seen[0] == old.user_id
    # a second run that started from the same list finds every row claimed and sends nothing
    with mock.patch("apps.notifications.service.create_and_deliver_notification") as n:
        assert send_due_reminders() == 0
        n.assert_not_called()


def test_applied_on_a_platform_posted_job_makes_no_applicant_row():
    from apps.employers.models import EmployerProfile, JobPosting

    user, c = _client("native@example.com")
    job = _job("trk-m")
    emp_user = User.objects.create_user(email="emp-trk@example.com", password="pw-12345-Ok", role="employer")
    emp = EmployerProfile.objects.create(user=emp_user, company=job.company, job_title="R", is_verified=True)
    JobPosting.objects.create(employer=emp, company=job.company, mirrored_job=job, title="t", description="d",
                              requirements="r", apply_url="https://careers.example.com/apply",
                              employment_type="full_time", experience_level="mid", remote_type="onsite",
                              location="Cairo", status="published")
    ApplyClick.objects.create(user=user, job=job)
    card_id = c.get(URL).json()["data"]["cards"][0]["id"]
    assert c.patch(f"{URL}{card_id}/", {"stage": "applied"}, format="json").json()["data"]["stage"] == "applied"
    assert not JobApplication.objects.filter(user=user, job=job).exists()


def test_applied_rolls_back_the_application_when_the_card_save_fails():
    from unittest import mock

    user, c = _client("atomic@example.com")
    job = _job("trk-n")
    ApplyClick.objects.create(user=user, job=job)
    card_id = c.get(URL).json()["data"]["cards"][0]["id"]
    c.raise_request_exception = False
    with mock.patch.object(TrackerCard, "save", side_effect=RuntimeError("db down")):
        assert c.patch(f"{URL}{card_id}/", {"stage": "applied"}, format="json").status_code == 500
    assert not JobApplication.objects.filter(user=user, job=job).exists()
    assert TrackerCard.objects.get(pk=card_id).stage == "opened"


def test_switch_off_refuses_board_and_patch_and_back_on_works():
    from apps.core.models import FeatureFlag

    user, c = _client("flag@example.com")
    ApplyClick.objects.create(user=user, job=_job("trk-o"))
    card_id = c.get(URL).json()["data"]["cards"][0]["id"]
    FeatureFlag.objects.update_or_create(key="applications_tracker", defaults={"label": "x", "is_enabled": False})
    cache.clear()
    assert c.get(URL).status_code == 403
    assert c.patch(f"{URL}{card_id}/", {"notes": "x"}, format="json").status_code == 403
    FeatureFlag.objects.update_or_create(key="applications_tracker", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    assert c.get(URL).status_code == 200


def test_reminder_task_is_a_no_op_with_the_switch_off():
    from apps.core.models import FeatureFlag
    from apps.jobs.tracker import send_due_reminders

    card = _due_card("off@example.com", "trk-p")
    FeatureFlag.objects.update_or_create(key="applications_tracker", defaults={"label": "x", "is_enabled": False})
    cache.clear()
    assert send_due_reminders() == 0
    card.refresh_from_db()
    assert card.reminder_sent_at is None and card.reminder_attempts == 0
