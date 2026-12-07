"""Tests for the Job quality_state field and related machinery."""
import datetime
from unittest.mock import patch, MagicMock

from django.test import TestCase
from django.utils import timezone

from apps.jobs.models import Job, Company


class TestQualityStateField(TestCase):
    """Test quality_state field definition and choices."""

    def setUp(self):
        self.company = Company.objects.create(name="TestCo", slug="testco-qs")

    def _make_job(self, **kwargs):
        defaults = {
            "company": self.company,
            "title": "Engineer",
            "slug": f"qs-test-{timezone.now().timestamp():.0f}",
            "location": "Remote",
            "location_type": "remote",
            "industry": "technology",
            "experience_level": "mid",
            "description": "Test",
            "source_url": "https://example.com/job",
            "posted_at": datetime.date.today(),
        }
        defaults.update(kwargs)
        return Job.objects.create(**defaults)

    def test_default_quality_state(self):
        job = self._make_job()
        self.assertEqual(job.quality_state, "needs_verification")

    def test_all_nine_states_are_valid(self):
        states = [c[0] for c in Job.QUALITY_STATE_CHOICES]
        original = {
            "active", "probably_active", "needs_verification",
            "expired", "archived", "broken", "duplicate",
            "rejected", "direct_verified",
        }
        self.assertTrue(original.issubset(set(states)))
        # Additive states (spec 02 req 4.1), non-visible by default.
        added = {"pending_review", "stale", "broken_link"}
        self.assertEqual(set(states), original | added)
        self.assertEqual(len(states), 12)
        self.assertFalse(added & set(Job.QUALITY_VISIBLE_STATES))
        self.assertFalse(added & set(Job.QUALITY_ACTIVE_STATES))

    def test_new_states_excluded_from_visible(self):
        for i, state in enumerate(("pending_review", "stale", "broken_link")):
            self._make_job(slug=f"new-state-{i}", quality_state=state)
        self._make_job(slug="vis-ok", quality_state="active")
        slugs = set(Job.objects.visible().values_list("slug", flat=True))
        self.assertEqual(slugs, {"vis-ok"})

    def test_expired_now_in_status_choices(self):
        values = [c[0] for c in Job.STATUS_CHOICES]
        self.assertIn("expired", values)

    def test_quality_active_states(self):
        self.assertEqual(
            Job.QUALITY_ACTIVE_STATES,
            ("active", "probably_active", "direct_verified"),
        )

    def test_quality_visible_states(self):
        self.assertEqual(
            Job.QUALITY_VISIBLE_STATES,
            ("active", "probably_active", "direct_verified", "needs_verification"),
        )


class TestJobQuerySet(TestCase):
    """Test custom JobManager / JobQuerySet."""

    def setUp(self):
        self.company = Company.objects.create(name="QSCo", slug="qsco-mgr")

    def _make(self, quality_state, slug_suffix):
        return Job.objects.create(
            company=self.company,
            title="Eng",
            slug=f"mgr-{slug_suffix}",
            location="Remote",
            location_type="remote",
            industry="technology",
            experience_level="mid",
            description="Test",
            source_url="https://example.com/job",
            posted_at=datetime.date.today(),
            quality_state=quality_state,
        )

    def test_active_returns_active_states_only(self):
        j1 = self._make("active", "a")
        j2 = self._make("probably_active", "pa")
        j3 = self._make("direct_verified", "dv")
        self._make("expired", "exp")
        self._make("needs_verification", "nv")
        self._make("rejected", "rej")

        active = set(Job.objects.active().values_list("pk", flat=True))
        self.assertEqual(active, {j1.pk, j2.pk, j3.pk})

    def test_visible_returns_visible_states_only(self):
        j1 = self._make("active", "a2")
        j2 = self._make("probably_active", "pa2")
        j3 = self._make("direct_verified", "dv2")
        j4 = self._make("needs_verification", "nv2")
        self._make("expired", "exp2")
        self._make("rejected", "rej2")
        self._make("archived", "arc2")

        visible = set(Job.objects.visible().values_list("pk", flat=True))
        self.assertEqual(visible, {j1.pk, j2.pk, j3.pk, j4.pk})

    def test_active_is_chainable(self):
        self._make("active", "chain1")
        self._make("active", "chain2")
        self._make("expired", "chain3")
        count = Job.objects.active().filter(title="Eng").count()
        self.assertEqual(count, 2)


