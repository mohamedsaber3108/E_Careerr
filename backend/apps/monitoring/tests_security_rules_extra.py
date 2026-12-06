from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.models import AdminNotification, AuditEvent
from apps.jobs.models import Source
from apps.monitoring import security_summary as ss
from apps.scraper.models import ScraperRun


def window():
    now = timezone.now()
    return now - timedelta(hours=6), now + timedelta(minutes=1)


class CouponGuessingTests(TestCase):
    def fail(self, n, email="u@x.test", ip="9.9.9.9"):
        for _ in range(n):
            AuditEvent.objects.create(action=ss.COUPON_ACTION, result="denied", actor_email=email, ip=ip)

    def test_below_limit_quiet_at_limit_fires_and_names_user_and_ip(self):
        self.fail(9)
        self.assertEqual(ss.detect(*window()), [])
        self.fail(1)
        found = ss.detect(*window())
        self.assertEqual([f.rule for f in found], ["coupon_guessing"])
        self.assertIn("u@x.test from 9.9.9.9: 10", found[0].lines[0])

    def test_attempts_are_counted_per_actor_and_ip_not_summed(self):
        self.fail(6, email="a@x.test")
        self.fail(6, email="b@x.test", ip="8.8.8.8")
        self.assertEqual(ss.detect(*window()), [])

    def test_recorder_keeps_only_two_characters_of_the_code(self):
        ss.record_failed_coupon(code_hint="SECRETCODE")
        row = AuditEvent.objects.get(action=ss.COUPON_ACTION)
        self.assertEqual(row.target, "coupon:SE")
        self.assertEqual(row.result, "denied")


@override_settings(MONITORING_SECURITY_EGRESS_MIN_FETCHED=100, MONITORING_SECURITY_EGRESS_FACTOR=5)
class ScrapingEgressTests(TestCase):
    def setUp(self):
        self.src = Source.objects.create(name="Board A", slug="board-a", url="https://a.example.test")

    def run_at(self, fetched, hours_ago):
        ScraperRun.objects.create(source=self.src, started_at=timezone.now() - timedelta(hours=hours_ago),
                                  fetched=fetched)

    def test_spike_against_own_history_fires(self):
        self.run_at(50, 24 * 3)  # 50 pages in the 7 days before: usual window is tiny
        self.run_at(500, 1)
        found = ss.detect(*window())
        self.assertEqual([f.rule for f in found], ["scraping_egress"])
        self.assertIn("Board A: 500 pages", found[0].lines[0])

    def test_normal_volume_is_quiet(self):
        for d in range(1, 7):
            self.run_at(2000, 24 * d)  # usual 6 h window is about 500
        self.run_at(400, 1)
        self.assertEqual(ss.detect(*window()), [])

    def test_small_totals_ignored_even_without_history(self):
        self.run_at(99, 1)
        self.assertEqual(ss.detect(*window()), [])


class ConfigChangeTests(TestCase):
    def test_platform_config_and_flag_writes_fire_one_rule(self):
        AuditEvent.objects.create(action="PATCH /api/v1/admin-api/platform-config/", result="allowed",
                                  actor_email="r@x.test")
        AuditEvent.objects.create(action="PATCH /api/v1/admin-api/feature-flags/abc/", result="allowed",
                                  actor_email="r@x.test")
        AuditEvent.objects.create(action="PATCH /api/v1/admin-api/feature-flags/abc/", result="error",
                                  actor_email="r@x.test")
        found = ss.detect(*window())
        self.assertEqual([f.rule for f in found], ["flag_config_change"])
        self.assertEqual(found[0].count, 2)

    @override_settings(MONITORING_SECURITY_SUMMARY_ENABLED=True)
    def test_all_new_rules_fold_into_one_notification(self):
        for _ in range(10):
            AuditEvent.objects.create(action=ss.COUPON_ACTION, result="denied", actor_email="u@x.test", ip="1.1.1.1")
        AuditEvent.objects.create(action="PUT /api/v1/admin-api/platform-config/", result="allowed",
                                  actor_email="r@x.test")
        AuditEvent.objects.create(action="roles.grant", result="allowed", actor_email="r@x.test")
        out = ss.run_summary()
        self.assertEqual(set(out["rules"]), {"coupon_guessing", "flag_config_change", "admin_role_change"})
        self.assertEqual(AdminNotification.objects.count(), 1)
