"""Admin control plane, ops2: per-source limits and filters (M13.2b), bounded backfill (M13.2d), staff alert
delivery, reopen and maintenance windows (M17.2b), Issue fields and known issues (M18.3, M18.4), synthetic
run-now (M18.4) and CPU, memory and disk on the health page (M19.1)."""
from datetime import date, datetime, timedelta, timezone as dt_tz
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.admin_notifications import raise_notification, reopen_notification
from apps.core.models import AdminNotification, AdminRoleAssignment, AuditEvent, CustomRole
from apps.jobs.models import Source
from apps.monitoring import system_resources
from apps.monitoring.models import (
    Incident, Issue, MaintenanceWindow, OnCallContact, SyntheticCheckResult,
)
from apps.scraper import run_limits

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"


@pytest.fixture(autouse=True)
def _settings():
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC,
                           EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
        yield


def _staff(email, *, superuser=False, perms=None):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if perms is not None:
        r = CustomRole.objects.create(name=f"role-{email}", permissions=perms)
        AdminRoleAssignment.objects.create(user=u, role=f"custom:{r.pk}", granted_by=u, reason="test")
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss(db):
    return _staff("ops2-boss@example.test", superuser=True)


@pytest.fixture
def limited(db):
    """Opens the admin and sees reports; no monitoring, source or alert codes."""
    return _staff("ops2-limited@example.test", perms=["django_admin.access", "reports.view"])


@pytest.fixture
def source(db):
    return Source.objects.create(name="Acme Careers", slug="acme-careers", url="https://acme.test/careers",
                                 ats_platform="greenhouse", is_active=True)


# ═══ M13.2b: filters, page limit, rate ════════════════════════════════════════════════════════
JOBS = [
    {"title": "Backend Engineer", "location": "Cairo, Egypt", "department": "Engineering", "language": "en"},
    {"title": "Sales Lead", "location": "Dubai, UAE", "department": "Sales", "language": "en"},
    {"title": "Designer", "location": "Cairo, Egypt", "department": "Design"},
    {"title": "Data Analyst", "location": "Cairo, Egypt", "department": "Data", "language": "ar"},
]


def test_filters_keep_only_allowed_categories_locations_and_languages(db):
    s = Source(categories=["engineering", "design"], locations=["cairo"], languages=["en"])
    kept, dropped = run_limits.apply_filters(JOBS, s)
    assert [j["title"] for j in kept] == ["Backend Engineer", "Designer"]  # no language data: kept
    assert dropped == {"category": 2}


def test_empty_filters_change_nothing(db):
    kept, dropped = run_limits.apply_filters(JOBS, Source())
    assert kept == JOBS and dropped == {}


def test_page_cap_never_exceeds_the_connector_cap(db):
    assert run_limits.page_cap(20) == 20
    with run_limits.page_limit(Source(max_pages_per_run=3)):
        assert run_limits.page_cap(20) == 3 and run_limits.page_cap(2) == 2
        assert run_limits.page_ceiling(1000, 20) == 60
    assert run_limits.page_cap(20) == 20


def test_rate_limit_stops_the_run_when_the_source_limit_is_used_up(db):
    s = Source(ats_platform="greenhouse", rate_limit_override=0)
    with mock.patch("apps.scraper.run_limits.time.sleep") as sleeper:
        with pytest.raises(run_limits.RunLimitError):
            run_limits.enforce_rate(s)
    sleeper.assert_called_once()
    run_limits.enforce_rate(Source(ats_platform="greenhouse"))  # no override: nothing checked


def test_run_applies_filters_page_limit_and_quota_through_the_run_service(source):
    from apps.scraper import tasks

    Source.objects.filter(pk=source.pk).update(locations=["cairo"], max_jobs_per_run=1)
    source.refresh_from_db()
    seen = {}

    def fake_scrape(src):
        seen["pages"] = run_limits.page_cap(20)
        return list(JOBS)

    with mock.patch.object(tasks, "scrape_source", side_effect=fake_scrape), \
            mock.patch.object(tasks, "process_and_store_jobs", side_effect=lambda jobs, s: len(jobs)) as store:
        Source.objects.filter(pk=source.pk).update(max_pages_per_run=2)
        source.refresh_from_db()
        assert tasks._execute_source(source, timezone.now()) == (1, 1)
    assert seen["pages"] == 2
    stored = store.call_args[0][0]
    assert len(stored) == 1 and "Cairo" in stored[0]["location"]


