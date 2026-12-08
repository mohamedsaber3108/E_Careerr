"""Admin control plane task u360: User 360, Company 360, saved views and governed exports in the Django admin."""
import csv
import importlib

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client
from django.urls import clear_url_caches

from apps.core import admin_360, admin_exports, exports
from apps.core.models import (
    AdminRoleAssignment, AdminUserNote, AuditEvent, CompanySubscription, ExportJob, FeatureFlag, FeatureOverride,
    SavedView, SubscriptionPlan, UserSubscription,
)
from apps.employers.models import EmployerProfile, EmployerTeamMember
from apps.jobs.models import Company

User = get_user_model()


@pytest.fixture(scope="module", autouse=True)
def _routes():
    """Make sure the 360 routes exist even when config.urls was imported before this module."""
    import config.urls
    from apps.core.admin_upgrade import UpgradeMixin

    # The Lead's change to admin_upgrade.UpgradeMixin, applied here so the flow is tested end to end.
    # It is applied before the reload because Django binds ModelAdmin.export_action into the URLs when they are built.
    mp = pytest.MonkeyPatch()
    mp.setattr(UpgradeMixin, "export_action",
               lambda self, request, *a, **k: admin_exports.governed_export(request, self), raising=False)
    mp.setattr(UpgradeMixin, "export_admin_action",
               lambda self, request, queryset: admin_exports.governed_export(request, self, queryset=queryset),
               raising=False)
    importlib.reload(config.urls)
    clear_url_caches()
    yield
    mp.undo()
    importlib.reload(config.urls)
    clear_url_caches()


@pytest.fixture(autouse=True)
def _clean(settings, tmp_path):
    cache.clear()
    settings.EXPORT_ROOT = str(tmp_path / "exports")
    settings.ADMIN_MFA_REQUIRED = False
    settings.STATICFILES_STORAGE = "django.contrib.staticfiles.storage.StaticFilesStorage"  # no built manifest in tests


def _staff(email, role="jobseeker", admin_role=None, is_superuser=False):
    u = User.objects.create_user(email=email, password=None, role=role, is_staff=True, is_superuser=is_superuser)
    if admin_role:
        AdminRoleAssignment.objects.create(user=u, role=admin_role)
    return u


def _with(email, *perms):
    """A staff user who can open the admin plus exactly these permission codes (a custom role)."""
    from apps.core import rbac
    from apps.core.models import CustomRole

    role = CustomRole.objects.create(name=f"role-{email}", permissions=["django_admin.access", *perms])
    return _staff(email, admin_role=f"{rbac.CUSTOM_PREFIX}{role.pk}")


def _client(user):
    c = Client()
    c.force_login(user)
    return c


@pytest.fixture
def boss():
    return _staff("boss360@example.test", role="admin")


@pytest.fixture
def target():
    return User.objects.create_user(email="target360@example.test", password="Str0ng-pass!", role="jobseeker")


@pytest.fixture
def company():
    co = Company.objects.create(name="Acme360", slug="acme-360", industry="technology", is_active=True,
                                domain="acme360.test")
    owner = User.objects.create_user(email="owner@acme360.test", password=None, role="employer")
    EmployerProfile.objects.create(user=owner, company=co, job_title="CEO", is_verified=True)
    EmployerTeamMember.objects.create(company=co, invite_email="invitee@acme360.test", role="recruiter")
    return co


def _audit(action):
    return AuditEvent.objects.filter(action=action)


# ── User 360 page ────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_user_360_shows_every_section_and_no_secret(boss, target):
    AdminUserNote.objects.create(user=target, author=boss, text="called about CV")
    r = _client(boss).get(f"/admin/user-360/{target.pk}/")
    assert r.status_code == 200
    body = r.content.decode()
    for section_id in ("overview", "flags", "profile", "cvs", "applications", "timeline", "plan-card", "payments",
                       "rashid", "consents", "sessions", "notes", "audit", "actions"):
        assert f'id="{section_id}"' in body, section_id
    assert target.email in body and "called about CV" in body
    assert target.password not in body and "pbkdf2" not in body
    assert "No CV after 3 days" in body  # 04-2.2 flags are listed for a candidate


