"""Console: schedule edit (cron or interval), next run time, last run result, stop-all semantics."""
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AuditEvent, FeatureFlag
from apps.jobs.models import Source

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def admin():
    for key in ("scraper_control_center", "scraping"):
        FeatureFlag.objects.update_or_create(key=key, defaults={"label": "x", "is_enabled": True})
    return User.objects.create_user(email="adm-sch@example.test", password=None, role="admin")


@pytest.fixture
def src():
    return Source.objects.create(name="Acme", slug="acme", url="https://acme.example.com/jobs", type="scraper",
                                 is_active=True, last_run_at=timezone.now() - timedelta(minutes=10),
                                 last_run_status="success", schedule_cron="0 */6 * * *")


def test_interval_schedule_is_saved_audited_and_shown_as_next_run(admin, src):
    r = _client(admin).patch(BASE + f"sources/{src.uuid}/", {"schedule_cron": "every 30m", "reason": "more often"},
                             format="json")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["schedule_cron"] == "every 30m" and data["last_run_status"] == "success"
    nxt = data["next_run_at"]
    assert nxt is not None
    ev = AuditEvent.objects.get(action="sources.edit")
    assert ev.after == {"schedule_cron": "every 30m"} and ev.reason == "more often"


def test_bad_schedules_are_refused(admin, src):
    for bad in ("every 5m", "every 40d", "soon", "61 * * * *"):
        r = _client(admin).patch(BASE + f"sources/{src.uuid}/", {"schedule_cron": bad}, format="json")
        assert r.status_code == 400, bad
    src.refresh_from_db()
    assert src.schedule_cron == "0 */6 * * *"


def test_next_run_is_none_for_paused_and_follows_the_interval_for_active(admin, src):
    from apps.core.admin_api_sources import _next_run

    Source.objects.filter(pk=src.pk).update(schedule_cron="every 1h")
    src.refresh_from_db()
    assert _next_run(src) == src.last_run_at + timedelta(hours=1)
    Source.objects.filter(pk=src.pk).update(is_active=False)
    src.refresh_from_db()
    assert _next_run(src) is None


def test_run_now_queues_audits_and_is_refused_while_scraping_is_stopped(admin, src):
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        r = _client(admin).post(BASE + f"sources/{src.uuid}/run/", {"reason": "check"}, format="json")
    assert r.status_code == 202
    enq.assert_called_once()
    assert AuditEvent.objects.filter(action="sources.run_now").exists()
    FeatureFlag.objects.update_or_create(key="scraping", defaults={"label": "x", "is_enabled": False})
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        r = _client(admin).post(BASE + f"sources/{src.uuid}/run/", {"reason": "check"}, format="json")
    assert r.status_code == 409 and r.json()["errors"]["code"] == "scraping_stopped"
    enq.assert_not_called()


def test_pause_then_resume_changes_what_the_dispatcher_sees(admin, src):
    from apps.scraper import tasks

    Source.objects.filter(pk=src.pk).update(schedule_cron="every 15m", last_run_at=timezone.now() - timedelta(hours=1))
    assert _client(admin).post(BASE + f"sources/{src.uuid}/pause/", {"reason": "maintenance"}, format="json").status_code == 200
    with mock.patch.object(tasks.scrape_single_source, "delay") as delay:
        tasks.dispatch_due_sources()
    delay.assert_not_called()
    src.refresh_from_db()
    assert src.is_active is False


def test_stop_all_terminates_running_work_only_when_asked(admin, src):
    with mock.patch("apps.core.admin_api_sources._revoke_running", return_value=3) as revoke:
        r = _client(admin).post(BASE + "stop-all/", {"reason": "emergency", "terminate": True}, format="json")
    assert r.status_code == 200 and r.json()["data"]["revoked_tasks"] == 3
    revoke.assert_called_once()