def test_source_form_saves_filters_and_limits(boss, source):
    c = _client(boss)
    url = reverse("admin:jobs_source_change", args=[source.pk])
    assert c.get(url).status_code == 200
    form = c.get(url).context["adminform"].form
    post = {}
    for name, field in form.fields.items():
        val = form.initial.get(name, field.initial)
        if val is None or val is False:
            continue
        post[name] = ", ".join(val) if isinstance(val, list) else val
    post.update({"categories": "engineering, design", "locations": "Cairo", "languages": "en, ar",
                 "max_pages_per_run": "4", "max_jobs_per_run": "50", "rate_limit_override": "30"})
    r = c.post(url, post)
    assert r.status_code == 302, getattr(r, "context", None) and r.context["adminform"].form.errors
    source.refresh_from_db()
    assert source.categories == ["engineering", "design"] and source.locations == ["Cairo"]
    assert source.languages == ["en", "ar"] and source.max_pages_per_run == 4
    assert source.max_jobs_per_run == 50 and source.rate_limit_override == 30
    assert AuditEvent.objects.filter(action__startswith="admin.change").exists()


def test_source_form_refuses_zero_pages(boss, source):
    c = _client(boss)
    url = reverse("admin:jobs_source_change", args=[source.pk])
    form = c.get(url).context["adminform"].form
    post = {n: (", ".join(form.initial[n]) if isinstance(form.initial.get(n), list) else form.initial[n])
            for n, f in form.fields.items() if form.initial.get(n) not in (None, False)}
    post["max_pages_per_run"] = "0"
    r = c.post(url, post)
    assert r.status_code == 200
    source.refresh_from_db()
    assert source.max_pages_per_run is None


# ═══ M13.2d: backfill ═════════════════════════════════════════════════════════════════════════
def _backfill_url():
    return reverse("admin:source_action", kwargs={"key": "source_backfill"})


def _days_ago(n):
    return (timezone.now().date() - timedelta(days=n)).isoformat()


def test_backfill_queues_a_bounded_run_and_audits_it(boss, source):
    with mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        r = _client(boss).post(_backfill_url(), {"ids": str(source.pk), "reason": "fill the gap",
                                                  "backfill_from": _days_ago(10), "backfill_to": _days_ago(3)})
    assert r.status_code == 302
    delay.assert_called_once_with(str(source.id), _days_ago(10), _days_ago(3))
    assert AuditEvent.objects.filter(action="sources.backfill", target=f"source:{source.uuid}").exists()


@pytest.mark.parametrize("start,end", [(30, 40), (200, 3), (5, -2)])
def test_backfill_refuses_a_bad_range_and_queues_nothing(boss, source, start, end):
    with mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        _client(boss).post(_backfill_url(), {"ids": str(source.pk), "reason": "bad range",
                                              "backfill_from": _days_ago(start), "backfill_to": _days_ago(end)})
    delay.assert_not_called()
    assert not AuditEvent.objects.filter(action="sources.backfill").exists()


def test_backfill_needs_the_backfill_permission(source):
    run_only = _staff("ops2-runner@example.test", perms=["django_admin.access", "sources.view", "sources.run"])
    with mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        r = _client(run_only).post(_backfill_url(), {"ids": str(source.pk), "reason": "try it",
                                                      "backfill_from": _days_ago(5), "backfill_to": _days_ago(1)})
    assert r.status_code == 403
    delay.assert_not_called()


def test_backfill_asks_for_step_up_first(boss, source):
    with mock.patch("apps.core.admin_stepup.is_fresh", return_value=False), \
            mock.patch("apps.scraper.tasks.scrape_single_source.delay") as delay:
        r = _client(boss).post(_backfill_url(), {"ids": str(source.pk), "reason": "fill the gap",
                                                  "backfill_from": _days_ago(10), "backfill_to": _days_ago(3)})
    assert r.status_code == 200
    delay.assert_not_called()
    assert AuditEvent.objects.filter(action="admin.stepup_required").exists()


def test_backfill_action_is_listed_and_redirects_to_the_form(boss, source):
    r = _client(boss).post(reverse("admin:jobs_source_changelist"),
                           {"action": "backfill_sources", "_selected_action": [source.pk]})
    assert r.status_code == 302 and "/source-action/source_backfill/" in r["Location"]