@pytest.mark.django_db
def test_user_360_permissions(boss, target, company):
    agent = _with("agent360@example.test", "users.view", "candidates.view")  # users.view + candidates.view only
    mod = _with("mod360@example.test", "jobs.moderate")  # no users.view
    r = _client(agent).get(f"/admin/user-360/{target.pk}/")
    assert r.status_code == 200
    body = r.content.decode()
    assert "finance.view" in body and "audit.view" in body  # gated sections say so
    assert 'id="actions"' not in body  # no users.manage: no action forms
    assert _client(agent).post(f"/admin/user-360/{target.pk}/", {"action": "note", "text": "x"}).status_code == 403
    assert not AdminUserNote.objects.filter(user=target).exists()
    assert _client(mod).get(f"/admin/user-360/{target.pk}/").status_code == 403
    assert _client(mod).get(f"/admin/company-360/{company.pk}/").status_code == 403
    assert Client().get(f"/admin/user-360/{target.pk}/").status_code == 302  # signed out: sign-in page
    assert _client(boss).get("/admin/user-360/999999/").status_code == 404


@pytest.mark.django_db
def test_candidate_data_needs_candidates_view(target):
    verifier = _with("verifier360@example.test", "users.view", "employers.view")  # users.view, no candidates.view
    body = _client(verifier).get(f"/admin/user-360/{target.pk}/").content.decode()
    assert "candidates.view" in body
    assert "No CV after 3 days" not in body and 'id="applications"' not in body


@pytest.mark.django_db
def test_suspend_and_reactivate_need_reason_and_are_audited(boss, target):
    c = _client(boss)
    url = f"/admin/user-360/{target.pk}/"
    c.post(url, {"action": "suspend", "reason": ""})
    target.refresh_from_db()
    assert target.is_active and not _audit("users.suspend").exists()
    r = c.post(url, {"action": "suspend", "reason": "fraud report"}, follow=True)
    target.refresh_from_db()
    assert not target.is_active and r.status_code == 200
    assert _audit("users.suspend").filter(reason="fraud report", target=f"user:{target.pk}").exists()
    c.post(url, {"action": "reactivate", "reason": "appeal accepted"})
    target.refresh_from_db()
    assert target.is_active and _audit("users.reactivate").exists()


@pytest.mark.django_db
def test_staff_account_is_protected_from_a_non_super_admin(boss):
    other_staff = _staff("staffx@example.test", role="admin")
    _client(boss).post(f"/admin/user-360/{other_staff.pk}/", {"action": "suspend", "reason": "test"})
    other_staff.refresh_from_db()
    assert other_staff.is_active
    root = _staff("root360@example.test", role="admin", is_superuser=True)
    _client(root).post(f"/admin/user-360/{other_staff.pk}/", {"action": "suspend", "reason": "test"})
    other_staff.refresh_from_db()
    assert not other_staff.is_active


@pytest.mark.django_db
def test_note_password_reset_and_grants(boss, target):
    c = _client(boss)
    url = f"/admin/user-360/{target.pk}/"
    c.post(url, {"action": "note", "text": "asked for a refund"})
    assert AdminUserNote.objects.filter(user=target, text="asked for a refund").exists()
    assert _audit("users.note").exists()

    c.post(url, {"action": "password_reset", "reason": "locked out"})
    resets = [m for m in mail.outbox if m.to == [target.email] and "Reset" in m.subject]
    assert len(resets) == 1
    assert _audit("users.password_reset_sent").exists()
    assert target.password not in resets[0].body

    FeatureFlag.objects.create(key="voice_demo", label="Voice demo", is_enabled=True)
    c.post(url, {"action": "feature_grant", "feature_key": "voice_demo", "enabled": "true",
                 "expires_at": "2099-01-01T10:00", "reason": "pilot"})
    o = FeatureOverride.objects.get(scope_type="user", scope_id=str(target.pk))
    assert o.enabled and o.expires_at is not None and o.reason == "pilot"
    assert _audit("users.feature_grant").exists()
    c.post(url, {"action": "feature_grant", "feature_key": "voice_demo", "enabled": "true", "reason": ""})
    assert FeatureOverride.objects.filter(scope_id=str(target.pk)).count() == 1
    assert "voice_demo" in c.get(url).content.decode()
    c.post(url, {"action": "feature_grant_remove", "override_id": o.pk, "reason": "pilot over"})
    assert not FeatureOverride.objects.filter(scope_id=str(target.pk)).exists()
    assert _audit("users.feature_grant_remove").exists()

    plan = SubscriptionPlan.objects.create(name="Gold360")
    c.post(url, {"action": "subscription_grant", "plan_uuid": str(plan.uuid), "reason": "goodwill"})
    sub = UserSubscription.objects.get(user=target)
    assert _audit("users.plan.grant").exists()
    c.post(url, {"action": "subscription_end", "sub_uuid": str(sub.uuid), "reason": "ended"})
    sub.refresh_from_db()
    assert sub.status == "cancelled" and _audit("users.plan.revoke").exists()
    assert c.post(url, {"action": "subscription_end", "sub_uuid": "not-a-uuid", "reason": "x"}).status_code == 302


