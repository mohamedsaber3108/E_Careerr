"""
End-to-end scraper integration test.

Tests the full pipeline: orchestrator → ATS fetch → pipeline stages → Job creation.
"""
import datetime
from unittest.mock import patch, MagicMock

from django.test import TestCase
from django.utils import timezone

from apps.jobs.models import Job, Company, Source
from apps.scraper.orchestrator import ScraperOrchestrator
from apps.verification.models import VerificationResult


class TestScraperIntegration(TestCase):
    """Integration test covering the scraper pipeline end-to-end."""

    def setUp(self):
        self.company = Company.objects.create(
            name="TestCorp",
            slug="testcorp",
            domain="testcorp.com",
        )
        self.source = Source.objects.create(
            name="TestCorp Greenhouse",
            slug="testcorp-greenhouse",
            url="https://boards.greenhouse.io/testcorp",
            ats_platform="greenhouse",
            is_active=True,
            schedule_cron="0 */6 * * *",
        )

    @patch("apps.scraper.orchestrator.greenhouse.fetch_greenhouse_jobs")
    @patch("apps.scraper.orchestrator.verify_url_live")
    def test_full_pipeline_creates_job(self, mock_verify_url, mock_fetch):
        """A valid scraped job flows through all stages and creates a Job record."""
        mock_fetch.return_value = [
            {
                "title": "Senior Backend Engineer",
                "description": "Build scalable APIs with Python and Django. "
                               "Bachelor's degree required. Health insurance. 401k.",
                "location": "San Francisco, CA",
                "remote_type": "hybrid",
                "employment_type": "full_time",
                "experience_level": "senior",
                "salary_min": 150000,
                "salary_max": 200000,
                "salary_currency": "USD",
                "direct_apply_url": "https://boards.greenhouse.io/testcorp/jobs/123",
                "ats_platform": "greenhouse",
                "ats_job_id": "gh-123",
                "company_slug": "testcorp",
                "raw_data": {"id": "gh-123"},
            }
        ]
        mock_verify_url.return_value = True

        orchestrator = ScraperOrchestrator()
        jobs, added = orchestrator.scrape_source(self.source)

        self.assertEqual(len(jobs), 1)
        self.assertEqual(added, 1)

        job = Job.objects.get(ats_job_id="gh-123", ats_platform="greenhouse")
        self.assertEqual(job.title, "Senior Backend Engineer")
        self.assertEqual(job.work_arrangement, "hybrid")
        self.assertEqual(job.company.slug, "testcorp")
        self.assertIsNotNone(job.legitimacy_score)

        # Verify a VerificationResult was created for this job
        vr = VerificationResult.objects.get(job=job)
        self.assertIn(vr.status, ["verified", "rejected", "pending"])
        self.assertGreaterEqual(vr.trust_score, 0.0)

    @patch("apps.scraper.orchestrator.greenhouse.fetch_greenhouse_jobs")
    def test_blocked_aggregator_url_rejected(self, mock_fetch):
        """Jobs with aggregator apply URLs are filtered out."""
        mock_fetch.return_value = [
            {
                "title": "Software Engineer",
                "description": "A job listing.",
                "location": "Remote",
                "direct_apply_url": "https://www.linkedin.com/jobs/view/12345",
                "ats_platform": "greenhouse",
                "ats_job_id": "gh-blocked",
                "company_slug": "testcorp",
            }
        ]

        orchestrator = ScraperOrchestrator()
        jobs, added = orchestrator.scrape_source(self.source)

        self.assertEqual(added, 0)
        self.assertFalse(Job.objects.filter(ats_job_id="gh-blocked").exists())

    @patch("apps.scraper.orchestrator.greenhouse.fetch_greenhouse_jobs")
    @patch("apps.scraper.orchestrator.verify_url_live")
    def test_duplicate_job_not_re_added(self, mock_verify_url, mock_fetch):
        """A job with the same ats_job_id + platform is not duplicated."""
        Job.objects.create(
            company=self.company,
            title="Existing Job",
            slug="existing-job-gh-dup",
            location="Remote",
            location_type="remote",
            industry="technology",
            experience_level="mid",
            description="Already exists",
            source_url="https://testcorp.com/jobs/1",
            posted_at=datetime.date.today(),
            ats_job_id="gh-dup",
            ats_platform="greenhouse",
        )

        mock_fetch.return_value = [
            {
                "title": "Existing Job",
                "description": "Already exists",
                "location": "Remote",
                "direct_apply_url": "https://boards.greenhouse.io/testcorp/jobs/dup",
                "ats_platform": "greenhouse",
                "ats_job_id": "gh-dup",
                "company_slug": "testcorp",
            }
        ]
        mock_verify_url.return_value = True

        orchestrator = ScraperOrchestrator()
        jobs, added = orchestrator.scrape_source(self.source)

        self.assertEqual(added, 0)
        self.assertEqual(Job.objects.filter(ats_job_id="gh-dup").count(), 1)

    @patch("apps.scraper.orchestrator.greenhouse.fetch_greenhouse_jobs")
    @patch("apps.scraper.orchestrator.verify_url_live")
    def test_junior_role_not_dropped_as_duplicate_of_senior(self, mock_verify_url, mock_fetch):
        """Spec 14 T1: a Junior role at the same company and place is a new job, not a duplicate."""
        desc = ("Build scalable APIs with Python and Django. Bachelor's degree required. "
                "Health insurance. Paid leave. Clear growth path for the team.")
        Job.objects.create(
            company=self.company, title="Senior Backend Engineer", slug="senior-be-existing",
            location="San Francisco, CA", location_type="hybrid", industry="technology",
            experience_level="senior", description=desc, source_url="https://testcorp.com/jobs/s",
            posted_at=datetime.date.today(), ats_job_id="gh-senior", ats_platform="greenhouse",
        )
        mock_fetch.return_value = [
            {
                "title": "Junior Backend Engineer", "description": desc,
                "location": "San Francisco, CA", "remote_type": "hybrid",
                "employment_type": "full_time", "experience_level": "junior",
                "direct_apply_url": "https://boards.greenhouse.io/testcorp/jobs/456",
                "ats_platform": "greenhouse", "ats_job_id": "gh-junior", "company_slug": "testcorp",
            },
            {
                # Same posting again from a source that leaves out the level: still a duplicate.
                "title": "Backend Engineer", "description": desc,
                "location": "San Francisco, CA", "remote_type": "hybrid",
                "employment_type": "full_time",
                "direct_apply_url": "https://testcorp.com/careers/backend",
                "ats_platform": "", "ats_job_id": "", "company_slug": "testcorp",
            },
        ]
        mock_verify_url.return_value = True

        jobs, added = ScraperOrchestrator().scrape_source(self.source)

        self.assertTrue(Job.objects.filter(ats_job_id="gh-junior").exists())
        self.assertEqual(Job.objects.filter(company=self.company, title__icontains="backend engineer").count(), 2)
        self.assertEqual(added, 1)

    def test_scrape_all_sources_method_exists(self):
        """The scrape_all_sources method exists and returns expected dict shape."""
        orchestrator = ScraperOrchestrator()
        with patch.object(orchestrator, "scrape_source", return_value=([], 0)):
            result = orchestrator.scrape_all_sources()

        self.assertIn("total_found", result)
        self.assertIn("total_added", result)

    @patch("apps.scraper.orchestrator.greenhouse.fetch_greenhouse_jobs")
    @patch("apps.scraper.orchestrator.verify_url_live")
    def test_max_jobs_per_run_caps_persisted_jobs(self, mock_verify_url, mock_fetch):
        """§4 source registry audit: Source.max_jobs_per_run bounds how many
        jobs a single run persists, even if the connector returned more."""
        mock_fetch.return_value = [
            {
                "title": f"Role {i}",
                "description": "A real job description that is long enough "
                               "to pass the legitimacy content-length check "
                               "comfortably for this test case here.",
                "location": "Remote",
                "direct_apply_url": f"https://boards.greenhouse.io/testcorp/jobs/{i}",
                "ats_platform": "greenhouse",
                "ats_job_id": f"gh-cap-{i}",
                "company_slug": "testcorp",
            }
            for i in range(5)
        ]
        mock_verify_url.return_value = True
        self.source.max_jobs_per_run = 2
        self.source.save(update_fields=["max_jobs_per_run"])

        orchestrator = ScraperOrchestrator()
        jobs, added = orchestrator.scrape_source(self.source)

        self.assertEqual(len(jobs), 5)  # fetch is uncapped
        self.assertEqual(added, 2)      # persistence is capped

    def test_rate_limit_override_takes_priority_over_platform_default(self):
        """A Source.rate_limit_override of 0 must block every request for
        that source regardless of the platform-wide RATE_LIMITS default."""
        orchestrator = ScraperOrchestrator()
        self.assertFalse(orchestrator.check_rate_limit("greenhouse", rate_limit_override=0))
        # Platform default (10/min) still allows requests when no override given.
        self.assertTrue(orchestrator.check_rate_limit("greenhouse"))
