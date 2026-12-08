"""CMS review/reject/archive (M7.2b), background admin jobs (M4.4), break-glass (M20.3b) [admin-cp infra2]."""
from datetime import timedelta
from io import StringIO
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts import break_glass, mfa
from apps.accounts.models_mfa import BreakGlassCode, StaffMFA
from apps.analytics.models import SavedReport
from apps.core import admin_cms, admin_jobs, cms  # noqa: F401  (admin_cms registers the CMS admin)
from apps.core.models import AdminJob, AdminNotification, AuditEvent, FeatureFlag
from apps.core.models_cms import CmsBlock

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _env(settings, tmp_path):
    for key in ("cms_console", "analytics_console", "security_console"):
        FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": True})
    cache.clear()
    settings.EXPORT_ROOT = str(tmp_path / "exports")
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


def _staff(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role, is_staff=True)
    c = Client()
    c.force_login(u)
    return c, u


def _audited(action):
    return AuditEvent.objects.filter(action=action).exists()


# ── M7.2b CMS states ─────────────────────────────────────────────────────────
def _block(user):
    b = CmsBlock.objects.create(page="home", key="hero", title="Hero", created_by=user)
    cms.add_version(b, user=user, content_en={"title": "Hi"}, content_ar={"title": "مرحبا"})
    return b


def _post(c, block, action, number=1, **extra):
    return c.post(reverse("admin:core_cmsblock_editor", args=[block.uuid]),
                  {"action": action, "number": number, **extra}, follow=True)


def test_review_reject_with_reason_resubmit_approve_publish():
    c, u = _staff("infra2-a@example.test")
    b = _block(u)
    v = b.versions.get(number=1)
    _post(c, b, "submit")
    v.refresh_from_db()
    assert v.status == "in_review" and _audited("cms.version_submit")
    _post(c, b, "reject")  # no reason: refused
    v.refresh_from_db()
    assert v.status == "in_review"
    r = _post(c, b, "reject", reason="Headline too long")
    v.refresh_from_db()
    assert v.status == "rejected" and v.reject_reason == "Headline too long" and v.rejected_by_id == u.pk
    assert "Headline too long" in r.content.decode()  # shown to the author in the editor
    assert _audited("cms.version_reject")
    _post(c, b, "publish")  # a rejected version cannot go live
    v.refresh_from_db()
    assert v.status == "rejected" and cms.live_version(b) is None
    _post(c, b, "submit")
    v.refresh_from_db()
    assert v.status == "in_review" and v.reject_reason == ""
    _post(c, b, "approve")
    _post(c, b, "publish")
    v.refresh_from_db()
    assert v.status == "published" and cms.live_version(b).pk == v.pk


def test_archive_takes_content_offline_and_restore_brings_it_back():
    c, u = _staff("infra2-b@example.test")
    b = _block(u)
    _post(c, b, "publish")
    v = b.versions.get(number=1)
    assert v.status == "published" and cms.live_version(b)
    _post(c, b, "archive", reason="retired")
    v.refresh_from_db()
    assert v.status == "archived" and v.archived_from == "published"
    assert cms.live_version(b) is None and cms.public_blocks("home", "en") == {}
    assert _audited("cms.version_archive")
    _post(c, b, "publish")  # archived cannot be published directly
    v.refresh_from_db()
    assert v.status == "archived"
    _post(c, b, "unarchive")
    v.refresh_from_db()
    assert v.status == "published" and cms.live_version(b).pk == v.pk and _audited("cms.version_unarchive")


def test_archive_and_restore_a_draft_and_service_rules():
    _c, u = _staff("infra2-c@example.test")
    v = _block(u).versions.get(number=1)
    cms.archive(v, u)
    assert v.status == "archived" and v.archived_from == "draft"
    with pytest.raises(cms.CmsError):
        cms.archive(v, u)
    cms.restore_archived(v, u)
    assert v.status == "draft"
    with pytest.raises(cms.CmsError):
        cms.restore_archived(v, u)
    with pytest.raises(cms.CmsError):
        cms.reject(v, u, "x")  # only in_review can be rejected
    cms.approve(v, u)  # old path draft -> approved still works
    assert v.status == "approved"


