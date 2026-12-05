import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.jobs.models import Company, Job
from apps.verification import reverify
from apps.verification.tasks import reverify_visible_jobs

HOOK = "apps.verification.reverify.notify_admins_reverify_summary"
WAIT = "apps.scraper.politeness.wait_for_url_host"


def _engine(status="verified"):
    def verify(job):
        if status != "verified":
            job.quality_state = "rejected"
            job.status = "rejected"
            job.apply_url_verified = False
        return SimpleNamespace(status=status)
    return MagicMock(verify_job=MagicMock(side_effect=verify))


class TestReverify(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Acme", slug="acme-rv", domain="acme.example")
        self.n = 0

    def _job(self, checked_hours_ago=48, state="direct_verified"):
        self.n += 1
        checked = None if checked_hours_ago is None else timezone.now() - datetime.timedelta(hours=checked_hours_ago)
        return Job.objects.create(
            company=self.company, title=f"Dev {self.n}", slug=f"rv-job-{self.n}",
            location="Remote", location_type="remote", industry="technology",
            experience_level="mid", description="d", posted_at=datetime.date.today(),
            source_url=f"https://acme.example/jobs/{self.n}",
            direct_apply_url=f"https://acme.example/jobs/{self.n}",
            quality_state=state, apply_url_verified=True, apply_url_checked_at=checked,
        )

    def _run(self, engine):
        with patch(HOOK) as hook, patch(WAIT) as wait:
            summary = reverify.run_reverification(engine=engine)
        return summary, hook, wait

    def test_picks_stale_visible_jobs_only_oldest_first(self):
        old = self._job(72)
        older = self._job(None)
        self._job(1)  # fresh
        self._job(72, state="broken")  # not visible
        engine = _engine()
        summary, _, _ = self._run(engine)
        order = [c.args[0].pk for c in engine.verify_job.call_args_list]
        self.assertEqual(order, [older.pk, old.pk])
        self.assertEqual(summary["checked"], 2)

    @override_settings(VERIFICATION_REVERIFY_BATCH_SIZE=1)
    def test_batch_size_limit(self):
        self._job(72)
        self._job(80)
        summary, _, _ = self._run(_engine())
        self.assertEqual(summary["checked"], 1)

    def test_per_host_limit_called(self):
        job = self._job()
        _, _, wait = self._run(_engine())
        wait.assert_called_once_with(job.direct_apply_url)

    def test_first_failure_counts_second_demotes(self):
        job = self._job()
        summary, _, _ = self._run(_engine("rejected"))
        job.refresh_from_db()
        self.assertEqual(summary["failed_once"], 1)
        self.assertEqual(summary["demoted"], 0)
        self.assertEqual(job.quality_state, "direct_verified")
        self.assertEqual(job.field_provenance["_reverify"]["consecutive_failures"], 1)
        Job.objects.filter(pk=job.pk).update(apply_url_checked_at=timezone.now() - datetime.timedelta(hours=30))
        summary, _, _ = self._run(_engine("rejected"))
        job.refresh_from_db()
        self.assertEqual(summary["demoted"], 1)
        self.assertEqual(job.quality_state, "broken")
        self.assertFalse(job.apply_url_verified)

    def test_success_resets_counter(self):
        job = self._job()
        self._run(_engine("rejected"))
        Job.objects.filter(pk=job.pk).update(apply_url_checked_at=timezone.now() - datetime.timedelta(hours=30))
        summary, _, _ = self._run(_engine())
        job.refresh_from_db()
        self.assertEqual(summary["ok"], 1)
        self.assertNotIn("_reverify", job.field_provenance)

    def test_one_summary_per_run(self):
        for _ in range(3):
            self._job()
        _, hook, _ = self._run(_engine("rejected"))
        hook.assert_called_once()
        self.assertEqual(hook.call_args.args[0]["failed_once"], 3)

    @override_settings(VERIFICATION_REVERIFY_ENABLED=False)
    def test_disabled_is_noop(self):
        self._job()
        with patch("apps.verification.reverify.run_reverification") as run:
            self.assertEqual(reverify_visible_jobs(), {"skipped": "disabled"})
        run.assert_not_called()

    @override_settings(VERIFICATION_REVERIFY_ENABLED=True)
    def test_enabled_runs(self):
        with patch("apps.verification.reverify.run_reverification", return_value={"checked": 0}) as run:
            reverify_visible_jobs()
        run.assert_called_once()
