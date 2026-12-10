"""FT-05 follow-up: on a platform-posted job the follow-up Yes, the extension confirm and the quick-apply record
make no JobApplication (employers read those as applicants) but still move the candidate's tracker card."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.employers.models import EmployerProfile, JobApplication, JobPosting
from apps.jobs.models import ApplyClick, TrackerCard
from apps.jobs.tests_apply_confirm import HOST, PATH, URL as CONFIRM_URL, _setup

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _make_platform(job):
    emp_user = User.objects.create_user(email=f"emp-{job.slug}@example.com", password="pw-12345-Ok", role="employer")
    emp = EmployerProfile.objects.create(user=emp_user, company=job.company, job_title="R", is_verified=True)
    JobPosting.objects.create(employer=emp, company=job.company, mirrored_job=job, title="t", description="d",
                              requirements="r", apply_url="https://careers.example.com/apply",
                              employment_type="full_time", experience_level="mid", remote_type="onsite",
                              location="Cairo", status="published")
    return emp


def _employer_count(emp):
    return JobApplication.objects.filter(job__employer_posting__employer=emp).count()


def _user_client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def test_followup_yes_on_platform_job_moves_card_makes_no_applicant():
    user, job, click, _ = _setup("pf1@example.com")
    emp = _make_platform(job)
    TrackerCard.objects.create(user=user, job=job, stage="opened")
    r = _user_client(user).post(f"/api/v1/jobs/{job.slug}/apply-followup/",
                                {"click_id": click.pk, "finished": True}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["application_recorded"] is False
    assert not JobApplication.objects.filter(user=user, job=job).exists()
    assert _employer_count(emp) == 0
    assert TrackerCard.objects.get(user=user, job=job).stage == "applied"
    assert ApplyClick.objects.get(pk=click.pk).outcome == "finished"


def test_followup_yes_creates_card_when_missing_and_never_moves_one_back():
    user, job, click, _ = _setup("pf2@example.com")
    _make_platform(job)
    c = _user_client(user)
    url = f"/api/v1/jobs/{job.slug}/apply-followup/"
    c.post(url, {"click_id": click.pk, "finished": True}, format="json")
    assert TrackerCard.objects.get(user=user, job=job).stage == "applied"
    TrackerCard.objects.filter(user=user, job=job).update(stage="interview")
    c.post(url, {"click_id": click.pk, "finished": True}, format="json")
    assert TrackerCard.objects.get(user=user, job=job).stage == "interview"


def test_extension_confirm_on_platform_job_moves_card_makes_no_applicant():
    user, job, click, c = _setup("pf3@example.com")
    emp = _make_platform(job)
    r = c.post(CONFIRM_URL, {"host": HOST, "path": PATH, "click_id": click.pk}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["confirmed"] is True and r.json()["data"]["application_recorded"] is False
    assert not JobApplication.objects.filter(job=job).exists() and _employer_count(emp) == 0
    assert TrackerCard.objects.get(user=user, job=job).stage == "applied"


def test_quick_apply_record_on_platform_job_makes_no_applicant_but_moves_card():
    user, job, click, _ = _setup("pf4@example.com")
    emp = _make_platform(job)
    r = _user_client(user).post(f"/api/v1/employer/quick-apply/{job.uuid}/record/", {}, format="json")
    assert r.status_code == 200, r.content
    assert not JobApplication.objects.filter(job=job).exists() and _employer_count(emp) == 0
    assert TrackerCard.objects.get(user=user, job=job).stage == "applied"
    body = r.json()
    assert body["message"] == "Marked as applied on your board."
    assert body["data"]["application_id"] is None and body["data"]["created"] is False
    from django.utils import translation

    with translation.override("ar"):  # the API has no language middleware; the catalogue entry must exist
        ar = _user_client(user).post(f"/api/v1/employer/quick-apply/{job.uuid}/record/", {}, format="json")
    assert ar.json()["message"] == "تم تسجيل التقديم في لوحتك."


def test_tracker_i_applied_on_platform_job_moves_card_makes_no_applicant():
    user, job, _click, _ = _setup("pf7@example.com")
    emp = _make_platform(job)
    card = TrackerCard.objects.create(user=user, job=job, stage="opened")
    r = _user_client(user).patch(f"/api/v1/jobs/tracker/{card.pk}/", {"stage": "applied"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["stage"] == "applied"
    assert not JobApplication.objects.filter(job=job).exists() and _employer_count(emp) == 0


def test_external_job_behaviour_unchanged():
    user, job, click, _ = _setup("pf5@example.com")
    r = _user_client(user).post(f"/api/v1/jobs/{job.slug}/apply-followup/",
                                {"click_id": click.pk, "finished": True}, format="json")
    assert r.json()["data"]["application_recorded"] is True
    assert JobApplication.objects.filter(user=user, job=job).count() == 1
    user2, job2, click2, c2 = _setup("pf6@example.com")
    r = c2.post(CONFIRM_URL, {"host": HOST, "path": PATH, "click_id": click2.pk}, format="json")
    assert r.json()["data"]["application_recorded"] is True
    assert JobApplication.objects.filter(user=user2, job=job2).count() == 1
