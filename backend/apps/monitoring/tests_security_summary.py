from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.core.models import AdminNotification, AuditEvent
from apps.monitoring import security_summary as ss
from apps.monitoring import synthetic, tasks


def make(action, n=1, result="allowed", actor="a@x.test", ip="10.0.0.1", target=""):
    return [AuditEvent.objects.create(action=action, result=result, actor_email=actor, ip=ip, target=target)
            for _ in range(n)]


@override_settings(MONITORING_SECURITY_SUMMARY_ENABLED=True)
class SecuritySummaryTests(TestCase):
    def run_it(self):
        return ss.run_summary()

    def test_quiet_window_raises_nothing(self):
        make("users.note", 3)
        self.assertEqual(self.run_it(), {"findings": 0})
        self.assertEqual(AdminNotification.objects.count(), 0)

    def test_failed_logins_below_threshold_ignored_above_fires(self):
        make("failed login /<admin>/login/", 4, result="denied", ip="1.1.1.1")
        self.assertEqual(self.run_it()["findings"], 0)
        make("failed login /<admin>/login/", 1, result="denied", ip="1.1.1.1")
        out = self.run_it()
        self.assertEqual(out["rules"], ["failed_login_ip"])
        self.assertIn("1.1.1.1: 5", AdminNotification.objects.get().body)

    def test_many_events_make_one_notification(self):
        make("failed login /<admin>/login/", 50, result="denied")
        make("mfa.locked", 3, result="denied", actor="s@x.test")
        make("exports.request", 6, actor="e@x.test")
        make("roles.grant", 2, actor="root@x.test")
        make("roles.custom.create", 1, actor="root@x.test")
        make("flags.global.set", 1, actor="root@x.test", target="voice")
        make("flags.override.set", 4, actor="root@x.test", target="rashid")
        out = self.run_it()
        self.assertEqual(AdminNotification.objects.count(), 1)
        n = AdminNotification.objects.get()
        self.assertEqual(n.category, "security")
        self.assertEqual(n.severity, "high")
        self.assertEqual(set(out["rules"]), {"failed_login_ip", "mfa_lock", "mass_export",
                                             "admin_role_change", "kill_switch"})
        self.assertIn("flags.global.set voice by root@x.test", n.body)

    def test_denied_requests_per_actor(self):
        make("denied GET /api/v1/admin-api/users/", 20, result="denied", actor="bad@x.test")
        make("denied GET /api/v1/admin-api/users/", 3, result="denied", actor="ok@x.test")
        n = self.run_it()
        self.assertEqual(n["rules"], ["denied_requests"])
        body = AdminNotification.objects.get().body
        self.assertIn("bad@x.test", body)
        self.assertNotIn("ok@x.test", body)
        self.assertEqual(AdminNotification.objects.get().severity, "warning")

    def test_override_only_is_warning_global_is_high(self):
        make("flags.override.set", 1, target="rashid")
        self.run_it()
        self.assertEqual(AdminNotification.objects.get().severity, "warning")

    def test_denied_role_change_is_not_listed(self):
        make("roles.grant", 2, result="denied")
        self.assertEqual(self.run_it()["findings"], 0)

    def test_events_outside_window_ignored(self):
        rows = make("mfa.locked", 1, result="denied")
        now = timezone.now()
        self.assertEqual(ss.detect(now + timedelta(hours=1), now + timedelta(hours=2)), [])
        self.assertEqual(len(ss.detect(now - timedelta(hours=1), now + timedelta(minutes=1))), 1)
        self.assertEqual(len(rows), 1)

    def test_one_broken_rule_does_not_hide_the_rest(self):
        make("mfa.locked", 1, result="denied")

        def boom(qs):
            raise RuntimeError("x")

        original = ss.RULES
        ss.RULES = (boom,) + original
        try:
            found = ss.detect(timezone.now() - timedelta(hours=1), timezone.now() + timedelta(minutes=1))
        finally:
            ss.RULES = original
        self.assertEqual([f.rule for f in found], ["mfa_lock"])

    def test_task_flag_off_is_noop(self):
        make("mfa.locked", 1, result="denied")
        with override_settings(MONITORING_SECURITY_SUMMARY_ENABLED=False):
            self.assertEqual(tasks.send_security_summary(), {"skipped": True})
        self.assertEqual(AdminNotification.objects.count(), 0)

    def test_task_flag_on_raises(self):
        make("mfa.locked", 1, result="denied")
        self.assertEqual(tasks.send_security_summary()["findings"], 1)
        self.assertEqual(AdminNotification.objects.count(), 1)


class OpsNotifyTests(TestCase):
    def test_notify_ops_raises_one_deduped_health_alert(self):
        msg = "Synthetic check FAILED: /health/ (https://a.test/health/) got 500, expected 200."
        synthetic.notify_ops(msg)
        synthetic.notify_ops(msg)
        n = AdminNotification.objects.get()
        self.assertEqual((n.category, n.severity, n.count), ("health", "high", 2))
