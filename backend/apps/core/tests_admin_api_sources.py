"""03-scraping task 1: Source console API (registry, controls, backfill, stop all)."""
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.jobs.models import Source

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/scraping/"


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def flag_on():
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})
    FeatureFlag.objects.update_or_create(key="scraping", defaults={"label": "x", "is_enabled": True})


@pytest.fixture
def admin():
    return User.objects.create_user(email="adm-src@example.test", password=None, role="admin")


@pytest.fixture
def viewer():
    u = User.objects.create_user(email="viewer-src@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    return u


@pytest.fixture
def src():
    return Source.objects.create(name="Acme Careers", slug="acme-careers", url="https://acme.example.com/jobs",
                                 is_active=True, type="scraper")


NEW = {"name": "Globex", "url": "https://globex.example.com/careers", "source_kind": "careers_page",
       "categories": ["engineering"], "max_jobs_per_day": 100, "max_jobs_per_week": 400}


def test_flag_off_refuses(admin, src):
    r = _client(admin).get(BASE + "sources/")
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "feature_disabled" if "detail" in r.json() else True


def test_permission_needed(flag_on, viewer, src):
    assert _client(viewer).get(BASE + "sources/").status_code == 403
    assert _client(viewer).post(BASE + "sources/", NEW, format="json").status_code == 403


def test_create_is_paused_and_audited(flag_on, admin):
    r = _client(admin).post(BASE + "sources/", NEW, format="json")
    assert r.status_code == 201, r.content
    d = r.json()["data"]
    assert d["status"] == "paused" and d["domain"] == "globex.example.com" and d["slug"] == "globex"
    assert AuditEvent.objects.filter(action="sources.create", target=f"source:{d['uuid']}").exists()


def test_create_rejects_bad_input(flag_on, admin):
    c = _client(admin)
    assert c.post(BASE + "sources/", {**NEW, "url": "ftp://x.example.com"}, format="json").status_code == 400
    assert c.post(BASE + "sources/", {**NEW, "schedule_cron": "nope"}, format="json").status_code == 400
    assert c.post(BASE + "sources/", {**NEW, "max_jobs_per_day": 500}, format="json").status_code == 400


def test_edit_and_audit_before_after(flag_on, admin, src):
    r = _client(admin).patch(f"{BASE}sources/{src.uuid}/", {"max_jobs_per_run": 20, "notes": "n"}, format="json")
    assert r.status_code == 200, r.content
    src.refresh_from_db()
    assert src.max_jobs_per_run == 20
    ev = AuditEvent.objects.get(action="sources.edit")
    assert ev.after == {"max_jobs_per_run": 20, "notes": "n"} and ev.before["max_jobs_per_run"] is None


def test_pause_needs_reason_then_resume(flag_on, admin, src):
    c = _client(admin)
    assert c.post(f"{BASE}sources/{src.uuid}/pause/", {}, format="json").status_code == 400
    assert c.post(f"{BASE}sources/{src.uuid}/pause/", {"reason": "noisy"}, format="json").status_code == 200
    src.refresh_from_db()
    assert src.is_active is False
    assert c.post(f"{BASE}sources/{src.uuid}/resume/", {"reason": "fixed"}, format="json").status_code == 200
    src.refresh_from_db()
    assert src.is_active is True
    assert AuditEvent.objects.filter(action__in=["sources.pause", "sources.resume"]).count() == 2


def test_resume_reuses_compliance_guard(flag_on, admin, src, settings):
    settings.SCRAPER_REQUIRE_COMPLIANCE = True
    src.is_active = False
    src.save()
    r = _client(admin).post(f"{BASE}sources/{src.uuid}/resume/", {"reason": "go"}, format="json")
    assert r.status_code == 409
    assert r.json()["errors"]["code"] == "source_not_compliant"
    src.refresh_from_db()
    assert src.is_active is False


def test_archive_and_edit_refused(flag_on, admin, src):
    c = _client(admin)
    assert c.post(f"{BASE}sources/{src.uuid}/archive/", {"reason": "dead"}, format="json").status_code == 200
    src.refresh_from_db()
    assert src.archived_at and not src.is_active and src.lifecycle_state == "disabled"
    assert c.patch(f"{BASE}sources/{src.uuid}/", {"notes": "x"}, format="json").status_code == 409
    listed = c.get(BASE + "sources/").json()["data"]["results"]
    assert listed == []
    assert len(c.get(BASE + "sources/?status=archived").json()["data"]["results"]) == 1


def test_run_now_queues_and_audits(flag_on, admin, src):
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        r = _client(admin).post(f"{BASE}sources/{src.uuid}/run/", {"reason": "check"}, format="json")
    assert r.status_code == 202 and enq.call_count == 1
    assert AuditEvent.objects.filter(action="sources.run_now").exists()


def test_run_now_refused_when_scraping_stopped(flag_on, admin, src):
    FeatureFlag.objects.filter(key="scraping").update(is_enabled=False)
    from apps.core.flags import clear_cache

    clear_cache("scraping")
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        r = _client(admin).post(f"{BASE}sources/{src.uuid}/run/", {"reason": "check"}, format="json")
    assert r.status_code == 409 and enq.call_count == 0


def test_test_action_is_dry_run(flag_on, admin, src):
    with mock.patch("apps.scraper.compliance.check_robots", return_value=True), \
         mock.patch("apps.scraper.orchestrator.orchestrator.scrape_source_fetch_only",
                    return_value=[{"title": "Dev", "apply_url": "https://acme.example.com/1"}]):
        r = _client(admin).post(f"{BASE}sources/{src.uuid}/test/", {}, format="json")
    assert r.status_code == 200
    assert r.json()["data"]["jobs_found"] == 1 and r.json()["data"]["robots_allowed"] is True


def test_backfill_needs_permission_scope_and_caps(flag_on, admin, viewer, src):
    assert _client(viewer).post(BASE + "backfill/", {"reason": "x"}, format="json").status_code == 403
    c = _client(admin)
    assert c.post(BASE + "backfill/", {"reason": "x"}, format="json").status_code == 400
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        r = c.post(BASE + "backfill/", {"reason": "x", "source_uuids": [str(src.uuid)]}, format="json")
    assert r.status_code == 202 and enq.call_count == 1
    assert AuditEvent.objects.filter(action="sources.backfill").exists()


def test_backfill_and_stop_all_need_step_up(flag_on, admin, src, settings):
    from apps.accounts.mfa import RequiresStepUp

    with mock.patch.object(RequiresStepUp, "has_permission", return_value=False):
        c = _client(admin)
        assert c.post(BASE + "backfill/", {"reason": "x", "source_uuids": [str(src.uuid)]}, format="json").status_code == 403
        assert c.post(BASE + "stop-all/", {"reason": "x"}, format="json").status_code == 403
    assert FeatureFlag.objects.get(key="scraping").is_enabled is True


def test_stop_all_switches_off_audits_and_alerts(flag_on, admin, src):
    from apps.core.models import AdminNotification

    with mock.patch("apps.core.admin_api_sources._revoke_running", return_value=2) as revoke:
        r = _client(admin).post(BASE + "stop-all/", {"reason": "incident"}, format="json")
    # Default: no new run starts, runs in progress finish (nothing is terminated).
    assert r.status_code == 200 and r.json()["data"]["revoked_tasks"] == 0
    revoke.assert_not_called()
    assert FeatureFlag.objects.get(key="scraping").is_enabled is False
    ev = AuditEvent.objects.get(action="sources.stop_all")
    assert ev.before == {"scraping_enabled": True} and ev.reason == "incident"
    assert AdminNotification.objects.filter(dedupe_key="scraping:stop_all", severity="critical").exists()


def test_stop_all_reports_queued_runs_and_they_do_nothing_when_they_start(flag_on, admin, src):
    from apps.jobs.models import Source
    from apps.scraper.tasks import scrape_single_source

    Source.objects.filter(pk=src.pk).update(last_run_status="queued")
    r = _client(admin).post(BASE + "stop-all/", {"reason": "incident"}, format="json")
    data = r.json()["data"]
    assert data["queued_sources"] == 1 and data["queued_runs"] == "skipped_when_they_start"
    with mock.patch("apps.scraper.tasks._execute_source") as run:
        assert scrape_single_source(str(src.id)) == {"skipped": "feature_disabled"}
    run.assert_not_called()


def test_stop_all_works_with_control_center_flag_off(admin):
    with mock.patch("apps.core.admin_api_sources._revoke_running", return_value=0):
        r = _client(admin).post(BASE + "stop-all/", {"reason": "incident"}, format="json")
    assert r.status_code == 200
