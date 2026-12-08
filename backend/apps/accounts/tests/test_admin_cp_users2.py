"""Admin control plane, users2: PII masking (M5.1b), verify e-mail (M5.2b), merge duplicates (M5.2c),
audit panel (01-4.2b) and the saved theme (01-1.1g)."""
import json

import pytest
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.urls import reverse

from apps.accounts import admin_merge
from apps.core import approvals
from apps.core.admin_pii import mask_value
from apps.core.models import AdminRoleAssignment, AdminUserNote, ApprovalRequest, AuditEvent, StaffUiPreference

User = get_user_model()
USERS = "admin:accounts_user_changelist"


@pytest.fixture(autouse=True)
def _plain_static():
    with override_settings(STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage"):
        yield


def _staff(email, *, assign=None):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role="admin" if not assign else "jobseeker")
    u.is_staff = True
    u.save(update_fields=["is_staff"])
    if assign:
        AdminRoleAssignment.objects.create(user=u, role=assign, granted_by=u)
    return u


def _client(u):
    c = Client()
    c.force_login(u)
    return c


@pytest.fixture
def boss(db):
    return _staff("boss@example.test")


@pytest.fixture
def boss2(db):
    return _staff("boss2@example.test")


@pytest.fixture
def agent(db):
    """Holds users.view only (no users.manage)."""
    return _staff("agent@example.test", assign="support_agent")


@pytest.fixture
def dup(db):
    return User.objects.create_user(email="dup.person@example.test", password="Str0ng-pass-123!", role="jobseeker")


@pytest.fixture
def keep(db):
    return User.objects.create_user(email="keep.person@example.test", password="Str0ng-pass-123!", role="jobseeker")


def _act(c, action, pks, reason="because", **extra):
    return c.post(reverse(USERS), {"action": action, "_selected_action": [str(p) for p in pks], "reason": reason,
                                   "usam_bulk_confirmed": "1", **extra}, follow=True)


# ── M5.1b masking ─────────────────────────────────────────────────────────────
def test_mask_value():
    assert mask_value("alice@domain.com") == "a***@d***.com"
    assert mask_value("+201001234567").endswith("67") and "1001" not in mask_value("+201001234567")
    assert mask_value("12 Nile Street") == "1***"
    assert mask_value("") == "-" and mask_value(None) == "-"


@pytest.mark.django_db
def test_list_masks_email_for_viewer_without_manage(agent, dup):
    resp = _client(agent).get(reverse(USERS))
    assert resp.status_code == 200
    body = resp.content.decode()
    assert "dup.person@example.test" not in body
    assert "d***@e***.test" in body
    assert "security/reveal/" in body


@pytest.mark.django_db
def test_manager_sees_full_email_without_reveal_column(boss, dup):
    body = _client(boss).get(reverse(USERS)).content.decode()
    assert "dup.person@example.test" in body
    assert "security/reveal/" not in body


@pytest.mark.django_db
def test_reveal_is_audited_and_scoped(agent, dup):
    c = _client(agent)
    url = reverse("admin:usam_pii_reveal")
    resp = c.get(url, {"model": "accounts.User", "pk": dup.pk, "field": "email"})
    assert resp.status_code == 200 and "dup.person@example.test" in resp.content.decode()
    row = AuditEvent.objects.filter(action="admin.pii_reveal", actor=agent).first()
    assert row and row.target == f"accounts.User:{dup.pk}"
    # not a personal-detail column, an unlisted column and a model without view rights are refused
    assert c.get(url, {"model": "accounts.User", "pk": dup.pk, "field": "password"}).status_code == 403
    assert c.get(url, {"model": "core.AuditEvent", "pk": 1, "field": "actor_email"}).status_code == 403
    assert c.get(url, {"model": "nope.Nope", "pk": 1, "field": "email"}).status_code == 403


