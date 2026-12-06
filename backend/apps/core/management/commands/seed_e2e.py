"""
Fixtures for the browser journey specs (frontend/e2e/journey-*.spec.ts). Safe to run again.

Creates: a verified employer with a company, a staff account with no authenticator device, and three jobs:
  e2e-verified-link-job    a verified employer link (Apply opens the employer page)
  e2e-unverified-link-job  an unverified link (no Apply button)
  e2e-native-job           posted on E-Career by the employer, published (Quick Apply)
It refuses to run unless DEBUG is on, so it can never seed a production database.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

PASSWORD = "E2ETestPass!2345"
EMPLOYER_EMAIL = "e2e-employer@example.test"
ADMIN_EMAIL = "e2e-admin@example.test"
COMPANY_SITE = "https://e2e-employer.example.com"


class Command(BaseCommand):
    help = "Create the fixed accounts and jobs the browser journey specs use (DEBUG only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_e2e only runs with DEBUG on (the e2e settings).")
        from apps.employers.models import EmployerProfile, EmployerTeamMember, JobPosting
        from apps.jobs.models import Company, Job, Source

        User = get_user_model()
        now = timezone.now()

        company, _ = Company.objects.update_or_create(
            slug="e2e-employer-co",
            defaults={"name": "E2E Employer Co", "industry": "technology", "website": COMPANY_SITE,
                      "domain": "e2e-employer.example.com", "is_active": True},
        )
        employer, created = User.objects.get_or_create(
            email=EMPLOYER_EMAIL, defaults={"first_name": "E2E", "last_name": "Employer", "role": "employer"})
        if created or not employer.has_usable_password():
            employer.set_password(PASSWORD)
        employer.role = "employer"
        employer.save()
        profile, _ = EmployerProfile.objects.update_or_create(
            user=employer, defaults={"company": company, "job_title": "Hiring lead", "is_verified": True,
                                     "verified_at": now})
        EmployerTeamMember.objects.update_or_create(
            user=employer, company=company, defaults={"role": "owner", "is_active": True, "accepted_at": now})

        admin, created = User.objects.get_or_create(
            email=ADMIN_EMAIL, defaults={"first_name": "E2E", "last_name": "Admin", "role": "admin"})
        if created or not admin.has_usable_password():
            admin.set_password(PASSWORD)
        admin.role = "admin"
        admin.is_staff = True
        admin.save()

        source, _ = Source.objects.get_or_create(slug="e2e-source", defaults={
            "name": "E2E Source", "url": "https://e2e-source.example.com", "type": "manual"})
        base = {"company": company, "source": source, "location": "Cairo", "location_type": "onsite",
                "experience_level": "mid", "employment_type": "full_time", "status": "active",
                "description": "A job created for the browser journey specs.", "posted_at": now.date(),
                "deadline": (now + timedelta(days=90)).date(), "legitimacy_score": 1.0}

        Job.objects.update_or_create(slug="e2e-verified-link-job", defaults={
            **base, "title": "E2E Verified Link Job", "source_url": "https://e2e-source.example.com/1",
            "direct_apply_url": f"{COMPANY_SITE}/apply/verified", "apply_url_verified": True,
            "apply_url_checked_at": now, "quality_state": "direct_verified"})
        Job.objects.update_or_create(slug="e2e-unverified-link-job", defaults={
            **base, "title": "E2E Unverified Link Job", "source_url": "https://e2e-source.example.com/2",
            "direct_apply_url": f"{COMPANY_SITE}/apply/unverified", "apply_url_verified": False,
            "quality_state": "needs_verification"})
        native, _ = Job.objects.update_or_create(slug="e2e-native-job", defaults={
            **base, "title": "E2E Native Job", "source_url": f"{COMPANY_SITE}/apply/native",
            "direct_apply_url": f"{COMPANY_SITE}/apply/native", "apply_url_verified": True,
            "apply_url_checked_at": now, "quality_state": "direct_verified", "source_type": "employer_posted"})
        posting = JobPosting.objects.filter(mirrored_job=native).first()
        fields = {"employer": profile, "company": company, "title": "E2E Native Job",
                  "description": "Posted on E-Career for the journey specs.", "requirements": "None.",
                  "apply_url": f"{COMPANY_SITE}/apply/native", "apply_url_verified": True,
                  "apply_url_checked_at": now, "employment_type": "full_time", "experience_level": "mid",
                  "remote_type": "onsite", "location": "Cairo", "status": "published", "published_at": now,
                  "mirrored_job": native}
        if posting is None:
            JobPosting.objects.create(**fields)
        else:
            for key, value in fields.items():
                setattr(posting, key, value)
            posting.save()

        self.stdout.write(self.style.SUCCESS(
            f"Seeded e2e fixtures. Employer {EMPLOYER_EMAIL}, staff {ADMIN_EMAIL}, password {PASSWORD}."))
