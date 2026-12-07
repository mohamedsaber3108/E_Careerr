"""Private uploads live outside MEDIA_ROOT; old public-path files still open; the plan command only reads."""
import io
import os
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core.storage import PRIVATE_PREFIXES, PrivateRoutingStorage, is_private_name

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _roots(tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private_media")
    return tmp_path


def _tree(root):
    return sorted(str(p.relative_to(root)) for p in Path(root).rglob("*") if p.is_file()) if Path(root).exists() else []


def storages_default():
    from django.core.files.storage import storages

    return storages["default"]


def test_default_storage_is_the_routing_storage(settings):
    from django.core.files.storage import default_storage

    assert isinstance(storages_default(), PrivateRoutingStorage)
    assert default_storage.path("cvs/x.pdf").startswith(str(settings.PRIVATE_MEDIA_ROOT)) is False  # nothing there yet: reads fall back to the public path
    assert settings.PRIVATE_MEDIA_ROOT != settings.MEDIA_ROOT
    assert not os.path.realpath(settings.PRIVATE_MEDIA_ROOT).startswith(os.path.realpath(settings.MEDIA_ROOT) + os.sep)


def test_the_default_private_root_is_outside_the_media_root():
    from config.settings import base

    assert Path(base.PRIVATE_MEDIA_ROOT).name == "private_media"
    assert not Path(base.PRIVATE_MEDIA_ROOT).is_relative_to(Path(base.MEDIA_ROOT))


@pytest.mark.parametrize("name,private", [
    ("cvs/2026/12/a.pdf", True), ("application_cvs/2026/12/a.pdf", True),
    ("company_claim_documents/a.pdf", True), ("student_evidence/u/a.pdf", True),
    ("avatars/x/a.png", False), ("media/x/a.png", False), ("company_logos/a.png", False),
])
def test_prefix_routing(name, private):
    assert is_private_name(name) is private


def test_new_cv_uploads_go_to_the_private_folder(_roots):
    from apps.employers.models import JobApplication
    from tests.factories import JobFactory

    user = User.objects.create_user(email="p11-priv@example.test", password=None, role="jobseeker")
    app = JobApplication.objects.create(user=user, job=JobFactory())
    app.cv_snapshot.save("cv.pdf", ContentFile(b"%PDF-1.4 new"))
    assert app.cv_snapshot.name.startswith("application_cvs/")
    assert _tree(_roots / "private_media") and not _tree(_roots / "media")
    assert app.cv_snapshot.read() == b"%PDF-1.4 new"


def test_avatars_and_media_stay_in_the_public_folder(_roots):
    from django.core.files.storage import default_storage

    default_storage.save("avatars/x/a.png", ContentFile(b"png"))
    assert _tree(_roots / "media") == ["avatars/x/a.png"] and not _tree(_roots / "private_media")


def test_every_private_field_upload_path_is_routed():
    from apps.career.models import CareerProfile
    from apps.employers.models import JobApplication
    from apps.jobs.models import CompanyClaim
    from apps.users.models import UserProfile

    for field in (CareerProfile._meta.get_field("cv_file"), UserProfile._meta.get_field("cv_file"),
                  JobApplication._meta.get_field("cv_snapshot"), CompanyClaim._meta.get_field("document")):
        assert isinstance(field.upload_to, str) and field.upload_to.startswith(PRIVATE_PREFIXES), field


def test_the_private_storage_test_from_the_audit_now_holds():
    """Replaces the xfail in tests_upload_hardening.py: the storage that the fields use is not under MEDIA_ROOT."""
    from django.conf import settings

    from apps.core.storage import private_storage

    assert not os.path.realpath(private_storage().location).startswith(os.path.realpath(settings.MEDIA_ROOT))


# ── downloads read through the field storage: old public files and new private ones ──

@pytest.fixture
def setup(_roots):
    from apps.employers.models import EmployerProfile, EmployerTeamMember, JobApplication, JobPosting
    from apps.jobs.models import Company
    from tests.factories import JobFactory

    company = Company.objects.create(name="Priv Co", slug="priv-co", industry="technology", is_active=True,
                                     website="https://priv.example.com")
    owner = User.objects.create_user(email="priv-owner@example.test", password=None, role="employer")
    profile = EmployerProfile.objects.create(user=owner, company=company, job_title="HR", is_verified=True)
    EmployerTeamMember.objects.create(user=owner, company=company, role="owner", accepted_at="2026-01-01T00:00:00Z")
    job = JobFactory(company=company)
    JobPosting.objects.create(employer=profile, company=company, title="P", description="d", requirements="r",
                              apply_url="https://priv.example.com/a", status="draft", location="Cairo",
                              mirrored_job=job)
    client = APIClient()
    client.force_authenticate(owner)
    applicant = User.objects.create_user(email="priv-app@example.test", password=None, role="jobseeker")
    return client, job, applicant, JobApplication, _roots


def test_employer_downloads_a_new_private_cv(setup):
    client, job, applicant, JobApplication, _roots = setup
    app = JobApplication.objects.create(user=applicant, job=job)
    app.cv_snapshot.save("cv.pdf", ContentFile(b"%PDF-1.4 PRIVATE-BYTES"))
    r = client.get(f"/api/v1/employer/applications/{app.pk}/cv/")
    assert r.status_code == 200 and b"PRIVATE-BYTES" in b"".join(r.streaming_content)


def test_employer_downloads_an_old_cv_that_is_still_under_the_public_path(setup):
    client, job, applicant, JobApplication, _roots = setup
    old = _roots / "media" / "application_cvs" / "2025" / "01" / "old.pdf"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"%PDF-1.4 OLD-PUBLIC-BYTES")
    app = JobApplication.objects.create(user=applicant, job=job)
    JobApplication.objects.filter(pk=app.pk).update(cv_snapshot="application_cvs/2025/01/old.pdf")
    r = client.get(f"/api/v1/employer/applications/{app.pk}/cv/")
    assert r.status_code == 200 and b"OLD-PUBLIC-BYTES" in b"".join(r.streaming_content)