def test_editor_shows_new_buttons_and_refuses_a_role_without_the_code():
    c, u = _staff("infra2-d@example.test")
    b = _block(u)
    body = c.get(reverse("admin:core_cmsblock_editor", args=[b.uuid])).content.decode()
    assert 'value="submit"' in body and 'value="archive"' in body
    plain = _staff("infra2-plain@example.test", role="jobseeker")[0]
    assert plain.get(reverse("admin:core_cmsblock_editor", args=[b.uuid])).status_code in (302, 403)
    assert c.get(reverse("admin:core_cmsversion_changelist"), {"status__exact": "in_review"}).status_code == 200


# ── M4.4 background jobs ─────────────────────────────────────────────────────
def _enqueue_via(client_user, kind, params, django_capture_on_commit_callbacks):
    from django.test import RequestFactory

    rf = RequestFactory().post("/admin/x/")
    rf.user = client_user
    with mock.patch("apps.core.tasks.run_admin_job.delay") as delay:
        with django_capture_on_commit_callbacks(execute=True):
            job = admin_jobs.enqueue(kind, params, request=rf)
    return job, delay


def test_report_run_action_queues_job_then_status_and_download(django_capture_on_commit_callbacks):
    c, u = _staff("infra2-e@example.test")
    rep = SavedReport.objects.create(name="Weekly", dashboards=["candidate"], days=30, created_by=u)
    with mock.patch("apps.core.tasks.run_admin_job.delay") as delay:
        with django_capture_on_commit_callbacks(execute=True):
            r = c.post(reverse("admin:analytics_savedreport_changelist"),
                       {"action": "run_in_background", "_selected_action": [rep.pk]})
    job = AdminJob.objects.get()
    assert r.status_code == 302 and r["Location"].endswith(f"/jobs/{job.pk}/")
    delay.assert_called_once_with(job.pk)
    assert job.status == "queued" and _audited("admin_job.queued")
    page = c.get(reverse("admin:admin_job_detail", args=[job.pk]))
    assert page.status_code == 200 and "Queued" in page.content.decode()
    assert c.get(reverse("admin:admin_job_download", args=[job.pk])).status_code == 404  # not done yet
    admin_jobs.run(job.pk)
    job.refresh_from_db()
    assert job.status == "done" and job.file_path and "Weekly" not in open(job.file_path, "rb").read().decode("latin1")
    page = c.get(reverse("admin:admin_job_detail", args=[job.pk]))
    assert "Done" in page.content.decode() and "job-download" in page.content.decode()
    dl = c.get(reverse("admin:admin_job_download", args=[job.pk]))
    assert dl.status_code == 200 and dl["Content-Type"].startswith("text/csv") and b"Weekly" in dl.content
    assert _audited("admin_job.download") and _audited("admin_job.finished")
    assert reverse("admin:admin_jobs") and "Report run" in c.get(reverse("admin:admin_jobs")).content.decode()


def test_job_is_private_to_its_requester_and_needs_the_kind_permission(django_capture_on_commit_callbacks):
    _c1, u1 = _staff("infra2-f@example.test")
    c2, _u2 = _staff("infra2-g@example.test")
    job, _d = _enqueue_via(u1, "segment.preview", {"definition": {"match": "all", "rules": [], "exclude": []}},
                           django_capture_on_commit_callbacks)
    assert c2.get(reverse("admin:admin_job_detail", args=[job.pk])).status_code == 404
    assert c2.get(reverse("admin:admin_job_download", args=[job.pk])).status_code == 404
    lowly = User.objects.create_user(email="infra2-low@example.test", password=None, role="jobseeker", is_staff=True)
    from django.test import RequestFactory

    rf = RequestFactory().post("/x/")
    rf.user = lowly
    with pytest.raises(Exception):
        admin_jobs.enqueue("report.run", {"report_id": 1}, request=rf)
    assert AdminJob.objects.count() == 1