def test_backfill_form_renders_date_inputs(boss, source):
    r = _client(boss).get(_backfill_url(), {"ids": str(source.pk)})
    assert r.status_code == 200 and b'type="date"' in r.content


def test_run_service_keeps_only_jobs_posted_inside_the_window(source):
    from apps.scraper import tasks

    start, end = date(2026, 11, 1), date(2026, 11, 10)
    window = run_limits.parse_window(start, end, today=date(2026, 12, 1))
    jobs = [{"title": "in", "posted_at": "2026-11-05T10:00:00Z"},
            {"title": "ms", "posted_at": int(datetime(2026, 11, 9, tzinfo=dt_tz.utc).timestamp() * 1000)},
            {"title": "old", "posted_at": "2026-10-01"}, {"title": "undated"}]
    with mock.patch.object(tasks, "scrape_source", return_value=jobs), \
            mock.patch.object(tasks, "process_and_store_jobs", side_effect=lambda j, s: len(j)) as store:
        assert tasks._execute_source(source, timezone.now(), window=window) == (2, 2)
    assert [j["title"] for j in store.call_args[0][0]] == ["in", "ms"]


def test_the_task_passes_the_range_and_rejects_a_bad_one(source):
    from apps.scraper import tasks

    with mock.patch.object(tasks, "_execute_source", return_value=(0, 0)) as run:
        tasks.scrape_single_source.apply(args=[str(source.id), _days_ago(5), _days_ago(1)]).get()
        assert run.call_args.kwargs["window"] is not None
        out = tasks.scrape_single_source.apply(args=[str(source.id), _days_ago(500), _days_ago(1)]).get()
    assert "bad backfill range" in out["error"]


def test_window_rules():
    today = date(2026, 12, 1)
    with pytest.raises(ValueError):
        run_limits.parse_window(date(2026, 11, 5), date(2026, 11, 1), today)
    with pytest.raises(ValueError):
        run_limits.parse_window(date(2026, 11, 1), date(2026, 12, 5), today)
    with pytest.raises(ValueError):
        run_limits.parse_window(date(2026, 1, 1), date(2026, 6, 1), today)


# ═══ M17.2b: delivery, maintenance windows, reopen ════════════════════════════════════════════
def test_a_new_high_alert_is_emailed_to_the_assignee_side_and_the_on_call_list(db):
    OnCallContact.objects.create(name="Dina", email="dina@example.test")
    OnCallContact.objects.create(name="Off", email="off@example.test", is_active=False)
    row = raise_notification(category="health", severity="high", title="Redis down", dedupe_key="t:1", body="slow")
    assert [m.to for m in mail.outbox] == [["dina@example.test"]]
    assert "[HIGH] Redis down" in mail.outbox[0].subject
    row.refresh_from_db()
    assert row.delivery_status == "sent" and row.delivered_at is not None


def test_low_severity_and_repeats_are_not_emailed(db):
    OnCallContact.objects.create(name="Dina", email="dina@example.test")
    raise_notification(category="health", severity="warning", title="Slow", dedupe_key="t:2")
    assert mail.outbox == []
    raise_notification(category="health", severity="critical", title="Down", dedupe_key="t:3")
    raise_notification(category="health", severity="critical", title="Down", dedupe_key="t:3")
    assert len(mail.outbox) == 1


def test_rising_to_high_emails_once_and_includes_the_assignee(boss):
    OnCallContact.objects.create(name="Dina", email=boss.email)  # same address as the assignee: one mail
    row = raise_notification(category="health", severity="warning", title="Slow", dedupe_key="t:4")
    AdminNotification.objects.filter(pk=row.pk).update(assignee=boss)
    mail.outbox.clear()  # creating the staff user may have sent its own mail
    raise_notification(category="health", severity="high", title="Slow", dedupe_key="t:4")
    assert len(mail.outbox) == 1 and mail.outbox[0].to == [boss.email]


def test_no_recipients_is_recorded_not_hidden(db):
    row = raise_notification(category="health", severity="high", title="Nobody", dedupe_key="t:5")
    row.refresh_from_db()
    assert mail.outbox == [] and row.delivery_status == "no_recipients"