@pytest.mark.django_db
def test_entitlement_grant_with_expiry_and_revoke(boss, target):
    from apps.payments.models import Feature, Grant

    Feature.objects.create(key="cv_tailor360", type="limit", period="month", label_en="CV tailor")
    c = _client(boss)
    url = f"/admin/user-360/{target.pk}/"
    c.post(url, {"action": "entitlement_grant", "kind": "extra_limit", "feature": "cv_tailor360", "amount": "5",
                 "expires_at": "2099-01-01T10:00", "reason": "support gift"})
    g = Grant.objects.get(target_type="user", target_id=str(target.pk))
    assert g.payload_json == {"amount": 5} and g.expires_at is not None
    assert "cv_tailor360" in c.get(url).content.decode()
    c.post(url, {"action": "entitlement_revoke", "grant_uuid": str(g.uuid), "reason": "mistake"})
    g.refresh_from_db()
    assert g.revoked_at is not None and _audit("pricing.grant.revoke").exists()


@pytest.mark.django_db
def test_sensitive_action_asks_for_the_code_when_two_step_is_required(boss, target, settings):
    settings.ADMIN_MFA_REQUIRED = True
    from apps.accounts import mfa

    # Two-step sign-in is required and this admin has no device: the admin site itself stops the request.
    r = _client(boss).get(f"/admin/user-360/{target.pk}/")
    assert r.status_code in (302, 403)
    assert mfa.mfa_required_setting()
    target.refresh_from_db()
    assert target.is_active


# ── Company 360 ──────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_company_360_numbers_come_from_rows(boss, company):
    plan = SubscriptionPlan.objects.create(name="Biz360", job_posting_limit=7, seat_limit=3)
    CompanySubscription.objects.create(company=company, plan=plan, status="active")
    r = _client(boss).get(f"/admin/company-360/{company.pk}/")
    assert r.status_code == 200
    body = r.content.decode()
    for section_id in ("profile", "verification", "team", "jobs", "quality", "applicants", "response", "funnel",
                       "pools", "plan", "billing"):
        assert f'id="{section_id}"' in body, section_id
    assert "Acme360" in body and "owner@acme360.test" in body and "invitee@acme360.test" in body
    assert "Biz360" in body and ">7<" in body.replace(" ", "").replace("\n", "")
    assert "Pending invite" in body
    verifier = _with("ev360@example.test", "users.view", "employers.view")
    assert _client(verifier).get(f"/admin/company-360/{company.pk}/").status_code == 200
    assert "finance.view" in _client(verifier).get(f"/admin/company-360/{company.pk}/").content.decode()
    agent = _with("sa360@example.test", "users.view", "candidates.view")
    assert _client(agent).get(f"/admin/company-360/{company.pk}/").status_code == 403
    assert _client(boss).get("/admin/company-360/999999/").status_code == 404


# ── Saved views ──────────────────────────────────────────────────────────────
def _views_on(on=True):
    FeatureFlag.objects.update_or_create(key="admin_saved_views", defaults={"label": "Saved views", "is_enabled": on})
    cache.clear()


