"""Admin control plane, task "roles2": permission scope and amount limit, editable built-in roles, resource-level
restrictions, and two-person approval for the sensitive actions of master spec 6.4 (checklist 01-2.1b, 01-2.3b,
M6.1b, M6.2b, M6.3, M6.4)."""
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, RequestFactory, override_settings
from django.test.utils import CaptureQueriesContext  # noqa: F401
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core import admin_stepup, approvals, rbac
from apps.core.models import AdminRoleAssignment, ApprovalRequest, AuditEvent, CustomRole, FeatureFlag
from apps.jobs.models import Company, Source, Tag

User = get_user_model()
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
API = "/api/v1/admin-api/"


@pytest.fixture(autouse=True)
def _settings():
    with override_settings(ADMIN_MFA_REQUIRED=False, STATICFILES_STORAGE=PLAIN_STATIC):
        yield


def _user(email, *, superuser=False, role="candidate"):
    u = User.objects.create_user(email=email, password="Str0ng-pass-123!", role=role)
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    return u


def _with_role(user, perms, scopes=None, limits=None, name=None):
    r = CustomRole.objects.create(name=name or f"r-{user.email}", permissions=perms, scopes=scopes or {})
    AdminRoleAssignment.objects.create(user=user, role=f"{rbac.CUSTOM_PREFIX}{r.pk}", resource_limits=limits or {})
    return r