def test_a_failing_mail_backend_never_breaks_the_caller(db):
    OnCallContact.objects.create(name="Dina", email="dina@example.test")
    with mock.patch("django.core.mail.send_mail", side_effect=OSError("smtp down")):
        row = raise_notification(category="health", severity="high", title="Smtp", dedupe_key="t:6")
    row.refresh_from_db()
    assert row is not None and row.delivery_status == "failed" and row.status == "open"


def test_alerts_inside_a_maintenance_window_are_recorded_but_not_delivered(db):
    OnCallContact.objects.create(name="Dina", email="dina@example.test")
    now = timezone.now()
    MaintenanceWindow.objects.create(name="DB upgrade", starts_at=now - timedelta(minutes=5),
                                     ends_at=now + timedelta(hours=1), categories="health")
    row = raise_notification(category="health", severity="critical", title="DB gone", dedupe_key="t:7")
    other = raise_notification(category="payments", severity="critical", title="Pay", dedupe_key="t:8")
    row.refresh_from_db()
    assert row.status == "open" and row.delivery_status == "maintenance"
    assert [m.subject for m in mail.outbox] == ["[CRITICAL] Pay"] and other.delivery_status != "maintenance"


def test_a_window_that_ended_or_is_switched_off_delivers(db):
    OnCallContact.objects.create(name="Dina", email="dina@example.test")
    now = timezone.now()
    MaintenanceWindow.objects.create(name="old", starts_at=now - timedelta(hours=3), ends_at=now - timedelta(hours=1))
    MaintenanceWindow.objects.create(name="off", starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1),
                                     is_active=False)
    raise_notification(category="health", severity="high", title="Now", dedupe_key="t:9")
    assert len(mail.outbox) == 1


def test_resolved_alert_can_be_reopened_from_the_page_and_the_list(boss):
    row = raise_notification(category="health", severity="warning", title="Flap", dedupe_key="t:10")
    AdminNotification.objects.filter(pk=row.pk).update(status="resolved", resolved_at=timezone.now())
    c = _client(boss)
    assert c.get(reverse("admin:ops_notifications"), {"status": "resolved"}).status_code == 200
    r = c.post(reverse("admin:ops_notifications"), {"notification": row.pk, "action": "reopen"})
    assert r.status_code == 302
    row.refresh_from_db()
    assert row.status == "open" and row.reopened_count == 1 and row.resolved_at is None
    assert AuditEvent.objects.filter(action="notifications.reopen").exists()
    AdminNotification.objects.filter(pk=row.pk).update(status="resolved")
    r = c.post(reverse("admin:core_adminnotification_changelist"),
               {"action": "reopen_selected", "_selected_action": [row.pk]})
    assert r.status_code == 302
    row.refresh_from_db()
    assert row.status == "open" and row.reopened_count == 2


def test_reopen_is_refused_while_another_alert_with_the_key_is_open(db):
    old = raise_notification(category="health", severity="warning", title="A", dedupe_key="t:11")
    AdminNotification.objects.filter(pk=old.pk).update(status="resolved")
    raise_notification(category="health", severity="warning", title="A again", dedupe_key="t:11")
    assert reopen_notification(old) is False
    assert AdminNotification.objects.get(pk=old.pk).status == "resolved"


def test_reopen_of_an_open_alert_is_refused(boss):
    row = raise_notification(category="health", severity="warning", title="Open", dedupe_key="t:12")
    r = _client(boss).post(reverse("admin:ops_notifications"), {"notification": row.pk, "action": "reopen"})
    assert r.status_code == 302
    assert AdminNotification.objects.get(pk=row.pk).reopened_count == 0


@pytest.mark.parametrize("model", ["maintenancewindow", "oncallcontact"])
def test_maintenance_and_on_call_admins(boss, limited, model):
    url = reverse(f"admin:monitoring_{model}_changelist")
    assert _client(boss).get(url).status_code == 200
    assert _client(boss).get(url, {"q": "x"}).status_code == 200
    assert _client(boss).get(reverse(f"admin:monitoring_{model}_add")).status_code == 200
    assert _client(limited).get(url).status_code == 403


