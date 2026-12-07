import os
import time
from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.monitoring import health_extra as he

OWN = dict(FRONTEND_URL="https://app.example.test", ALLOWED_HOSTS=["app.example.test"], MONITORING_TLS_HOSTS=None)


def not_after(days):
    when = timezone.now() + timedelta(days=days)
    return when.strftime("%b %d %H:%M:%S %Y GMT")


@override_settings(**OWN)
class TlsTests(SimpleTestCase):
    def status_for(self, days):
        with mock.patch.object(he, "fetch_cert_not_after", return_value=not_after(days)):
            return he.check_tls()[0]

    def test_far_expiry_healthy(self):
        self.assertEqual(self.status_for(60)["status"], "healthy")

    def test_warning_and_error_thresholds(self):
        self.assertEqual(self.status_for(15)["status"], "warning")
        self.assertEqual(self.status_for(3)["status"], "error")
        self.assertEqual(self.status_for(-1)["status"], "error")

    def test_unreachable_host_is_error_without_leaking_details(self):
        with mock.patch.object(he, "fetch_cert_not_after", side_effect=OSError("secret-host-detail")):
            row = he.check_tls()[0]
        self.assertEqual(row["status"], "error")
        self.assertNotIn("secret-host-detail", row["message"])

    @override_settings(MONITORING_TLS_HOSTS=["evil.example.org", "app.example.test"])
    def test_only_own_hosts_are_probed(self):
        self.assertEqual(he.tls_hosts(), ["app.example.test"])

    @override_settings(FRONTEND_URL="http://localhost:5173")
    def test_http_site_is_not_configured(self):
        self.assertEqual(he.check_tls()[0]["status"], "not_configured")


class BackupTests(SimpleTestCase):
    def marker(self, hours_old):
        import tempfile
        fh = tempfile.NamedTemporaryFile(delete=False)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        t = time.time() - hours_old * 3600
        os.utime(fh.name, (t, t))
        return fh.name

    def test_not_configured(self):
        with override_settings(MONITORING_BACKUP_MARKER_PATH=""):
            self.assertEqual(he.check_backup()["status"], "not_configured")

    def test_fresh_stale_and_very_stale(self):
        for hours, want in ((2, "healthy"), (40, "warning"), (100, "error")):
            with override_settings(MONITORING_BACKUP_MARKER_PATH=self.marker(hours)):
                self.assertEqual(he.check_backup()["status"], want, hours)

    def test_missing_marker_is_error(self):
        with override_settings(MONITORING_BACKUP_MARKER_PATH="/nonexistent/marker"):
            self.assertEqual(he.check_backup()["status"], "error")


class DefaultsTests(TestCase):
    def test_settings_defaults_are_safe(self):
        from django.conf import settings
        self.assertEqual(settings.MONITORING_BACKUP_MARKER_PATH, "")
        self.assertEqual(settings.MONITORING_TLS_HOSTS, [])

    @override_settings(MONITORING_TLS_HOSTS=[], FRONTEND_URL="https://app.example.test",
                       ALLOWED_HOSTS=["other.example.test"])
    def test_empty_tls_hosts_defaults_to_frontend_host(self):
        self.assertEqual(he.tls_hosts(), ["app.example.test"])

    @override_settings(MONITORING_BACKUP_MARKER_PATH="", FRONTEND_URL="http://localhost:5173", MONITORING_TLS_HOSTS=[])
    def test_unconfigured_checks_do_not_turn_health_red(self):
        from apps.core.admin_api_health import RANK
        rows = [r for r in he.all_checks() if r["name"] != "Celery beat"]  # beat has its own tests
        self.assertTrue(all(r["status"] == "not_configured" for r in rows))
        self.assertEqual(max(RANK[r["status"]] for r in rows), 0)
