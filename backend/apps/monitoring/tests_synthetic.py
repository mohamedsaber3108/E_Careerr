import datetime
from unittest import mock

from django.test import TestCase, override_settings

from apps.core.safe_fetch import SafeFetchResult
from apps.jobs.models import Company, Job
from apps.monitoring import tasks
from apps.monitoring.models import SyntheticCheckResult

FETCH = 'apps.core.safe_fetch.safe_fetch'
NOTIFY = 'apps.monitoring.synthetic.notify_ops'
OWN = dict(
    MONITORING_SYNTHETIC_ENABLED=True,
    FRONTEND_URL='https://app.example.test',
    ALLOWED_HOSTS=['app.example.test'],
    MONITORING_SYNTHETIC_CHECKS=None,
    MONITORING_DIRECT_LINK_HOST_DELAY=0,
)


def res(code, url='x'):
    return SafeFetchResult(url=url, final_url=url, status_code=code, headers={})


@override_settings(**OWN)
class SyntheticChecksTests(TestCase):
    def test_passes_recorded(self):
        with mock.patch(FETCH, return_value=res(200)), mock.patch(NOTIFY) as n:
            tasks.run_synthetic_checks()
        self.assertEqual(SyntheticCheckResult.objects.filter(passed=True).count(), 3)
        n.assert_not_called()

    @override_settings(MONITORING_ERROR_RATE_THRESHOLD=0)
    def test_failure_alerts_only_after_three_in_a_row_and_recovery_clears_it(self):
        from apps.core.models import AdminNotification

        with mock.patch(FETCH, return_value=res(200)), mock.patch(NOTIFY) as n:
            tasks.run_synthetic_checks()
        with mock.patch(FETCH, return_value=res(500)), mock.patch(NOTIFY) as n:
            tasks.run_synthetic_checks()
            tasks.run_synthetic_checks()
            n.assert_not_called()  # two failures: not yet
            tasks.run_synthetic_checks()
            self.assertEqual(n.call_count, 3)  # the third failure alerts, one call per check
            tasks.run_synthetic_checks()
            self.assertEqual(n.call_count, 6)  # still failing: the same deduped alert is touched again
        with mock.patch(FETCH, return_value=res(200)), mock.patch(NOTIFY) as n:
            tasks.run_synthetic_checks()
            n.assert_not_called()
        self.assertEqual(AdminNotification.objects.count(), 0)

    def test_expected_status_configurable(self):
        cfg = [{'name': 'locked', 'path': '/api/docs/', 'expected_status': 404}]
        with override_settings(MONITORING_SYNTHETIC_CHECKS=cfg), \
                mock.patch(FETCH, return_value=res(404)):
            tasks.run_synthetic_checks()
        self.assertTrue(SyntheticCheckResult.objects.get(name='locked').passed)

    def test_only_own_hosts_called(self):
        cfg = [{'name': 'evil', 'url': 'https://third.party.test/x'},
               {'name': 'ok', 'path': '/health/'}]
        with override_settings(MONITORING_SYNTHETIC_CHECKS=cfg), \
                mock.patch(FETCH, return_value=res(200)) as f:
            tasks.run_synthetic_checks()
        urls = [c.args[0] for c in f.call_args_list]
        self.assertEqual(urls, ['https://app.example.test/health/'])
        self.assertTrue(all(c.kwargs['method'] == 'GET' for c in f.call_args_list))

    @override_settings(MONITORING_SYNTHETIC_ENABLED=False)
    def test_disabled_noop(self):
        with mock.patch(FETCH) as f:
            self.assertEqual(tasks.run_synthetic_checks(), {'skipped': True})
            self.assertEqual(tasks.sample_direct_links(), {'skipped': True})
        f.assert_not_called()
        self.assertEqual(SyntheticCheckResult.objects.count(), 0)


@override_settings(**OWN)
class DirectLinkSampleTests(TestCase):
    def setUp(self):
        company = Company.objects.create(name='Acme', slug='acme-synth')
        for i in range(10):
            Job.objects.create(
                company=company, title=f'Job {i}', slug=f'synth-job-{i}',
                location='Remote', location_type='remote', industry='technology',
                experience_level='mid', description='d',
                source_url=f'https://emp{i}.test/j', direct_apply_url=f'https://emp{i}.test/j',
                apply_url_verified=True, quality_state='active',
                posted_at=datetime.date.today(),
            )
        # Unverified job must never be sampled.
        Job.objects.create(
            company=company, title='U', slug='synth-unverified', location='Remote',
            location_type='remote', industry='technology', experience_level='mid',
            description='d', source_url='https://unv.test/j',
            direct_apply_url='https://unv.test/j', apply_url_verified=False,
            quality_state='active', posted_at=datetime.date.today(),
        )

    @override_settings(MONITORING_DIRECT_LINK_SAMPLE_SIZE=10)
    def test_share_above_threshold_no_notify(self):
        with mock.patch(FETCH, return_value=res(200)) as f, mock.patch(NOTIFY) as n:
            out = tasks.sample_direct_links()
        self.assertEqual(out['share_alive'], 1.0)
        self.assertEqual(f.call_count, 10)
        self.assertTrue(all('unv.test' not in c.args[0] for c in f.call_args_list))
        n.assert_not_called()

    @override_settings(MONITORING_DIRECT_LINK_SAMPLE_SIZE=10)
    def test_share_below_threshold_notifies(self):
        codes = iter([404] * 3 + [200] * 7)
        with mock.patch(FETCH, side_effect=lambda *a, **k: res(next(codes))), \
                mock.patch(NOTIFY) as n:
            out = tasks.sample_direct_links()
        self.assertAlmostEqual(out['share_alive'], 0.7)
        n.assert_called_once()
        rec = SyntheticCheckResult.objects.get(name='direct_link_sample')
        self.assertFalse(rec.passed)
