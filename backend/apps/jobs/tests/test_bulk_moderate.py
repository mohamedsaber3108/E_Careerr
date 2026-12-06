"""P01: bulk approve/reject of jobs (permission, reason, step-up, one audit row per job, flag)."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.jobs.tests.test_public_list_lifecycle import _make_job

User = get_user_model()
URL = "/api/v1/admin-api/jobs/bulk-moderate/"
pytestmark = pytest.mark.django_db


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def admin():
    return User.objects.create_user(email="bulk-adm@example.test", password=None, role="admin")


@pytest.fixture
def jobs(company, source):
    return [_make_job(company, source, "pending_review", f"bulk-{i}", status="pending") for i in range(2)]


def test_approve_updates_jobs_and_writes_one_audit_row_each(admin, jobs):
    ids = [j.pk for j in jobs]
    r = _client(admin).post(URL, {"action": "approve", "job_ids": ids, "reason": "reviewed"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["updated"] == 2
    for j in jobs:
        j.refresh_from_db()
        assert (j.status, j.quality_state) == ("active", "active")
    rows = AuditEvent.objects.filter(action="job.bulk_approve")
    assert sorted(rows.values_list("target", flat=True)) == sorted(f"job:{i}" for i in ids)
    assert set(rows.values_list("reason", flat=True)) == {"reviewed"}


def test_reject_archives_and_hides(admin, jobs):
    r = _client(admin).post(URL, {"action": "reject", "job_ids": [jobs[0].pk], "reason": "spam"}, format="json")
    assert r.status_code == 200
    jobs[0].refresh_from_db()
    assert (jobs[0].status, jobs[0].quality_state) == ("archived", "rejected")


@pytest.mark.parametrize("body", [
    {"action": "delete", "job_ids": [1], "reason": "why"},
    {"action": "approve", "job_ids": [], "reason": "why"},
    {"action": "approve", "job_ids": ["1"], "reason": "why"},
    {"action": "approve", "job_ids": [1], "reason": " "},
])
def test_bad_input_is_refused(admin, body):
    assert _client(admin).post(URL, body, format="json").status_code == 400


def test_unknown_job_changes_nothing(admin, jobs):
    r = _client(admin).post(URL, {"action": "approve", "job_ids": [jobs[0].pk, 999999], "reason": "ok ok"}, format="json")
    assert r.status_code == 404
    jobs[0].refresh_from_db()
    assert jobs[0].quality_state == "pending_review"
    assert AuditEvent.objects.filter(action="job.bulk_approve").count() == 0


def test_role_without_jobs_moderate_refused(jobs):
    u = User.objects.create_user(email="bulk-fin@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="content_reviewer")
    r = _client(u).post(URL, {"action": "approve", "job_ids": [jobs[0].pk], "reason": "nope"}, format="json")
    assert r.status_code == 403


def test_candidate_refused(jobs):
    u = User.objects.create_user(email="bulk-c@example.test", password=None, role="jobseeker")
    assert _client(u).post(URL, {"action": "approve", "job_ids": [jobs[0].pk], "reason": "nope"}, format="json").status_code == 403


def test_kill_switch_off_refuses(admin, jobs):
    FeatureFlag.objects.update_or_create(key="bulk_job_moderation", defaults={"label": "x", "is_enabled": False})
    r = _client(admin).post(URL, {"action": "approve", "job_ids": [jobs[0].pk], "reason": "stop"}, format="json")
    assert r.status_code == 403