def _api(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _web(user):
    c = Client()
    c.force_login(user)
    return c


def _req(user):
    r = RequestFactory().post("/admin/x/")
    r.user = user
    return r


@pytest.fixture
def boss(db):
    return _user("r2-boss@example.test", superuser=True)


@pytest.fixture
def boss2(db):
    return _user("r2-boss2@example.test", superuser=True)


# ══ 1. scope and amount limit ════════════════════════════════════════════════════════════════
def test_old_call_shape_still_works(db):
    u = _user("r2-old@example.test")
    _with_role(u, ["reports.view"])
    assert rbac.has_admin_permission(u, "reports.view")
    assert not rbac.has_admin_permission(u, "finance.manage")
    with pytest.raises(KeyError):
        rbac.has_admin_permission(u, "nope.nope")


def test_default_grant_is_all_scope_and_no_threshold(db):
    u = _user("r2-def@example.test")
    _with_role(u, ["finance.refund", "sources.run"])
    assert rbac.has_admin_permission(u, "finance.refund", scope="all", amount=Decimal("10000000"))
    assert rbac.has_admin_permission(u, "sources.run", scope="all")


def test_threshold_and_assigned_scope_are_checked(db):
    u = _user("r2-thr@example.test")
    _with_role(u, ["finance.refund", "sources.run"],
               scopes={"finance.refund": {"max_amount": 500}, "sources.run": {"scope": "assigned"}})
    assert rbac.has_admin_permission(u, "finance.refund")  # the bare call: may open the screen
    assert rbac.has_admin_permission(u, "finance.refund", amount=500)
    assert not rbac.has_admin_permission(u, "finance.refund", amount=500.01)
    assert rbac.has_admin_permission(u, "sources.run", scope="assigned")
    assert not rbac.has_admin_permission(u, "sources.run", scope="all")


def test_widest_grant_across_roles_wins_per_grant(db):
    u = _user("r2-wide@example.test")
    _with_role(u, ["finance.refund"], scopes={"finance.refund": {"max_amount": 100}}, name="small")
    _with_role(u, ["finance.refund"], scopes={"finance.refund": {"max_amount": 900}}, name="big")
    assert rbac.has_admin_permission(u, "finance.refund", amount=800)
    assert not rbac.has_admin_permission(u, "finance.refund", amount=901)


def test_broken_scope_entry_fails_closed(db):
    u = _user("r2-bad@example.test")
    _with_role(u, ["finance.refund"], scopes={"finance.refund": {"max_amount": "abc"}})
    assert not rbac.has_admin_permission(u, "finance.refund", amount=1)


def test_role_api_accepts_only_enforced_scopes(boss):
    c = _api(boss)
    ok = c.post(API + "roles/custom/", {"name": "Runner", "permissions": ["sources.run", "finance.refund"], "reason": "t",
                                        "scopes": {"sources.run": {"scope": "assigned"},
                                                   "finance.refund": {"max_amount": 250}}}, format="json")
    assert ok.status_code == 201, ok.content
    assert ok.json()["data"]["scopes"] == {"sources.run": {"scope": "assigned"}, "finance.refund": {"max_amount": 250}}
    for bad in ({"jobs.moderate": {"scope": "assigned"}}, {"sources.run": {"scope": "own"}},
                {"sources.run": {"max_amount": 5}}, {"finance.refund": {"max_amount": -1}},
                {"reports.view": {"scope": "all"}}):
        r = c.post(API + "roles/custom/", {"name": "X" + str(bad)[:20], "permissions": ["sources.run", "finance.refund"],
                                           "reason": "t", "scopes": bad}, format="json")
        assert r.status_code == 400, (bad, r.content)


def test_editing_scopes_makes_a_new_version_with_history_and_audit(boss):
    c = _api(boss)
    rid = c.post(API + "roles/custom/", {"name": "Fin", "permissions": ["finance.refund"], "reason": "t"},
                 format="json").json()["data"]["id"]
    r = c.patch(f"{API}roles/custom/{rid}/", {"scopes": {"finance.refund": {"max_amount": 100}}, "reason": "cap"},
                format="json")
    assert r.status_code == 200 and r.json()["data"]["version"] == 2
    role = CustomRole.objects.get(pk=rid)
    assert role.history[0]["scopes"] == {}
    assert AuditEvent.objects.filter(action="roles.custom.update", target=f"custom_role:{rid}").exists()


def _paid_payment(amount=10000):
    from apps.payments import services
    from apps.payments.models import Package, Payment

    buyer = User.objects.create_user(email=f"buyer{amount}@example.test", password="x")
    pkg = Package.objects.create(name="P", slug=f"pkg-{amount}", price_amount=amount, currency="EGP", audience="employer")
    order = services.create_order(user=buyer, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return pay


def test_refund_over_the_role_limit_becomes_a_request_for_a_second_person(db):
    from apps.payments.models import PricingSetting

    PricingSetting.objects.update_or_create(key="refund_approval", defaults={"value_json": {"threshold_minor": 9000}})
    pay = _paid_payment()
    u = _user("r2-fin@example.test")
    _with_role(u, ["finance.manage", "finance.refund"], scopes={"finance.refund": {"max_amount": 30}})
    c = _api(u)
    over = c.post("/api/v1/payments/admin/refund/", {"payment_reference": pay.reference, "amount": 5000,
                                                     "reason": "too big for me"}, format="json")
    assert over.status_code == 202 and over.json()["data"]["approval_required"] is True
    with mock.patch("apps.payments.services.refund_payment",
                    return_value=SimpleNamespace(reference="R1", status="done", amount=2000)) as refund:
        under = c.post("/api/v1/payments/admin/refund/", {"payment_reference": pay.reference, "amount": 2000,
                                                          "reason": "ok"}, format="json")
    assert under.status_code == 200 and refund.call_count == 1


# ══ 2. built-in roles are editable rows ══════════════════════════════════════════════════════
def test_builtin_rows_are_seeded_and_equal_to_the_code_bundles(db):
    rows = {r.builtin_key: r for r in CustomRole.objects.exclude(builtin_key="")}
    assert set(rows) == set(rbac.ROLE_BUNDLES) - {"super_admin", "admin"}
    for key, row in rows.items():
        assert list(row.permissions) == list(rbac.ROLE_BUNDLES[key][2]) and row.scopes == {} and row.is_template


def test_no_row_falls_back_to_the_code_bundle(db):
    CustomRole.objects.filter(builtin_key="analyst").delete()
    u = _user("r2-an@example.test")
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    assert rbac.user_permissions(u) == {"reports.view"}
    assert rbac.bundle_permissions("analyst") == ["reports.view"]


def test_editing_a_builtin_row_changes_every_holder_and_reset_restores_it(boss):
    holder = _user("r2-hold@example.test")
    AdminRoleAssignment.objects.create(user=holder, role="analyst")
    assert rbac.user_permissions(holder) == {"reports.view"}
    row = CustomRole.objects.get(builtin_key="analyst")
    c = _api(boss)
    r = c.patch(f"{API}roles/custom/{row.pk}/", {"permissions": ["reports.view", "system.health"], "reason": "wider"},
                format="json")
    assert r.status_code == 200 and r.json()["data"]["version"] == 2
    assert rbac.user_permissions(holder) == {"reports.view", "system.health"}
    assert AuditEvent.objects.filter(action="roles.custom.update", target=f"custom_role:{row.pk}").exists()

    r = c.post(f"{API}roles/custom/{row.pk}/reset/", {"reason": "back"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["version"] == 3
    assert rbac.user_permissions(holder) == {"reports.view"}
    row.refresh_from_db()
    assert row.history[-1]["reset"] is True and len(row.history) == 2
    assert AuditEvent.objects.filter(action="roles.custom.reset").exists()


def test_a_builtin_row_cannot_be_switched_off_or_granted_as_custom(boss):
    row = CustomRole.objects.get(builtin_key="analyst")
    c = _api(boss)
    assert c.patch(f"{API}roles/custom/{row.pk}/", {"active": False, "reason": "x"}, format="json").status_code == 400
    target = _user("r2-tgt@example.test")
    r = c.post(API + "roles/assignments/", {"user_id": target.pk, "role": f"custom:{row.pk}", "reason": "x"},
               format="json")
    assert r.status_code == 400


def test_reset_is_refused_for_a_plain_custom_role_and_without_manage(boss):
    custom = CustomRole.objects.create(name="plain", permissions=["reports.view"])
    assert _api(boss).post(f"{API}roles/custom/{custom.pk}/reset/", {"reason": "x"}, format="json").status_code == 404
    other = _user("r2-nomanage@example.test", role="admin")  # level 2: no roles.manage
    row = CustomRole.objects.get(builtin_key="analyst")
    assert _api(other).post(f"{API}roles/custom/{row.pk}/reset/", {"reason": "x"}, format="json").status_code == 403


def test_a_builtin_row_can_be_cloned(boss):
    row = CustomRole.objects.get(builtin_key="finance_operator")
    r = _api(boss).post(f"{API}roles/custom/{row.pk}/clone/", {"name": "Finance copy", "reason": "t"}, format="json")
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["cloned_from"] == row.pk and data["builtin_key"] == "" and data["permissions"] == row.permissions


def test_custom_role_list_excludes_builtin_rows(boss):
    d = _api(boss).get(API + "roles/custom/").json()["data"]
    assert d["roles"] == [] and len(d["builtin_roles"]) == len(rbac.ROLE_BUNDLES) - 2


def test_roles_page_shows_builtin_rows_and_runs_reset(boss):
    row = CustomRole.objects.get(builtin_key="analyst")
    row.permissions, row.version = ["reports.view", "system.health"], 2
    row.save()
    c = _web(boss)
    page = c.get(reverse("admin:ops_roles"))
    assert page.status_code == 200 and f"?role={row.pk}" in page.content.decode()
    assert c.get(reverse("admin:ops_roles") + f"?role={row.pk}").status_code == 200
    r = c.post(reverse("admin:ops_roles"), {"action": "reset", "reset-role": row.pk, "reset-reason": "back to default"})
    assert r.status_code == 302
    row.refresh_from_db()
    assert row.permissions == ["reports.view"] and row.version == 3


def test_roles_page_edit_form_saves_scope_and_limit(boss):
    r = _api(boss).post(API + "roles/custom/", {"name": "Fin2", "permissions": ["finance.refund", "sources.run"],
                                                "reason": "t"}, format="json")
    rid = r.json()["data"]["id"]
    resp = _web(boss).post(reverse("admin:ops_roles"), {
        "action": "edit", "edit-role": rid, "edit-reason": "limits", "edit-apply_limits": "on",
        "edit-sources_run_scope": "assigned", "edit-refund_max_amount": "250"})
    assert resp.status_code == 302
    assert CustomRole.objects.get(pk=rid).scopes == {"sources.run": {"scope": "assigned"},
                                                     "finance.refund": {"max_amount": 250}}


def test_roles_page_refuses_a_role_without_the_code(db):
    u = _user("r2-lim@example.test")
    _with_role(u, ["django_admin.access", "reports.view"])
    assert _web(u).get(reverse("admin:ops_roles")).status_code == 403


# ══ 3. resource-level restrictions ═══════════════════════════════════════════════════════════
@pytest.fixture
def two_sources(db):
    a = Source.objects.create(name="Alpha", slug="alpha", url="https://a.example.com/jobs", is_active=True, type="scraper")
    b = Source.objects.create(name="Beta", slug="beta", url="https://b.example.com/jobs", is_active=True, type="scraper")
    return a, b


def test_limit_helpers(two_sources):
    a, b = two_sources
    u = _user("r2-lim2@example.test")
    _with_role(u, ["sources.view", "sources.run"], scopes={"sources.run": {"scope": "assigned"}},
               limits={"sources": [str(a.uuid)]})
    assert rbac.resource_limit(u, "sources") == {str(a.uuid)}
    assert rbac.can_act_on(u, "sources.run", "sources", a.uuid)
    assert not rbac.can_act_on(u, "sources.run", "sources", b.uuid)
    assert rbac.resource_limit(u, "companies") is None  # no company code in this role
    assert rbac.resource_limit(_user("r2-su@example.test", superuser=True), "sources") is None


def test_unlisted_kind_means_no_limit(two_sources):
    u = _user("r2-nl@example.test")
    _with_role(u, ["sources.view"], limits={"companies": [str(two_sources[0].uuid)]})
    assert rbac.resource_limit(u, "sources") is None


def test_source_admin_list_and_change_page_are_limited(two_sources):
    a, b = two_sources
    u = _user("r2-srcadm@example.test")
    _with_role(u, ["django_admin.access", "sources.view", "sources.manage"], limits={"sources": [str(a.uuid)]})
    c = _web(u)
    lst = c.get(reverse("admin:jobs_source_changelist"))
    assert lst.status_code == 200
    body = lst.content.decode()
    assert "Alpha" in body and "Beta" not in body
    assert c.get(reverse("admin:jobs_source_change", args=[a.pk])).status_code == 200
    other = c.get(reverse("admin:jobs_source_change", args=[b.pk]))
    assert other.status_code in (302, 403, 404)
    assert Source.objects.filter(pk=b.pk).exists()


def test_company_admin_list_is_limited(db):
    x = Company.objects.create(name="Xcorp", slug="xcorp")
    y = Company.objects.create(name="Ycorp", slug="ycorp")
    u = _user("r2-coadm@example.test")
    _with_role(u, ["django_admin.access", "jobs.moderate"], limits={"companies": [str(x.uuid)]})
    lst = _web(u).get(reverse("admin:jobs_company_changelist"))
    body = lst.content.decode()
    assert lst.status_code == 200 and "Xcorp" in body and "Ycorp" not in body
    assert _web(u).get(reverse("admin:jobs_company_change", args=[y.pk])).status_code in (302, 403, 404)


def test_unlimited_staff_see_everything(two_sources, boss):
    body = _web(boss).get(reverse("admin:jobs_source_changelist")).content.decode()
    assert "Alpha" in body and "Beta" in body


@pytest.fixture
def flags_on():
    FeatureFlag.objects.update_or_create(key="scraper_control_center", defaults={"label": "x", "is_enabled": True})
    FeatureFlag.objects.update_or_create(key="scraping", defaults={"label": "x", "is_enabled": True})


def test_run_now_needs_the_source_to_be_assigned(two_sources, flags_on):
    a, b = two_sources
    u = _user("r2-run@example.test")
    _with_role(u, ["sources.view", "sources.run"], scopes={"sources.run": {"scope": "assigned"}},
               limits={"sources": [str(a.uuid)]})
    c = _api(u)
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        assert c.post(f"{API}scraping/sources/{a.uuid}/run/", {"reason": "go"}, format="json").status_code == 202
        assert c.post(f"{API}scraping/sources/{b.uuid}/run/", {"reason": "go"}, format="json").status_code == 404
    assert enq.call_count == 1


def test_assigned_scope_without_a_list_runs_nothing(two_sources, flags_on):
    a, _b = two_sources
    u = _user("r2-run2@example.test")
    _with_role(u, ["sources.view", "sources.run"], scopes={"sources.run": {"scope": "assigned"}})
    with mock.patch("apps.core.admin_api_sources._enqueue") as enq:
        r = _api(u).post(f"{API}scraping/sources/{a.uuid}/run/", {"reason": "go"}, format="json")
    assert r.status_code == 403 and enq.call_count == 0
    assert AuditEvent.objects.filter(action="sources.run_now", result="denied").exists()


def test_pause_and_get_respect_the_limit(two_sources, flags_on):
    a, b = two_sources
    u = _user("r2-pause@example.test")
    _with_role(u, ["sources.view", "sources.manage"], limits={"sources": [str(a.uuid)]})
    c = _api(u)
    assert c.get(f"{API}scraping/sources/{b.uuid}/").status_code == 404
    assert c.post(f"{API}scraping/sources/{b.uuid}/pause/", {"reason": "x"}, format="json").status_code == 404
    assert c.get(f"{API}scraping/sources/{a.uuid}/").status_code == 200


def test_grant_with_limits_validates_ids_and_can_be_changed(boss, two_sources):
    a, _b = two_sources
    target = _user("r2-grant@example.test")
    c = _api(boss)
    bad = c.post(API + "roles/assignments/", {"user_id": target.pk, "role": "source_manager", "reason": "t",
                                              "resource_limits": {"sources": ["not-a-uuid"]}}, format="json")
    assert bad.status_code == 400
    missing = c.post(API + "roles/assignments/", {"user_id": target.pk, "role": "source_manager", "reason": "t",
                                                  "resource_limits": {"sources": ["00000000-0000-0000-0000-000000000001"]}},
                     format="json")
    assert missing.status_code == 400
    ok = c.post(API + "roles/assignments/", {"user_id": target.pk, "role": "source_manager", "reason": "t",
                                             "resource_limits": {"sources": [str(a.uuid)]}}, format="json")
    assert ok.status_code == 201 and ok.json()["data"]["resource_limits"] == {"sources": [str(a.uuid)]}
    aid = ok.json()["data"]["id"]
    assert rbac.resource_limit(target, "sources") == {str(a.uuid)}
    cleared = c.patch(f"{API}roles/assignments/{aid}/", {"resource_limits": {}, "reason": "open up"}, format="json")
    assert cleared.status_code == 200 and rbac.resource_limit(target, "sources") is None
    assert AuditEvent.objects.filter(action="roles.limits").exists()
    assert c.patch(f"{API}roles/assignments/{aid}/", {"resource_limits": {}}, format="json").status_code == 400


def test_roles_page_grant_form_with_limits(boss, two_sources):
    a, _b = two_sources
    target = _user("r2-pagegrant@example.test")
    r = _web(boss).post(reverse("admin:ops_roles"), {
        "action": "grant", "grant-email": target.email, "grant-role": "source_manager", "grant-reason": "t",
        "grant-limit_sources": str(a.uuid)})
    assert r.status_code == 302
    assert AdminRoleAssignment.objects.get(user=target).resource_limits == {"sources": [str(a.uuid)]}


# ══ 4. two-person approval for the sensitive actions (M6.4) ══════════════════════════════════
def test_every_spec_6_4_action_that_this_task_covers_is_registered():
    for key in ("security.grant_superuser", "security.mass_delete", "payments.setting_change", "ai.credential_delete"):
        assert key in approvals.ACTIONS and approvals.ACTIONS[key].risk == "high"


def _form(*changed):
    return SimpleNamespace(changed_data=list(changed), cleaned_data={})


def test_making_a_super_admin_needs_a_second_super_admin(boss, boss2):
    target = _user("r2-target@example.test")
    model_admin = admin.site._registry[User]
    target.is_superuser = True  # what the form did
    model_admin.save_model(_req(boss), target, _form("is_superuser"), True)
    target.refresh_from_db()
    assert target.is_superuser is False
    req = ApprovalRequest.objects.get(action="security.grant_superuser")
    assert req.status == "pending" and req.requested_by_id == boss.pk
    # the requester cannot approve their own request
    assert admin_stepup.decide(_req(boss), req.pk, True) is None
    req.refresh_from_db()
    assert req.status == "pending"
    assert AuditEvent.objects.filter(action="approvals.decide", result="denied").exists()
    # a different Super Admin can
    assert admin_stepup.decide(_req(boss2), req.pk, True) is not None
    target.refresh_from_db()
    assert target.is_superuser is True


def test_nobody_requests_super_admin_for_themselves(boss):
    boss.is_superuser = True
    admin.site._registry[User].save_model(_req(boss), boss, _form("is_superuser"), True)
    assert not ApprovalRequest.objects.filter(action="security.grant_superuser").exists()
    assert AuditEvent.objects.filter(action="roles.grant", reason="self_escalation_blocked").exists()


def test_a_rejected_super_admin_request_changes_nothing(boss, boss2):
    target = _user("r2-target2@example.test")
    target.is_superuser = True
    admin.site._registry[User].save_model(_req(boss), target, _form("is_superuser"), True)
    req = ApprovalRequest.objects.get(action="security.grant_superuser")
    admin_stepup.decide(_req(boss2), req.pk, False, "no")
    target.refresh_from_db()
    assert target.is_superuser is False


@override_settings(ADMIN_BULK_DELETE_STEPUP_ROWS=2)
def test_mass_delete_waits_for_a_second_person(boss, boss2):
    tags = [Tag.objects.create(name=f"t{i}", slug=f"t{i}") for i in range(4)]
    c = _web(boss)
    url = reverse("admin:jobs_tag_changelist")
    data = {"action": "delete_selected", "_selected_action": [t.pk for t in tags], "post": "yes", "index": "0"}
    resp = c.post(url, data)
    assert resp.status_code == 302
    assert Tag.objects.count() == 4
    req = ApprovalRequest.objects.get(action="security.mass_delete")
    assert req.payload["count"] == 4 and req.payload["model"] == "jobs.Tag"
    assert admin_stepup.decide(_req(boss), req.pk, True) is None and Tag.objects.count() == 4
    assert admin_stepup.decide(_req(boss2), req.pk, True) is not None
    assert Tag.objects.count() == 0
    assert AuditEvent.objects.filter(action="admin.mass_delete").exists()


@override_settings(ADMIN_BULK_DELETE_STEPUP_ROWS=10)
def test_a_small_delete_is_unchanged(boss):
    tags = [Tag.objects.create(name=f"s{i}", slug=f"s{i}") for i in range(3)]
    resp = _web(boss).post(reverse("admin:jobs_tag_changelist"),
                           {"action": "delete_selected", "_selected_action": [t.pk for t in tags], "post": "yes",
                            "index": "0"})
    assert resp.status_code == 302 and Tag.objects.count() == 0
    assert not ApprovalRequest.objects.filter(action="security.mass_delete").exists()


def test_mass_delete_refuses_an_immutable_model_when_approved(boss, boss2):
    req = approvals.create_request(user=boss, action="security.mass_delete",
                                   payload={"model": "core.AuditEvent", "pks": [1], "count": 1}, summary="x")
    approvals.decide(approval_id=req.pk, approver=boss2, approve=True)
    req.refresh_from_db()
    assert req.status == "failed" and req.result == {"error": "PermissionError"}


def test_payment_setting_change_waits_for_a_second_person(boss, boss2):
    from apps.payments.models import PricingSetting

    PricingSetting.objects.create(key="refund_approval", value_json={"threshold_minor": 5000})
    row = PricingSetting.objects.get(key="refund_approval")
    row.value_json = {"threshold_minor": 99999999}  # what the form did
    admin.site._registry[PricingSetting].save_model(_req(boss), row, _form("value_json"), True)
    assert PricingSetting.objects.get(key="refund_approval").value_json == {"threshold_minor": 5000}
    req = ApprovalRequest.objects.get(action="payments.setting_change")
    assert admin_stepup.decide(_req(boss), req.pk, True) is None
    assert admin_stepup.decide(_req(boss2), req.pk, True) is not None
    assert PricingSetting.objects.get(key="refund_approval").value_json == {"threshold_minor": 99999999}


def test_payment_setting_outside_the_list_is_saved_directly(boss):
    from apps.payments.models import PricingSetting

    row = PricingSetting(key="ai_credit_weights", value_json={"cv": 2})
    admin.site._registry[PricingSetting].save_model(_req(boss), row, _form("value_json"), False)
    assert PricingSetting.objects.get(key="ai_credit_weights").value_json == {"cv": 2}
    assert not ApprovalRequest.objects.filter(action="payments.setting_change").exists()


def test_ai_key_deletion_waits_for_a_second_person_and_the_key_stays(boss, boss2):
    from apps.intelligence.models import AIProviderCredential

    cred = AIProviderCredential.objects.create(provider="anthropic", label="main", api_key="sk-test-canary-0001",
                                               key_last4="0001")
    r = _api(boss).delete(f"{API}ai-config/credentials/{cred.pk}/", {"reason": "rotating"}, format="json")
    assert r.status_code == 202 and r.json()["data"]["approval_required"] is True
    assert AIProviderCredential.objects.filter(pk=cred.pk).exists()
    assert "sk-test-canary" not in r.content.decode()
    req = ApprovalRequest.objects.get(action="ai.credential_delete")
    assert "sk-test-canary" not in str(req.payload) + req.summary
    assert admin_stepup.decide(_req(boss), req.pk, True) is None
    assert AIProviderCredential.objects.filter(pk=cred.pk).exists()
    assert admin_stepup.decide(_req(boss2), req.pk, True) is not None
    assert not AIProviderCredential.objects.filter(pk=cred.pk).exists()


def test_a_user_without_ai_config_cannot_request_the_key_deletion(db):
    from apps.intelligence.models import AIProviderCredential

    u = _user("r2-noai@example.test", role="admin")  # level 2 has no ai.config
    cred = AIProviderCredential.objects.create(provider="anthropic", label="main", key_last4="0002")
    r = _api(u).delete(f"{API}ai-config/credentials/{cred.pk}/", {"reason": "x"}, format="json")
    assert r.status_code == 403 and AIProviderCredential.objects.filter(pk=cred.pk).exists()
    assert not ApprovalRequest.objects.filter(action="ai.credential_delete").exists()


def test_approvals_page_lists_the_new_requests(boss, boss2):
    target = _user("r2-pg@example.test")
    target.is_superuser = True
    admin.site._registry[User].save_model(_req(boss), target, _form("is_superuser"), True)
    page = _web(boss2).get(reverse("admin:ops_approvals"))
    assert page.status_code == 200 and "Super Admin" in page.content.decode()