@pytest.mark.django_db
def test_reveal_needs_login():
    resp = Client().get(reverse("admin:usam_pii_reveal"), {"model": "accounts.User", "pk": 1, "field": "email"})
    assert resp.status_code in (302, 403)


# ── M5.2b verify / unverify ───────────────────────────────────────────────────
@pytest.mark.django_db
def test_verify_and_unverify_email_audited(boss, dup):
    from allauth.account.models import EmailAddress

    c = _client(boss)
    _act(c, "verify_email", [dup.pk], reason="id checked by phone")
    assert EmailAddress.objects.get(user=dup, email=dup.email).verified is True
    row = AuditEvent.objects.get(action="users.verify_email", target=f"user:{dup.pk}")
    assert row.reason == "id checked by phone" and row.after == {"email_verified": True}
    _act(c, "unverify_email", [dup.pk], reason="bounced")
    assert EmailAddress.objects.get(user=dup, email=dup.email).verified is False
    assert AuditEvent.objects.filter(action="users.unverify_email", target=f"user:{dup.pk}").exists()


@pytest.mark.django_db
def test_verify_needs_reason(boss, dup):
    from allauth.account.models import EmailAddress

    _act(_client(boss), "verify_email", [dup.pk], reason="")
    assert not EmailAddress.objects.filter(user=dup).exists()


@pytest.mark.django_db
def test_verify_refused_without_manage(agent, dup):
    from allauth.account.models import EmailAddress

    _act(_client(agent), "verify_email", [dup.pk])
    assert not EmailAddress.objects.filter(user=dup).exists()


# ── M5.2c merge ───────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_merge_preview_then_approval_then_move(boss, boss2, dup, keep):
    from allauth.account.models import EmailAddress

    AdminUserNote.objects.create(user=dup, author=boss, text="old note")
    EmailAddress.objects.create(user=dup, email=dup.email, primary=True, verified=True)
    c = _client(boss)
    # first post = dry run: counts shown, nothing saved, no approval yet
    resp = _act(c, "merge_into", [dup.pk], reason="same person", merge_into=keep.email)
    body = resp.content.decode()
    assert "Merge preview" in body and "core.AdminUserNote: 1" in body and "account.EmailAddress: 1" in body
    assert not ApprovalRequest.objects.exists()
    assert AdminUserNote.objects.get(text="old note").user_id == dup.pk
    # confirm = approval request
    _act(c, "merge_into", [dup.pk], reason="same person", merge_into=keep.email, usam_merge_confirmed="1")
    req = ApprovalRequest.objects.get(action=admin_merge.ACTION)
    assert req.status == "pending" and req.payload["source_id"] == dup.pk
    dup.refresh_from_db()
    assert dup.is_active  # nothing changed before approval
    # the requester cannot approve; a second person can
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(approval_id=req.pk, approver=boss, approve=True)
    done = approvals.decide(approval_id=req.pk, approver=boss2, approve=True)
    assert done.status == "executed", done.result
    dup.refresh_from_db()
    assert dup.is_active is False and User.objects.filter(pk=dup.pk).exists()
    assert AdminUserNote.objects.get(text="old note").user_id == keep.pk
    assert EmailAddress.objects.get(email=dup.email).user_id == dup.pk  # e-mail rows are never moved
    assert AuditEvent.objects.filter(action="users.merge", target=f"user:{dup.pk}").exists()
    assert AdminUserNote.objects.filter(user=dup, text__startswith="Merged into").exists()


@pytest.mark.django_db
def test_merge_refuses_staff_self_and_missing_target(boss, boss2, dup, keep):
    c = _client(boss)
    _act(c, "merge_into", [dup.pk], merge_into=dup.email)
    _act(c, "merge_into", [dup.pk], merge_into="nobody@example.test")
    _act(c, "merge_into", [dup.pk], merge_into=boss2.email, usam_merge_confirmed="1")  # staff target
    _act(c, "merge_into", [keep.pk, dup.pk], merge_into=keep.email, usam_merge_confirmed="1")  # two selected
    assert not ApprovalRequest.objects.exists()