def test_segment_preview_job_returns_count_and_failure_is_recorded(django_capture_on_commit_callbacks):
    _c, u = _staff("infra2-h@example.test")
    job, _d = _enqueue_via(u, "segment.preview",
                           {"definition": {"match": "all", "rules": [{"field": "never_signed_in", "op": "is", "value": True}],
                                           "exclude": []}}, django_capture_on_commit_callbacks)
    admin_jobs.run(job.pk)
    job.refresh_from_db()
    assert job.status == "done" and isinstance(job.result["count"], int) and not job.file_path
    assert admin_jobs.run(job.pk).status == "done"  # a finished job is not run twice
    bad, _d = _enqueue_via(u, "segment.preview", {"definition": {"rules": [{"field": "nope", "op": "is", "value": 1}]}},
                           django_capture_on_commit_callbacks)
    admin_jobs.run(bad.pk)
    bad.refresh_from_db()
    assert bad.status == "failed" and bad.error
    assert AdminNotification.objects.filter(dedupe_key=f"admin_job:{bad.pk}:failed").exists()


def test_big_segment_preview_goes_to_a_job(settings, django_capture_on_commit_callbacks):
    c, u = _staff("infra2-i@example.test")
    settings.SEGMENT_SYNC_USER_LIMIT = 0
    data = {"name": "Recent", "description": "d", "match": "any", "rules": "signed_up within 30", "exclude": "",
            "action": "preview"}
    with mock.patch("apps.core.tasks.run_admin_job.delay"):
        with django_capture_on_commit_callbacks(execute=True):
            r = c.post(reverse("admin:analytics_segment_builder"), data)
    job = AdminJob.objects.get(kind="segment.preview")
    assert r.status_code == 302 and r["Location"].endswith(f"/jobs/{job.pk}/")
    settings.SEGMENT_SYNC_USER_LIMIT = 50000  # small audience: still answered on the page
    r = c.post(reverse("admin:analytics_segment_builder"), data)
    assert r.status_code == 200 and "segment-preview" in r.content.decode()


def test_reconciliation_csv_export_is_a_background_job(django_capture_on_commit_callbacks):
    c, u = _staff("infra2-j@example.test")
    with mock.patch("apps.core.tasks.run_admin_job.delay"):
        with django_capture_on_commit_callbacks(execute=True):
            r = c.get(reverse("admin:payments_reconciliation"), {"export": "csv"})
    job = AdminJob.objects.get(kind="reconciliation.csv")
    assert r.status_code == 302 and r["Location"].endswith(f"/jobs/{job.pk}/")
    admin_jobs.run(job.pk)
    job.refresh_from_db()
    assert job.status == "done"
    dl = c.get(reverse("admin:admin_job_download", args=[job.pk]))
    assert dl.status_code == 200 and dl.content.splitlines()[0]
    analyst = _staff("infra2-k@example.test", role="analyst")[0]
    assert analyst.get(reverse("admin:payments_reconciliation"), {"export": "csv"}).status_code in (302, 403)


def test_expired_job_file_is_refused(settings):
    c, u = _staff("infra2-l@example.test")
    job = AdminJob.objects.create(kind="report.run", requested_by=u, status="done", file_path="/nonexistent",
                                  finished_at=timezone.now() - timedelta(hours=100))
    assert c.get(reverse("admin:admin_job_download", args=[job.pk])).status_code == 404
    assert "expired" in c.get(reverse("admin:admin_job_detail", args=[job.pk])).content.decode().lower()


# ── M20.3b break-glass ───────────────────────────────────────────────────────
def _boss(email="boss-infra2@example.test"):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="candidate")
    u.is_staff = u.is_superuser = True
    u.save(update_fields=["is_staff", "is_superuser"])
    StaffMFA.objects.create(user=u, secret=mfa.new_secret(), confirmed_at=timezone.now())
    return u