def test_creating_a_window_and_a_contact_writes_audit_rows(boss):
    c = _client(boss)
    start = timezone.now() + timedelta(hours=1)
    r = c.post(reverse("admin:monitoring_maintenancewindow_add"), {
        "name": "Planned", "starts_at_0": start.strftime("%Y-%m-%d"), "starts_at_1": start.strftime("%H:%M:%S"),
        "ends_at_0": (start + timedelta(hours=2)).strftime("%Y-%m-%d"),
        "ends_at_1": (start + timedelta(hours=2)).strftime("%H:%M:%S"),
        "categories": "health", "reason": "upgrade", "is_active": "on"})
    assert r.status_code == 302
    assert MaintenanceWindow.objects.get(name="Planned").created_by_id == boss.pk
    r = c.post(reverse("admin:monitoring_oncallcontact_add"), {"name": "Sam", "email": "sam@example.test",
                                                               "is_active": "on"})
    assert r.status_code == 302 and OnCallContact.objects.filter(email="sam@example.test").exists()
    assert AuditEvent.objects.filter(action="admin.add").count() >= 2


# ═══ M18.3 and M18.4: Issue record, known issue, run now ══════════════════════════════════════
def test_issue_gets_first_and_last_seen_and_keeps_the_new_fields(db):
    i = Issue.objects.create(title="Checkout 500", error_code="E500", build_commit="abc1234", affected_users=12,
                             impact="Payments page fails")
    assert i.first_seen_at is not None and i.last_seen_at == i.first_seen_at
    i.refresh_from_db()
    assert (i.error_code, i.build_commit, i.affected_users) == ("E500", "abc1234", 12)


def test_issue_admin_lists_filters_and_shows_the_incident_link(boss, limited):
    inc = Incident.objects.create(title="Checkout outage", severity="high")
    i = Issue.objects.create(title="Checkout 500", error_code="E500", incident=inc, affected_users=3)
    c = _client(boss)
    body = c.get(reverse("admin:monitoring_issue_changelist"), {"q": "E500"}).content.decode()
    assert "Checkout 500" in body and reverse("admin:monitoring_incident_change", args=[inc.pk]) in body
    assert c.get(reverse("admin:monitoring_issue_changelist"), {"known_issue__exact": "1"}).status_code == 200
    page = c.get(reverse("admin:monitoring_issue_change", args=[i.pk]))
    assert page.status_code == 200 and b"E500" in page.content
    assert _client(limited).get(reverse("admin:monitoring_issue_changelist")).status_code == 403


def test_mark_known_issue_quiets_the_alert_it_covers(boss):
    OnCallContact.objects.create(name="Dina", email="dina@example.test")
    i = Issue.objects.create(title="Known flake", alert_key="synthetic:flaky")
    r = _client(boss).post(reverse("admin:monitoring_issue_changelist"),
                           {"action": "mark_known_issue", "_selected_action": [i.pk]})
    assert r.status_code == 302
    i.refresh_from_db()
    assert i.known_issue and i.known_active and i.known_until > timezone.now()
    assert AuditEvent.objects.filter(action="admin.action:mark_known_issue").exists()
    mail.outbox.clear()
    row = raise_notification(category="health", severity="critical", title="Flaky again", dedupe_key="synthetic:flaky")
    row.refresh_from_db()
    assert mail.outbox == [] and row.status == "acknowledged" and row.delivery_status == "known_issue"
    # a different key is not quieted
    raise_notification(category="health", severity="critical", title="Other", dedupe_key="synthetic:other")
    assert len(mail.outbox) == 1


def test_an_expired_or_ended_known_issue_no_longer_quiets_alerts(boss):
    i = Issue.objects.create(title="Old", alert_key="k:old", known_issue=True,
                             known_until=timezone.now() - timedelta(minutes=1))
    assert not i.known_active
    row = raise_notification(category="health", severity="warning", title="Old", dedupe_key="k:old")
    assert row.status == "open"
    j = Issue.objects.create(title="Ended", alert_key="k:end", known_issue=True)
    _client(boss).post(reverse("admin:monitoring_issue_changelist"),
                       {"action": "end_known_issue", "_selected_action": [j.pk]})
    j.refresh_from_db()
    assert not j.known_issue and raise_notification(
        category="health", severity="warning", title="x", dedupe_key="k:end").status == "open"


def test_run_now_queues_the_synthetic_task_for_an_authorised_role_and_audits_it(boss):
    url = reverse("admin:monitoring_syntheticcheckresult_run_now")
    with mock.patch("apps.monitoring.tasks.run_synthetic_checks.delay") as delay:
        r = _client(boss).get(url)
    assert r.status_code == 302
    delay.assert_called_once_with(force=True)
    assert AuditEvent.objects.filter(action="monitoring.synthetic_run_now").exists()


