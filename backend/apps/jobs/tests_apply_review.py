"""Apply review step: the click is recorded with the CV the user chose (spec 06 req 3.2)."""
import datetime

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.events.models import EventLog
from apps.jobs.models import ApplyClick, Company, Job
from apps.resume.models import Resume

pytestmark = pytest.mark.django_db
User = get_user_model()


def _job():
    company = Company.objects.create(name="Acme", slug="acme-rev")
    return Job.objects.create(
        company=company, title="Backend Engineer", slug="rev-1", location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://board.example/x",
        direct_apply_url="https://boards.greenhouse.io/acme/jobs/1", apply_url_verified=True,
        posted_at=datetime.date.today(), quality_state="direct_verified",
    )


def _client(email):
    user = User.objects.create_user(email=email, password="pw-12345-Ok")
    c = APIClient()
    c.force_authenticate(user)
    return user, c


def _event(click_id):
    return EventLog.objects.filter(event_type="job_applied", data__click_id=click_id).first()


def test_click_is_recorded_with_the_chosen_cv():
    job = _job()
    user, c = _client("rev1@example.com")
    cv = Resume.objects.create(user=user, title="Backend CV")
    r = c.post(f"/api/v1/jobs/{job.slug}/apply/", {"channel": "assisted", "cv_id": str(cv.uuid)}, format="json")
    assert r.status_code == 200, r.content
    data = r.json()["data"]
    assert data["cv_id"] == str(cv.uuid) and data["source_url"] == job.direct_apply_url
    click = ApplyClick.objects.get(pk=data["click_id"])
    assert click.user == user and click.channel == "assisted"
    assert _event(click.pk).data["cv_id"] == str(cv.uuid)


def test_another_users_cv_is_ignored():
    job = _job()
    other = User.objects.create_user(email="owner@example.com", password="pw-12345-Ok")
    foreign = Resume.objects.create(user=other, title="Not yours")
    _, c = _client("rev2@example.com")
    data = c.post(f"/api/v1/jobs/{job.slug}/apply/", {"channel": "assisted", "cv_id": str(foreign.uuid)},
                  format="json").json()["data"]
    assert data["cv_id"] is None
    assert _event(data["click_id"]).data["cv_id"] is None


@pytest.mark.parametrize("bad", ["not-a-uuid", 123, ""])
def test_bad_cv_id_never_breaks_apply(bad):
    job = _job()
    _, c = _client(f"rev-bad{abs(hash(str(bad)))}@example.com")
    r = c.post(f"/api/v1/jobs/{job.slug}/apply/", {"cv_id": bad}, format="json")
    assert r.status_code == 200 and r.json()["data"]["source_url"] == job.direct_apply_url


def test_visitor_keeps_the_plain_link_and_no_click():
    job = _job()
    r = APIClient().post(f"/api/v1/jobs/{job.slug}/apply/", {"cv_id": "x"}, format="json")
    data = r.json()["data"]
    assert r.status_code == 200 and data["source_url"] == job.direct_apply_url and "click_id" not in data
