"""Spec 06 task 6: apply-click tracking and the "Did you finish applying?" follow-up."""
import datetime
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employers.models import JobApplication
from apps.jobs import apply_tracking
from apps.jobs.models import ApplyClick, Company, Job
from apps.notifications.models import UserNotification

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture
def user():
    return User.objects.create_user(email="clicker@example.com", password="pw-12345-Ok")


@pytest.fixture
def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _job(slug="trk-1", verified=True):
    company = Company.objects.create(name="Acme", slug=f"acme-{slug}")
    return Job.objects.create(
        company=company, title="Backend Engineer", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://board.example/x",
        direct_apply_url="https://acme.example/careers/" + slug if verified else "",
        apply_url_verified=verified, posted_at=datetime.date.today(),
        quality_state="direct_verified" if verified else "needs_verification",
    )


def _apply(client, job, **body):
    return client.post(f"/api/v1/jobs/{job.slug}/apply/", body, format="json")


def test_signed_in_click_is_stored_and_followup_queued_after_two_hours(client, user):
    job = _job()
    with mock.patch("apps.jobs.tasks.send_apply_followup.apply_async") as queued:
        resp = _apply(client, job, channel="assisted")
    data = resp.json().get("data")
    click = ApplyClick.objects.get()
    assert (click.user, click.job, click.channel) == (user, job, "assisted")
    assert data["click_id"] == click.pk
    assert queued.call_args.kwargs["countdown"] == 7200
    # a second click inside two hours reuses the row and queues nothing more
    with mock.patch("apps.jobs.tasks.send_apply_followup.apply_async") as again:
        _apply(client, job)
    assert ApplyClick.objects.count() == 1 and again.call_count == 0


def test_visitor_click_is_not_stored_and_unverified_job_is_not_tracked(client):
    job = _job("trk-v")
    assert _apply(APIClient(), job).status_code == 200
    assert ApplyClick.objects.count() == 0
    unverified = _job("trk-u", verified=False)
    _apply(client, unverified)
    assert ApplyClick.objects.count() == 0


def test_followup_sends_one_notification_and_only_when_still_open(user):
    job = _job("trk-f")
    click = ApplyClick.objects.create(user=user, job=job)
    assert apply_tracking.send_followup(click.pk) is True
    note = UserNotification.objects.get(user=user)
    assert note.related_type == "apply_click" and f"followup={click.pk}" in note.related_url
    assert apply_tracking.send_followup(click.pk) is False  # once only
    assert UserNotification.objects.filter(user=user).count() == 1


def test_followup_skipped_when_already_applied_or_answered(user):
    job = _job("trk-s")
    JobApplication.objects.create(user=user, job=job)
    click = ApplyClick.objects.create(user=user, job=job)
    assert apply_tracking.send_followup(click.pk) is False
    job2 = _job("trk-s2")
    answered = ApplyClick.objects.create(user=user, job=job2, outcome="not_finished")
    assert apply_tracking.send_followup(answered.pk) is False
    assert UserNotification.objects.count() == 0


def test_answer_yes_records_the_application_once_and_no_does_not(client, user):
    job = _job("trk-a")
    click = ApplyClick.objects.create(user=user, job=job, channel="external")
    url = f"/api/v1/jobs/{job.slug}/apply-followup/"
    no = client.post(url, {"click_id": click.pk, "finished": False}, format="json").json()["data"]
    assert no["outcome"] == "not_finished" and JobApplication.objects.count() == 0
    yes = client.post(url, {"click_id": click.pk, "finished": True}, format="json").json()["data"]
    assert yes["application_recorded"] is True
    again = client.post(url, {"click_id": click.pk, "finished": True}, format="json").json()["data"]
    assert again["application_recorded"] is False
    assert JobApplication.objects.filter(user=user, job=job).count() == 1


def test_answer_is_private_and_validated(client, user):
    job = _job("trk-p")
    other = User.objects.create_user(email="other@example.com", password="pw-12345-Ok")
    theirs = ApplyClick.objects.create(user=other, job=job)
    url = f"/api/v1/jobs/{job.slug}/apply-followup/"
    assert client.post(url, {"click_id": theirs.pk, "finished": True}, format="json").status_code == 404
    assert JobApplication.objects.count() == 0 and ApplyClick.objects.get(pk=theirs.pk).outcome == ""
    assert client.post(url, {"finished": True}, format="json").status_code == 400
    assert APIClient().post(url, {"click_id": theirs.pk, "finished": True}, format="json").status_code in (401, 403)