def test_run_now_is_refused_without_the_code(db):
    viewer = _staff("ops2-viewer@example.test", perms=["django_admin.access", "system.health"])
    with mock.patch("apps.monitoring.tasks.run_synthetic_checks.delay") as delay:
        r = _client(viewer).get(reverse("admin:monitoring_syntheticcheckresult_run_now"))
    assert r.status_code == 403
    delay.assert_not_called()


def test_the_synthetic_list_shows_the_run_now_button(boss):
    SyntheticCheckResult.objects.create(name="home", passed=True, status_code=200)
    body = _client(boss).get(reverse("admin:monitoring_syntheticcheckresult_changelist")).content.decode()
    assert reverse("admin:monitoring_syntheticcheckresult_run_now") in body


@override_settings(MONITORING_SYNTHETIC_ENABLED=False)
def test_the_task_skips_when_off_but_runs_when_forced(db):
    from apps.monitoring import tasks

    assert tasks.run_synthetic_checks() == {"skipped": True}
    with mock.patch("apps.monitoring.synthetic.get_checks", return_value=[]), \
            mock.patch.object(tasks, "check_error_rate"):
        assert tasks.run_synthetic_checks(force=True) == {}


# ═══ M19.1: CPU, memory, disk ═════════════════════════════════════════════════════════════════
def test_snapshot_reads_real_values_or_none():
    snap = system_resources.snapshot()
    assert set(snap) == {"cpu", "memory", "disk"}
    assert all(v is None or 0 <= v <= 100 for v in snap.values())
    assert snap["disk"] is not None  # shutil.disk_usage always works


def test_values_over_the_threshold_raise_alerts_with_the_right_severity_and_resolve(db):
    rows = system_resources.evaluate(values={"cpu": 50.0, "memory": 92.0, "disk": 97.0})
    by = {r["key"]: r for r in rows}
    assert by["cpu"]["status"] == "ok" and by["memory"]["severity"] == "high" and by["disk"]["severity"] == "critical"
    assert AdminNotification.objects.get(dedupe_key="resource:disk").severity == "critical"
    assert AdminNotification.objects.get(dedupe_key="resource:memory").severity == "high"
    assert not AdminNotification.objects.filter(dedupe_key="resource:cpu").exists()
    system_resources.evaluate(values={"cpu": 10.0, "memory": 40.0, "disk": 50.0})
    assert not AdminNotification.objects.exclude(status="resolved").filter(dedupe_key__startswith="resource:").exists()


def test_an_unreadable_value_is_unknown_and_raises_nothing(db):
    rows = system_resources.evaluate(values={"cpu": None, "memory": None, "disk": None})
    assert {r["status"] for r in rows} == {"unknown"} and AdminNotification.objects.count() == 0


@override_settings(MONITORING_DISK_ALERT_PERCENT=40)
def test_thresholds_come_from_settings(db):
    assert system_resources.thresholds()["disk"] == 40.0
    rows = system_resources.evaluate(values={"cpu": 1.0, "memory": 1.0, "disk": 45.0})
    assert {r["key"]: r["status"] for r in rows}["disk"] == "alert"


def test_the_resource_task_reports_the_values(db):
    from apps.monitoring.tasks import check_system_resources

    with mock.patch.object(system_resources, "snapshot", return_value={"cpu": 5.0, "memory": 6.0, "disk": 7.0}):
        assert check_system_resources() == {"cpu": 5.0, "memory": 6.0, "disk": 7.0}


@pytest.fixture
def _no_probes():
    with mock.patch("apps.core.admin_pages_ops._celery_queues", return_value=[]), \
            mock.patch("apps.core.admin_api_health._live_checks",
                       return_value=[{"name": "Database", "status": "healthy", "message": "PostgreSQL is responding"}]):
        yield


def test_the_health_page_shows_cpu_memory_disk_and_raises_the_alert(boss, limited, _no_probes):
    with mock.patch.object(system_resources, "snapshot", return_value={"cpu": 12.0, "memory": 93.0, "disk": 40.0}):
        body = _client(boss).get(reverse("admin:ops_health")).content.decode()
        assert _client(limited).get(reverse("admin:ops_health")).status_code == 403
    assert "Server resources" in body and "12%" in body and "93%" in body and "Over the limit" in body
    assert AdminNotification.objects.filter(dedupe_key="resource:memory", severity="high").exists()
