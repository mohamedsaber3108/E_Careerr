"""Admin control plane, analytics part of the AI task: segment samples/history/refresh (10.4), win-back estimate and
margin (10.5), report builder with governed export (10.6)."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.analytics import admin as _analytics_admin  # noqa: F401  (registers the admin pages)
from apps.analytics import report_builder, segments, winback
from apps.analytics.models import ReportRun, SavedReport, Segment, SegmentSnapshot, WinbackDraft, WinbackTarget
from apps.core import exports
from apps.core.models import AuditEvent, ExportJob

User = get_user_model()
pytestmark = pytest.mark.django_db
REFUSED = (302, 403)


@pytest.fixture(autouse=True)
def _setup(settings, tmp_path):
    from apps.core.models import FeatureFlag

    FeatureFlag.objects.update_or_create(key="analytics_console", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    settings.EXPORT_ROOT = str(tmp_path / "exports")
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


def _staff(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role, is_staff=True)
    c = Client()
    c.force_login(u)
    return c, u


def _people(n, role="jobseeker"):
    return [User.objects.create_user(email=f"person{i}-{role}@example.test", password=None, role=role)
            for i in range(n)]


def _audited(action):
    return AuditEvent.objects.filter(action=action).exists()


# ── 10.4 segments ─────────────────────────────────────────────────────────────
def _segment():
    return Segment.objects.create(name="Seekers", definition={"match": "all", "rules": [
        {"field": "role", "op": "is", "value": "jobseeker"}]})


def test_sample_is_ten_masked_records():
    _people(14)
    rows = segments.sample(_segment().definition)
    assert len(rows) == 10
    assert all("***@" in r["email"] and "person" not in r["email"] for r in rows)


def test_builder_page_shows_sample_history_and_exact_label_and_refresh_is_audited():
    c, _u = _staff("seg-a@example.test")
    _people(3)
    seg = _segment()
    page = c.get(reverse("admin:analytics_segment_builder") + f"?id={seg.pk}").content.decode()
    assert "segment-sample" in page and "segment-history" in page and "Exact count" in page
    assert "person0" not in page  # masked
    r = c.post(reverse("admin:analytics_segment_builder"), {
        "id": seg.pk, "action": "refresh", "name": seg.name, "description": "", "match": "all",
        "rules": "role is \"jobseeker\"", "exclude": "", "refresh_schedule": "daily"})
    assert r.status_code == 302
    snap = SegmentSnapshot.objects.get(segment=seg)
    assert snap.count == 3 and snap.trigger == "manual" and _audited("analytics.segment.refresh")
    again = c.get(reverse("admin:analytics_segment_builder") + f"?id={seg.pk}").content.decode()
    assert "Cached count" in again  # second view of the same count comes from the cache


def test_sample_hidden_for_a_role_without_users_view():
    c, _u = _staff("seg-b@example.test", role="jobseeker")
    from apps.core.models import AdminRoleAssignment

    AdminRoleAssignment.objects.create(user=_u, role="analyst")  # reports.view only
    seg = _segment()
    page = c.get(reverse("admin:analytics_segment_builder") + f"?id={seg.pk}")
    assert page.status_code == 200 and b"cannot look up users" in page.content


def test_scheduled_refresh_runs_only_when_due():
    from apps.analytics.tasks import refresh_due_segments

    _people(2)
    seg = _segment()
    assert refresh_due_segments() == 0  # schedule is "none"
    seg.refresh_schedule = "daily"
    seg.save()
    assert refresh_due_segments() == 1
    assert refresh_due_segments() == 0  # just refreshed
    Segment.objects.filter(pk=seg.pk).update(last_refreshed_at=timezone.now() - timedelta(days=2))
    assert refresh_due_segments() == 1
    assert SegmentSnapshot.objects.filter(segment=seg, trigger="scheduled").count() == 2


def test_celery_beat_has_the_segment_refresh():
    from config.celery import app

    assert any(v["task"] == "apps.analytics.tasks.refresh_due_segments" for v in app.conf.beat_schedule.values())


# ── 10.5 win-back estimate and margin ─────────────────────────────────────────
def test_no_estimate_without_past_runs_and_page_says_so():
    c, _u = _staff("wb-a@example.test")
    est = winback.return_estimate("inactive_candidates")
    assert est["probability"] is None and est["confidence"] == "none"
    page = c.get(reverse("admin:analytics_winback")).content.decode()
    assert "winback-estimates" in page and "No estimate yet" in page


def test_estimate_from_past_returns_is_labelled_with_confidence_and_interval():
    now = timezone.now()
    d = WinbackDraft.objects.create(kind="inactive_candidates", subject_en="s", body_en="b", subject_ar="س",
                                    body_ar="ب", status="done", approved_at=now - timedelta(days=20))
    users = _people(40)
    for i, u in enumerate(users):
        WinbackTarget.objects.create(draft=d, user=u, group="send", status="sent")
        if i < 10:  # 10 of 40 came back
            User.objects.filter(pk=u.pk).update(last_login=now - timedelta(days=1))
    est = winback.return_estimate("inactive_candidates", now)
    assert est["label"] == "estimate" and est["probability"] == 0.25 and est["sample"] == 40
    assert est["low"] < 0.25 < est["high"] and est["confidence"] == "medium"
    assert "estimate" in est["explanation"]
    m = winback.margin_impact("inactive_candidates", 100, est)
    assert m["expected_returns"] == 25.0 and m["revenue_minor"] is None and "visit" in m["note"]


def test_margin_for_payer_groups_uses_real_payments_and_a_what_if_discount():
    est = {"probability": 0.2}
    m = winback.margin_impact("lapsed_payers", 50, est, 10)
    assert m["revenue_minor"] is None and "no successful payments" in m["note"]
    from apps.payments import models as pm

    class _Avg:
        pass

    from unittest import mock

    with mock.patch.object(winback, "average_payment_minor", return_value=20000):
        m = winback.margin_impact("lapsed_payers", 50, est, 10)
    assert m["expected_returns"] == 10.0 and m["revenue_minor"] == 200000
    assert m["discount_minor"] == 20000 and m["net_minor"] == 180000
    assert winback.margin_impact("lapsed_payers", 50, est, 900)["discount_percent"] == 50.0  # capped


# ── 10.6 report builder ───────────────────────────────────────────────────────
def test_builder_page_200_and_refused_without_role():
    c, _u = _staff("rb-a@example.test")
    assert c.get(reverse("admin:analytics_report_builder")).status_code == 200
    assert c.get(reverse("admin:analytics_report_builder") + "?dataset=payments").status_code == 200
    p, _ = _staff("rb-plain@example.test", role="jobseeker")
    assert p.get(reverse("admin:analytics_report_builder")).status_code in REFUSED
    assert p.post(reverse("admin:analytics_report_builder"), {"action": "preview"}).status_code in REFUSED


def test_grouped_preview_has_a_chart_and_real_numbers():
    c, _u = _staff("rb-b@example.test")
    _people(3)
    _people(2, role="employer")
    r = c.post(reverse("admin:analytics_report_builder"), {
        "action": "preview", "dataset": "users", "group_by": "role", "metrics": ["count"], "days": 30, "chart": "bar"})
    page = r.content.decode()
    assert r.status_code == 200 and "report-result" in page and "<canvas" in page
    built = report_builder.build({"dataset": "users", "group_by": "role", "metrics": ["count"], "days": 30})
    assert dict((row[0], row[1]) for row in built["rows"])["jobseeker"] >= 3
    assert any("Number of user accounts" in d for d in built["definitions"])


def test_detail_report_masks_email_and_bad_choices_are_refused():
    _people(1)
    built = report_builder.build({"dataset": "users", "columns": ["id", "email"], "days": 30})
    assert all("***@" in row[1] for row in built["rows"])
    for bad in ({"dataset": "nope"}, {"dataset": "users", "group_by": "password"},
                {"dataset": "users", "group_by": "role"}, {"dataset": "users", "columns": ["password"]},
                {"dataset": "users", "columns": ["id"], "chart": "bar"}):
        with pytest.raises(report_builder.ReportError):
            report_builder.clean_spec(bad)
    c, _u = _staff("rb-c@example.test")
    r = c.post(reverse("admin:analytics_report_builder"), {"action": "preview", "dataset": "users", "group_by": "password"})
    assert b"not valid" in r.content


def test_dataset_without_permission_is_refused():
    from apps.core.models import AdminRoleAssignment

    c, u = _staff("rb-d@example.test", role="jobseeker")
    AdminRoleAssignment.objects.create(user=u, role="analyst")  # reports.view, but not finance.view
    r = c.post(reverse("admin:analytics_report_builder"), {
        "action": "preview", "dataset": "payments", "group_by": "status", "metrics": ["count"], "days": 30})
    assert r.status_code in REFUSED


def test_save_template_is_audited():
    c, _u = _staff("rb-e@example.test")
    r = c.post(reverse("admin:analytics_report_builder"), {
        "action": "save", "name": "Users by role", "dataset": "users", "group_by": "role", "metrics": ["count"],
        "days": 30, "chart": "bar"})
    assert r.status_code == 302
    assert SavedReport.objects.get(name="Users by role").spec["group_by"] == "role"
    assert _audited("analytics.report.save")


def test_export_through_the_governed_export_then_pdf_and_history():
    c, u = _staff("rb-f@example.test")
    _people(3)
    body = {"action": "export", "dataset": "users", "group_by": "role", "metrics": ["count"], "days": 30,
            "chart": "bar", "title": "Users by role"}
    assert b"reason" in c.post(reverse("admin:analytics_report_builder"), body).content.lower()  # reason needed
    assert not ReportRun.objects.exists()
    r = c.post(reverse("admin:analytics_report_builder"), {**body, "reason": "monthly review"})
    assert r.status_code == 302
    run = ReportRun.objects.get()
    job = run.export_job
    assert job.kind == "report_users" and _audited("exports.request")
    exports.run_export(job.pk)  # the worker's step
    job.refresh_from_db()
    assert job.status == "done" and job.row_count >= 1
    text = exports.read_export_bytes(job.file_path).decode("utf-8")  # files are encrypted at rest (spec 21.2)
    assert text.startswith("# Confidential. Exported by")  # watermark of the governed export
    page = c.get(reverse("admin:analytics_report_builder")).content.decode()
    assert "report-history" in page and "Users by role" in page and "done" in page
    pdf = c.post(reverse("admin:analytics_report_pdf", args=[run.pk]))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert AuditEvent.objects.filter(action="exports.download", target__startswith=f"export:{job.pk}").exists()
    other, _ = _staff("rb-g@example.test")
    assert other.post(reverse("admin:analytics_report_pdf", args=[run.pk])).status_code == 404  # owner only


def test_report_export_kind_carries_the_dataset_permission():
    assert exports.KINDS["report_payments"][0] == "finance.view"
    assert exports.KINDS["report_users"][0] == "users.view"
    # the kind decides the dataset even if the params say another one
    q = exports.KINDS["report_users"][1]({"spec": {"dataset": "payments", "group_by": "role", "metrics": ["count"]}})
    assert q.built["spec"]["dataset"] == "users"