def test_an_old_public_file_is_not_overwritten_or_hidden_by_a_new_upload_with_the_same_name(setup):
    client, job, applicant, JobApplication, _roots = setup
    old = _roots / "media" / "application_cvs" / "2025" / "01" / "same.pdf"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"OLD")
    app = JobApplication.objects.create(user=applicant, job=job)
    app.cv_snapshot.save("same.pdf", ContentFile(b"NEW"))
    assert old.read_bytes() == b"OLD"
    assert app.cv_snapshot.read() == b"NEW"


# ── the dry-run command ──────────────────────────────────────────────────────

def test_private_media_plan_counts_old_public_files_and_changes_nothing(setup):
    client, job, applicant, JobApplication, _roots = setup
    old = _roots / "media" / "application_cvs" / "2025" / "01" / "old.pdf"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"%PDF-1.4 old")
    a1 = JobApplication.objects.create(user=applicant, job=job)
    JobApplication.objects.filter(pk=a1.pk).update(cv_snapshot="application_cvs/2025/01/old.pdf")
    other = User.objects.create_user(email="priv-app2@example.test", password=None, role="jobseeker")
    a2 = JobApplication.objects.create(user=other, job=job)
    a2.cv_snapshot.save("new.pdf", ContentFile(b"%PDF-1.4 new"))
    before = (_tree(_roots / "media"), _tree(_roots / "private_media"))

    out = io.StringIO()
    call_command("private_media_plan", stdout=out)
    text = out.getvalue()

    assert "cv snapshot (application): 1 files" in text      # only the old public one is counted
    assert "would move" in text and "old.pdf" in text
    assert "DRY RUN ONLY" in text and "Total to move: 1" in text
    assert (_tree(_roots / "media"), _tree(_roots / "private_media")) == before


def test_private_media_plan_has_no_apply_option():
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("private_media_plan", "--apply")