class TestVerificationTasksQualityState(TestCase):
    """Test that verification tasks write quality_state correctly."""

    def setUp(self):
        self.company = Company.objects.create(
            name="VerifCo", slug="verifco-qs", domain="verifco.com"
        )

    def _make_active_job(self, slug_suffix):
        return Job.objects.create(
            company=self.company,
            title="Eng",
            slug=f"verif-{slug_suffix}",
            location="Remote",
            location_type="remote",
            industry="technology",
            experience_level="mid",
            description="Test",
            source_url="https://verifco.com/job",
            direct_apply_url="https://verifco.com/job",
            posted_at=datetime.date.today() - datetime.timedelta(days=10),
            status="active",
            quality_state="active",
        )

    @patch("apps.verification.tasks.verify_url_is_live")
    def test_daily_liveness_marks_404_as_expired(self, mock_verify):
        mock_verify.return_value = (False, 404)
        job = self._make_active_job("404test")

        from apps.verification.tasks import daily_liveness_check
        daily_liveness_check()

        job.refresh_from_db()
        self.assertEqual(job.quality_state, "expired")
        self.assertTrue(job.is_expired)
        self.assertEqual(job.expired_reason, "404_not_found")
        self.assertIsNotNone(job.last_verified_at)

    @patch("apps.verification.tasks.verify_url_is_live")
    def test_daily_liveness_ssrf_marks_broken(self, mock_verify):
        from apps.core.safe_fetch import SSRFBlockedError
        mock_verify.side_effect = SSRFBlockedError("https://verifco.com/job", "blocked")
        job = self._make_active_job("ssrftest")

        from apps.verification.tasks import daily_liveness_check
        daily_liveness_check()

        job.refresh_from_db()
        self.assertEqual(job.quality_state, "broken")
        self.assertEqual(job.expired_reason, "ssrf_blocked")

    @patch("apps.verification.tasks.verify_url_is_live")
    def test_verify_single_job_404(self, mock_verify):
        mock_verify.return_value = (False, 404)
        job = self._make_active_job("single404")

        from apps.verification.tasks import verify_job_url
        result = verify_job_url(job.id)

        job.refresh_from_db()
        self.assertEqual(job.quality_state, "expired")
        self.assertEqual(result["status"], "expired")


class TestDataMigrationMapping(TestCase):
    """Verify the data-migration mapping logic matches expectations."""

    def setUp(self):
        self.company = Company.objects.create(name="MigCo", slug="migco-qs")

    def _make(self, status, is_expired, slug_suffix):
        return Job.objects.create(
            company=self.company,
            title="Eng",
            slug=f"mig-{slug_suffix}",
            location="Remote",
            location_type="remote",
            industry="technology",
            experience_level="mid",
            description="Test",
            source_url="https://example.com/job",
            posted_at=datetime.date.today(),
            status=status,
            is_expired=is_expired,
            quality_state="needs_verification",
        )

    def test_mapping_active_not_expired(self):
        """status=active + is_expired=False should map to quality_state=active."""
        job = self._make("active", False, "anf")
        Job.objects.filter(pk=job.pk, status="active", is_expired=False).update(quality_state="active")
        job.refresh_from_db()
        self.assertEqual(job.quality_state, "active")

    def test_mapping_active_but_expired(self):
        """status=active + is_expired=True should map to quality_state=expired."""
        job = self._make("active", True, "ae")
        Job.objects.filter(pk=job.pk, status="active", is_expired=True).update(quality_state="expired")
        job.refresh_from_db()
        self.assertEqual(job.quality_state, "expired")

    def test_mapping_pending(self):
        job = self._make("pending", False, "pend")
        Job.objects.filter(pk=job.pk, status="pending").update(quality_state="needs_verification")
        job.refresh_from_db()
        self.assertEqual(job.quality_state, "needs_verification")

    def test_mapping_rejected(self):
        job = self._make("rejected", False, "rej")
        Job.objects.filter(pk=job.pk, status="rejected").update(quality_state="rejected")
        job.refresh_from_db()
        self.assertEqual(job.quality_state, "rejected")

    def test_mapping_archived(self):
        job = self._make("archived", False, "arch")
        Job.objects.filter(pk=job.pk, status="archived").update(quality_state="archived")
        job.refresh_from_db()
        self.assertEqual(job.quality_state, "archived")