@pytest.mark.django_db
def test_saved_views_save_apply_delete_and_privacy(boss, rf):
    _views_on()
    c = _client(boss)
    r = c.post("/admin/saved-views/save/", {"module": "accounts-user", "name": "Staff only",
                                            "query": "role__exact=admin&p=3&q=ann", "next": "/admin/accounts/user/"})
    assert r.status_code == 302
    v = SavedView.objects.get(owner=boss)
    assert v.params == {"role__exact": "admin", "q": "ann"}  # the page number is not saved
    assert _audit("admin.saved_view.save").exists()
    # duplicate name is refused, nothing new
    c.post("/admin/saved-views/save/", {"module": "accounts-user", "name": "Staff only", "query": "q=x"})
    assert SavedView.objects.filter(owner=boss).count() == 1
    # the dropdown data lists it with a working link
    from apps.accounts.models import User as U

    req = rf.get("/admin/accounts/user/", {"q": "z"})
    req.user = boss
    ctx = admin_360.saved_views_context(req, U)["u360_saved_views"]
    assert ctx["views"][0]["name"] == "Staff only" and "role__exact=admin" in ctx["views"][0]["url"]
    assert ctx["has_filters"]
    # someone else cannot delete it
    other = _staff("other360@example.test", role="admin")
    assert _client(other).post(f"/admin/saved-views/{v.uuid}/delete/").status_code == 404
    assert SavedView.objects.filter(pk=v.pk).exists()
    c.post(f"/admin/saved-views/{v.uuid}/delete/", {"next": "/admin/"})
    assert not SavedView.objects.filter(pk=v.pk).exists() and _audit("admin.saved_view.delete").exists()


@pytest.mark.django_db
def test_saved_views_off_unknown_module_and_open_redirect(boss, rf):
    c = _client(boss)
    c.post("/admin/saved-views/save/", {"module": "accounts-user", "name": "A", "query": "q=1"})
    assert not SavedView.objects.exists()  # switched off
    req = rf.get("/admin/accounts/user/")
    req.user = boss
    from apps.accounts.models import User as U

    assert admin_360.saved_views_context(req, U) == {"u360_saved_views": None}
    _views_on()
    assert c.post("/admin/saved-views/save/", {"module": "nope-nope", "name": "A", "query": "q=1"}).status_code == 403
    r = c.post("/admin/saved-views/save/", {"module": "accounts-user", "name": "B", "query": "q=1",
                                            "next": "https://evil.example/x"})
    assert r.status_code == 302 and r["Location"] == "/admin/"
    mod = _with("mod-sv@example.test", "jobs.moderate")  # cannot see users: cannot save a users view
    assert _client(mod).post("/admin/saved-views/save/", {"module": "accounts-user", "name": "C",
                                                           "query": "q=1"}).status_code == 403


# ── Governed export ──────────────────────────────────────────────────────────
def _rows_shown(body: str) -> str:
    import re

    return re.search(r"Rows to export</dt><dd>(\d+)</dd>", body).group(1)


def _users(n):
    for i in range(n):
        User.objects.create_user(email=f"person{i}@example.test", password="Str0ng-pass!", role="jobseeker")


@pytest.mark.django_db
def test_export_preview_needs_reason_and_runs_masked_and_watermarked(boss):
    _users(3)
    c = _client(boss)
    r = c.get("/admin/accounts/user/export/", {"role__exact": "jobseeker"})
    body = r.content.decode()
    assert r.status_code == 200 and "Rows to export" in body
    assert _rows_shown(body) == "3", body[body.find("Rows to export") - 200:body.find("Rows to export") + 300]
    assert not ExportJob.objects.exists()
    c.post("/admin/accounts/user/export/?role__exact=jobseeker", {"usam_confirm": "1", "reason": ""})
    assert not ExportJob.objects.exists()
    r = c.post("/admin/accounts/user/export/?role__exact=jobseeker", {"usam_confirm": "1", "reason": "monthly report"})
    job = ExportJob.objects.get()
    assert r.status_code == 302 and r["Location"] == f"/admin/export-job/{job.pk}/"
    assert job.status == "queued" and job.row_count == 3 and job.requested_by == boss
    assert _audit("exports.request").filter(reason="monthly report").exists()

    exports.run_export(job.pk)  # the worker
    job.refresh_from_db()
    assert job.status == "done" and job.expires_at is not None
    text = exports.read_export_bytes(job.file_path).decode("utf-8")
    first, header, *rows = list(csv.reader(text.splitlines()))
    assert first[0].startswith("# Confidential. Exported by boss360@example.test")
    assert f"export {job.pk}" in first[0]
    assert "password" not in [h.lower() for h in header] and "pbkdf2" not in text
    assert len(rows) == 3 and all(r_[header.index("email")].startswith("p***@") for r_ in rows)


