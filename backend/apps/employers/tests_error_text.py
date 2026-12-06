"""Spec 04 task 2: employer endpoints must not return exception text to the client on an internal error."""
import datetime
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.jobs.models import Company, Job, Source

User = get_user_model()
pytestmark = pytest.mark.django_db

SECRET = "db password is hunter2 at /srv/internal/path"


@pytest.fixture
def job():
    company = Company.objects.create(name="Acme", slug="acme-err", industry="technology", is_active=True)
    source = Source.objects.create(name="Direct", slug="direct-err", url="https://example.com")
    return Job.objects.create(
        title="Engineer", slug="engineer-err", company=company, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", source_url="https://example.com/1", source=source,
        status="active", posted_at=datetime.date(2026, 1, 1),
    )


@pytest.fixture
def client():
    user = User.objects.create_user(email="seeker-err@test.com", password="pw12345x")
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def test_quick_apply_prepare_hides_exception_text(client, job):
    with mock.patch("apps.employers.quick_apply_service.quick_apply_service.prepare_application",
                    side_effect=RuntimeError(SECRET)):
        resp = client.post(f"/api/v1/employer/quick-apply/{job.uuid}/prepare/")
    assert resp.status_code == 500
    assert SECRET not in resp.content.decode()
    assert resp.json()["success"] is False


def test_quick_apply_record_hides_exception_text(client, job):
    with mock.patch("apps.employers.quick_apply_service.quick_apply_service.record_application",
                    side_effect=RuntimeError(SECRET)):
        resp = client.post(f"/api/v1/employer/quick-apply/{job.uuid}/record/")
    assert resp.status_code == 500
    assert SECRET not in resp.content.decode()


def test_insider_connections_hides_exception_text(job):
    employer = User.objects.create_user(email="emp-err@test.com", password="pw12345x", role="employer")
    from apps.employers.models import EmployerProfile

    EmployerProfile.objects.create(user=employer, company=job.company, job_title="HR")
    c = APIClient()
    c.force_authenticate(user=employer)
    with mock.patch("apps.employers.connections_service.connections_service.find_connections",
                    side_effect=RuntimeError(SECRET)):
        resp = c.get(f"/api/v1/employer/connections/{job.company_id}/")
    assert resp.status_code == 500
    assert SECRET not in resp.content.decode()


def test_quick_apply_finds_the_job_by_its_public_uuid(client, job):
    resp = client.post(f"/api/v1/employer/quick-apply/{job.uuid}/record/")
    assert resp.status_code == 200, resp.content
    assert resp.json()["data"]["created"] is True