@pytest.mark.django_db
def test_merge_needs_manage(agent, dup, keep):
    _act(_client(agent), "merge_into", [dup.pk], merge_into=keep.email, usam_merge_confirmed="1")
    assert not ApprovalRequest.objects.exists()


@pytest.mark.django_db
def test_merge_conflict_stays_on_duplicate(dup, keep):
    from apps.users.models import SavedJob
    from tests.factories import JobFactory

    shared, only_dup = JobFactory(), JobFactory()
    SavedJob.objects.create(user=dup, job=shared)
    SavedJob.objects.create(user=keep, job=shared)
    SavedJob.objects.create(user=dup, job=only_dup)
    plan = admin_merge.preview(dup, keep)
    assert plan["moved"]["users.SavedJob"] == 1 and plan["conflicts"]["users.SavedJob"] == 1
    assert SavedJob.objects.filter(user=dup).count() == 2  # the dry run saved nothing
    admin_merge.move_rows(dup, keep)
    assert SavedJob.objects.filter(user=keep).count() == 2 and SavedJob.objects.filter(user=dup).count() == 1


# ── 01-4.2b audit panel ───────────────────────────────────────────────────────
@pytest.mark.django_db
def test_audit_panel_on_user_page(boss, dup):
    from apps.core.audit import record

    for i in range(55):
        record(actor=boss, action=f"test.event{i}", target=f"accounts.User:{dup.pk}", reason="r")
    record(actor=boss, action="test.other", target=f"accounts.User:{boss.pk}")
    resp = _client(boss).get(reverse("admin:accounts_user_change", args=[dup.pk]))
    assert resp.status_code == 200
    rows = resp.context["usam_audit_rows"]
    assert len(rows) == 50 and all(r.target == f"accounts.User:{dup.pk}" for r in rows)
    assert "Audit history" in resp.content.decode()


@pytest.mark.django_db
def test_audit_panel_on_company_job_employer(boss):
    from apps.jobs.models import Company

    co = Company.objects.create(name="Acme", slug="acme")
    resp = _client(boss).get(reverse("admin:jobs_company_change", args=[co.pk]))
    assert resp.status_code == 200 and "usam_audit_rows" in resp.context
    for name in ("admin:jobs_job_changelist", "admin:employers_employerprofile_changelist"):
        assert _client(boss).get(reverse(name)).status_code == 200


@pytest.mark.django_db
def test_audit_panel_hidden_without_audit_code(agent, dup):
    resp = _client(agent).get(reverse("admin:accounts_user_change", args=[dup.pk]))
    assert resp.status_code == 200
    assert "usam_audit_rows" not in resp.context


# ── 01-1.1g theme ─────────────────────────────────────────────────────────────
@pytest.mark.django_db
def test_theme_saved_per_admin(boss, boss2):
    url = reverse("admin:usam_ui_theme")
    c = _client(boss)
    assert json.loads(c.get(url).content) == {"theme": None}
    resp = c.post(url, data=json.dumps({"theme": "dark"}), content_type="application/json")
    assert resp.status_code == 200 and StaffUiPreference.objects.get(user=boss).theme == "dark"
    assert json.loads(c.get(url).content) == {"theme": "dark"}
    assert c.post(url, {"theme": "system"}).status_code == 200
    assert json.loads(_client(boss2).get(url).content) == {"theme": None}
    assert c.post(url, {"theme": "neon"}).status_code == 400


@pytest.mark.django_db
def test_theme_script_included_on_pages(boss):
    body = _client(boss).get(reverse(USERS)).content.decode()
    assert "admin_brand/theme.js" in body and reverse("admin:usam_ui_theme") in body


@pytest.mark.django_db
def test_theme_needs_login():
    assert Client().get(reverse("admin:usam_ui_theme")).status_code in (302, 403)