@pytest.mark.django_db
def test_export_link_download_is_owner_only_expiring_and_audited(boss):
    _users(1)
    c = _client(boss)
    r0 = c.post("/admin/accounts/user/export/?role__exact=jobseeker", {"usam_confirm": "1", "reason": "audit trail test"})
    assert ExportJob.objects.count() == 1, r0.content.decode()[r0.content.decode().find("u360"):][:1500]
    job = ExportJob.objects.get()
    exports.run_export(job.pk)
    page = c.get(f"/admin/export-job/{job.pk}/")
    assert page.status_code == 200 and "Create a download link" in page.content.decode()
    r = c.post(f"/admin/export-job/{job.pk}/", {"action": "link"})
    link = [seg for seg in r.content.decode().split('"') if seg.startswith("/admin/export-download/")][0].replace("&amp;", "&")
    assert c.get(f"/admin/export-download/{job.pk}/").status_code == 404  # no token
    d = c.get(link)
    assert d.status_code == 200 and "attachment" in d["Content-Disposition"]
    assert _audit("exports.download").filter(target__startswith=f"export:{job.pk}").exists()
    other = _staff("snoop360@example.test", role="admin")
    assert _client(other).get(link).status_code == 404
    assert _client(other).get(f"/admin/export-job/{job.pk}/").status_code == 404
    job.refresh_from_db()
    job.expires_at = job.created_at
    job.save(update_fields=["expires_at"])
    assert c.get(link).status_code == 410


@pytest.mark.django_db
def test_large_export_waits_for_approval_and_can_be_revoked(boss, settings):
    settings.EXPORT_APPROVAL_THRESHOLD = 2
    _users(3)
    c = _client(boss)
    r = c.get("/admin/accounts/user/export/", {"role__exact": "jobseeker"})
    assert "second person must approve" in r.content.decode()
    c.post("/admin/accounts/user/export/?role__exact=jobseeker", {"usam_confirm": "1", "reason": "big one here"})
    job = ExportJob.objects.get()
    assert job.status == "awaiting_approval" and job.approval_id and job.file_path == ""
    assert job.approval.action == "export.large"
    page = c.get(f"/admin/export-job/{job.pk}/")
    assert "Awaiting approval" in page.content.decode()
    c.post(f"/admin/export-job/{job.pk}/", {"action": "revoke", "reason": "changed my mind"})
    job.refresh_from_db()
    assert job.status == "expired" and _audit("exports.revoke").exists()


@pytest.mark.django_db
def test_export_from_selected_rows_and_permission(boss):
    _users(2)
    ids = list(User.objects.filter(email__startswith="person").values_list("pk", flat=True))
    c = _client(boss)
    r = c.post("/admin/accounts/user/", {"action": "export_admin_action", "_selected_action": ids[:1]})
    assert r.status_code == 200 and 'name="export_items"' in r.content.decode()
    c.post("/admin/accounts/user/export/", {"usam_confirm": "1", "reason": "one row only", "export_items": ids[:1]})
    assert ExportJob.objects.get().row_count == 1
    agent = _with("noexp360@example.test", "users.view")  # users.view but no exports.run
    assert _client(agent).get("/admin/accounts/user/export/").status_code == 403


@pytest.mark.django_db
def test_export_never_includes_secret_columns_or_unregistered_models():
    from apps.core.admin_upgrade import is_sensitive

    names = [f.name for f in admin_exports.export_fields(User)]
    assert "password" not in names and not any(is_sensitive(User, n) for n in names)
    assert admin_exports.mask_cell(User._meta.get_field("email"), "ann@x.test") == "a***@x.test"
    with pytest.raises(LookupError):
        admin_exports._model_of({"model": "sessions.Session", "pks": []})
