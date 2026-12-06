"""Identity conflict 'link' moves the alias company's jobs and tenants; 'unlink' restores them."""
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.jobs.models import Company, CompanyAlias, CompanyIdentityConflict, CompanyResolutionIdentity, Job

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def admin():
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})
    return User.objects.create_user(email="adm-ul@example.test", password=None, role="admin")


def _job(company, n):
    return Job.objects.create(
        title=f"Job {n}", slug=f"job-{n}", company=company, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", description="d", source_url="https://x.example.com",
        posted_at=date.today(), ats_job_id=f"i{n}", ats_platform="lever")


@pytest.fixture
def setup():
    a = Company.objects.create(name="Acme", slug="acme", domain="acme.com")
    b = Company.objects.create(name="Acme Egypt", slug="acme-egypt", domain="acme.eg")
    c = Company.objects.create(name="Other", slug="other")
    mine, theirs, unrelated = _job(a, 1), _job(b, 2), _job(c, 3)
    ident = CompanyResolutionIdentity.objects.create(company=b, platform="lever", tenant_slug="acme-eg")
    conflict = CompanyIdentityConflict.objects.create(platform="lever", tenant_slug="acme-eg", company=a,
                                                      other_company=b, reason="domain_vs_name")
    return a, b, mine, theirs, unrelated, ident, conflict


def _post(admin, conflict, action, reason="r"):
    return _client(admin).post(BASE + f"identity/conflicts/{conflict.uuid}/resolve/",
                               {"action": action, "reason": reason}, format="json")


def test_link_moves_jobs_and_tenants_and_audits_ids(admin, setup):
    a, b, mine, theirs, unrelated, ident, conflict = setup
    r = _post(admin, conflict, "link")
    assert r.status_code == 200
    for j in (mine, theirs, unrelated):
        j.refresh_from_db()
    ident.refresh_from_db()
    assert theirs.company == a and mine.company == a and unrelated.company.slug == "other"
    assert ident.company == a
    ev = AuditEvent.objects.get(action="sources.identity_link")
    after = ev.after if hasattr(ev, "after") else None
    assert str(theirs.pk) in str(after) and str(b.uuid) in str(after)
    assert Company.objects.filter(pk=b.pk).exists()  # nothing deleted


def test_unlink_restores_everything(admin, setup):
    a, b, mine, theirs, unrelated, ident, conflict = setup
    _post(admin, conflict, "link")
    assert CompanyAlias.objects.filter(company=a).count() == 2
    r = _post(admin, conflict, "unlink", "mistake")
    assert r.status_code == 200 and r.json()["data"]["status"] == "open"
    theirs.refresh_from_db()
    mine.refresh_from_db()
    ident.refresh_from_db()
    assert theirs.company == b and mine.company == a and ident.company == b
    assert CompanyAlias.objects.count() == 0
    conflict.refresh_from_db()
    assert "link" not in conflict.evidence
    assert AuditEvent.objects.filter(action="sources.identity_unlink").exists()


def test_unlink_leaves_jobs_moved_again_since(admin, setup):
    a, b, mine, theirs, unrelated, ident, conflict = setup
    _post(admin, conflict, "link")
    Job.objects.filter(pk=theirs.pk).update(company=unrelated.company)  # an admin moved it elsewhere meanwhile
    _post(admin, conflict, "unlink")
    theirs.refresh_from_db()
    assert theirs.company.slug == "other"


def test_unlink_needs_a_linked_conflict_and_link_can_run_once(admin, setup):
    conflict = setup[-1]
    assert _post(admin, conflict, "unlink").status_code == 409  # still open
    assert _post(admin, conflict, "link").status_code == 200
    assert _post(admin, conflict, "link").status_code == 409


def test_flag_off_refuses_and_changes_nothing(setup):
    a, b, mine, theirs, unrelated, ident, conflict = setup
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": False})
    adm = User.objects.create_user(email="adm-off@example.test", password=None, role="admin")
    assert _post(adm, conflict, "link").status_code == 403
    theirs.refresh_from_db()
    assert theirs.company == b
