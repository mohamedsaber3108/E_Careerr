"""The journey fixtures seed cleanly, twice, and only with DEBUG on."""
import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

pytestmark = pytest.mark.django_db


def _run():
    out = io.StringIO()
    call_command("seed_e2e", stdout=out)
    return out.getvalue()


def test_the_seed_builds_the_three_journey_jobs():
    from apps.jobs.models import Job

    with override_settings(DEBUG=True):
        _run()
    verified = Job.objects.get(slug="e2e-verified-link-job")
    unverified = Job.objects.get(slug="e2e-unverified-link-job")
    native = Job.objects.get(slug="e2e-native-job")
    assert verified.can_apply_direct is True
    assert unverified.can_apply_direct is False
    assert native.offers_on_platform_apply is True and verified.offers_on_platform_apply is False


def test_the_seed_makes_a_verified_employer_and_a_staff_user_without_a_device():
    from django.contrib.auth import get_user_model

    from apps.accounts.models_mfa import StaffMFA

    with override_settings(DEBUG=True):
        _run()
    User = get_user_model()
    employer = User.objects.get(email="e2e-employer@example.test")
    assert employer.employer_profile.is_verified is True
    admin = User.objects.get(email="e2e-admin@example.test")
    assert admin.role == "admin" and not StaffMFA.objects.filter(user=admin).exists()
    assert employer.check_password("E2ETestPass!2345")


def test_the_seed_can_run_twice():
    from apps.employers.models import JobPosting
    from apps.jobs.models import Job

    with override_settings(DEBUG=True):
        _run()
        _run()
    assert Job.objects.filter(slug__startswith="e2e-").count() == 3
    assert JobPosting.objects.count() == 1


def test_the_seed_refuses_to_run_without_debug():
    with override_settings(DEBUG=False):
        with pytest.raises(CommandError):
            _run()


def test_the_e2e_settings_turn_staff_mfa_on_and_do_not_fail_closed_on_the_scanner():
    from pathlib import Path

    from django.conf import settings

    text = (Path(settings.BASE_DIR) / "config" / "settings" / "e2e.py").read_text()
    assert "ADMIN_MFA_REQUIRED = True" in text and "CLAMAV_FAIL_CLOSED = False" in text


def test_the_admin_approve_action_creates_the_job(rf):
    """Found while writing the fixtures: the action passed a field Job does not have and failed with FieldError."""
    from django.contrib import admin as dj_admin
    from django.contrib.auth import get_user_model

    from apps.employers.admin import JobPostingAdmin
    from apps.employers.models import EmployerProfile, JobPosting
    from apps.jobs.models import Company

    User = get_user_model()
    company = Company.objects.create(name="Approve Co", slug="approve-co", industry="technology", is_active=True,
                                     website="https://approve.example.com")
    user = User.objects.create_user(email="approve-emp@example.test", password=None, role="employer")
    profile = EmployerProfile.objects.create(user=user, company=company, job_title="HR", is_verified=True)
    posting = JobPosting.objects.create(employer=profile, company=company, title="To approve", description="d",
                                        requirements="r", apply_url="https://approve.example.com/a",
                                        status="pending_review", location="Cairo", employment_type="full_time",
                                        experience_level="mid", remote_type="onsite")
    staff = User.objects.create_user(email="approve-staff@example.test", password=None, role="admin")
    model_admin = JobPostingAdmin(JobPosting, dj_admin.site)
    model_admin.message_user = lambda *a, **k: None
    request = rf.post("/admin/")
    request.user = staff
    model_admin.approve_jobs(request, JobPosting.objects.filter(pk=posting.pk))
    posting.refresh_from_db()
    assert posting.status == "published" and posting.mirrored_job_id