def _run_cmd(*args):
    out = StringIO()
    call_command("admin_break_glass", *args, stdout=out)
    return out.getvalue()


def test_command_issues_code_audits_alerts_and_stores_only_a_hash():
    u = _boss()
    out = _run_cmd("--email", u.email, "--minutes", "30", "--reason", "lost phone")
    code = next(line for line in out.splitlines() if line.startswith("bg-"))
    row = BreakGlassCode.objects.get()
    assert code not in row.code_hash and row.code_hash and row.user_id == u.pk
    assert timedelta(minutes=29) < row.expires_at - timezone.now() <= timedelta(minutes=30)
    ev = AuditEvent.objects.get(action="mfa.break_glass_issued")
    assert ev.actor_email == "cli" and ev.reason == "lost phone"
    assert code not in str(ev.after) and code not in str(ev.reason)
    note = AdminNotification.objects.get(category="security", severity="critical")
    assert "issued" in note.title and code not in note.body


def test_command_refuses_non_superadmin_bad_minutes_and_missing_reason():
    plain = User.objects.create_user(email="plain-infra2@example.test", password=None, role="jobseeker", is_staff=True)
    with pytest.raises(CommandError):
        _run_cmd("--email", plain.email, "--reason", "x")
    boss = _boss()
    with pytest.raises(CommandError):
        _run_cmd("--email", boss.email, "--minutes", "500", "--reason", "x")
    with pytest.raises(CommandError):
        _run_cmd("--email", boss.email, "--reason", "   ")
    with pytest.raises(CommandError):
        _run_cmd("--email", "nobody@example.test", "--reason", "x")
    assert not BreakGlassCode.objects.exists()


@override_settings(ADMIN_MFA_REQUIRED=True)
def test_code_skips_the_authenticator_once_inside_the_window():
    u = _boss()
    code, _row = break_glass.issue(u, minutes=30, reason="lost phone")
    c = Client()
    c.force_login(u)
    assert c.get("/admin/").status_code in (302, 200)
    r = c.post("/admin/login/?next=/admin/", {"code": "000000"})
    assert r.status_code == 403  # a wrong code still fails
    r = c.post("/admin/login/?next=/admin/", {"code": code})
    assert r.status_code == 302
    assert c.session[mfa.SESSION_KEY]["uid"] == u.pk
    assert _audited("mfa.break_glass_used")
    assert AdminNotification.objects.filter(title__startswith="Break-glass code used").exists()
    c2 = Client()
    c2.force_login(u)
    assert c2.post("/admin/login/?next=/admin/", {"code": code}).status_code == 403  # one use only
    assert _audited("mfa.break_glass_failed")


@override_settings(ADMIN_MFA_REQUIRED=True)
def test_expired_revoked_and_other_account_codes_do_not_work():
    u, other = _boss(), _boss("other-infra2@example.test")
    code, row = break_glass.issue(u, minutes=5, reason="r")
    assert not break_glass.consume(other, code)  # another account
    BreakGlassCode.objects.filter(pk=row.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert not break_glass.consume(u, code)  # expired
    first, _r1 = break_glass.issue(u, minutes=5, reason="r")
    second, _r2 = break_glass.issue(u, minutes=5, reason="r")  # revokes the first
    assert not break_glass.consume(u, first)
    assert break_glass.consume(u, second) and not break_glass.consume(u, second)
    assert not break_glass.consume(u, "123456")  # an ordinary code is never a break-glass code


def test_security_centre_lists_codes_without_the_code():
    c, u = _staff("infra2-m@example.test")
    boss = _boss()
    code, _row = break_glass.issue(boss, minutes=30, reason="lost phone")
    body = c.get("/admin/security-centre/").content.decode()
    assert "Break-glass codes" in body and boss.email in body and "lost phone" in body and "Active" in body
    assert code not in body
    plain = _staff("infra2-n@example.test", role="jobseeker")[0]
    assert plain.get("/admin/security-centre/").status_code in (302, 403)