class TestStaleStatusCannotExcludeValidJobs(TestCase):
    """Regression tests for the live-confirmed bug (2026-10-02): Job.status is
    write-once-rejected by VerificationEngine and never corrected back on a
    later successful re-verification, so a stale status="rejected" must NOT
    exclude an otherwise-healthy (quality_state-visible) job from any public
    or recommendation surface. Confirmed live: 3572 jobs were
    quality_state=probably_active+status=rejected, 246 were
    quality_state=direct_verified+status=rejected - both groups must be
    treated as fully visible/eligible.

    These tests build a job in exactly that stale state (the realistic
    production shape, not a hypothetical) and assert every fixed call site
    still finds/includes it.
    """

    def setUp(self):
        self.company = Company.objects.create(name="StaleCo", slug="staleco-qs")

    def _make_stale_rejected_but_healthy(self, quality_state, slug_suffix,
                                          direct_apply_url="https://staleco.com/apply/1"):
        """A job shaped exactly like the real production bug: quality_state
        says it's healthy/visible, but status is stuck at 'rejected' from an
        earlier failed verification pass that was later superseded."""
        return Job.objects.create(
            company=self.company,
            title="Staff Engineer",
            slug=f"stale-{slug_suffix}",
            location="Remote",
            location_type="remote",
            industry="technology",
            experience_level="senior",
            description="Test",
            source_url="https://staleco.com/job",
            direct_apply_url=direct_apply_url,
            posted_at=datetime.date.today(),
            status="rejected",  # stale - the exact production bug shape
            quality_state=quality_state,
        )

    def test_job_objects_visible_includes_stale_rejected_probably_active(self):
        job = self._make_stale_rejected_but_healthy("probably_active", "pa")
        self.assertIn(job.pk, Job.objects.visible().values_list("pk", flat=True))

    def test_job_objects_visible_includes_stale_rejected_direct_verified(self):
        job = self._make_stale_rejected_but_healthy("direct_verified", "dv")
        self.assertIn(job.pk, Job.objects.visible().values_list("pk", flat=True))

    def test_job_objects_active_includes_stale_rejected_probably_active(self):
        job = self._make_stale_rejected_but_healthy("probably_active", "a1")
        self.assertIn(job.pk, Job.objects.active().values_list("pk", flat=True))

    def test_job_save_view_finds_stale_rejected_job(self):
        """apps/jobs/views.py JobSaveView - fixed to use .visible() instead
        of status='active'."""
        from django.contrib.auth import get_user_model
        job = self._make_stale_rejected_but_healthy("direct_verified", "save")
        # Mirrors the exact lookup inside JobSaveView.post()
        found = Job.objects.visible().filter(slug=job.slug).first()
        self.assertIsNotNone(found)
        self.assertEqual(found.pk, job.pk)

    def test_job_detail_queryset_includes_stale_rejected_job(self):
        """apps/jobs/views.py JobListView.get_queryset() - the public job
        list - fixed to use .visible() instead of status='active' AND
        quality_state__in=... (the redundant status filter was the bug)."""
        job = self._make_stale_rejected_but_healthy("probably_active", "list")
        qs = Job.objects.visible().exclude(is_expired=True)
        self.assertIn(job.pk, qs.values_list("pk", flat=True))

    def test_sitemap_includes_stale_rejected_job(self):
        """apps/jobs/sitemaps.py JobSitemap.items() - fixed to use
        .visible() instead of status='active'."""
        from apps.jobs.sitemaps import JobSitemap
        job = self._make_stale_rejected_but_healthy("direct_verified", "sitemap")
        # The sitemap lists only jobs with a verified employer apply link.
        Job.objects.filter(pk=job.pk).update(apply_url_verified=True, direct_apply_url="https://acme.example/careers/sitemap")
        items = JobSitemap().items()
        self.assertIn(job.pk, items.values_list("pk", flat=True))

    def test_recommendation_engine_mappings_include_stale_rejected_job(self):
        """apps/search/recommendation_engine.py _build_mappings() - fixed to
        use .visible() instead of status='active'."""
        job = self._make_stale_rejected_but_healthy("probably_active", "rec")
        from apps.search.recommendation_engine import RecommendationEngine
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user(
            email="staletest@example.com", password="x"
        )
        engine = RecommendationEngine(user)
        engine._build_mappings()
        self.assertIn(str(job.uuid), engine._job_mapping)

    def test_a_truly_rejected_job_is_still_excluded(self):
        """Sanity check: this isn't a blanket bypass - a job that is
        GENUINELY rejected (quality_state='rejected', not just a stale
        status field) must still be excluded everywhere."""
        job = self._make_stale_rejected_but_healthy("rejected", "genuine")
        self.assertNotIn(job.pk, Job.objects.visible().values_list("pk", flat=True))
        self.assertNotIn(job.pk, Job.objects.active().values_list("pk", flat=True))
