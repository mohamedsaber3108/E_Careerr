"""P01: staff job edits and archives write an audit row with target job:<id> (console History tab)."""
import pytest

from apps.core.models import AuditEvent
from apps.jobs.tests.test_public_list_lifecycle import _make_job


@pytest.mark.django_db
def test_patch_and_archive_write_job_target_rows(admin_client, company, source):
    job = _make_job(company, source, "active", "audit-job", status="pending")
    r = admin_client.patch(f"/api/v1/jobs/{job.slug}/", {"status": "active"}, format="json")
    assert r.status_code == 200, r.content
    assert AuditEvent.objects.filter(action="job.update", target=f"job:{job.pk}").count() == 1
    assert admin_client.delete(f"/api/v1/jobs/{job.slug}/").status_code == 200
    row = AuditEvent.objects.get(action="job.archive")
    assert row.target == f"job:{job.pk}" and row.after == {"status": "archived"}
