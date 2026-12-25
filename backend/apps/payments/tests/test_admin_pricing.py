"""Spec 07 task 3/5: admin control of features, plans, matrix, prices (dual approval) and grants."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AdminRoleAssignment, AuditEvent
from apps.payments import entitlements as ent
from apps.payments.models import Feature, Grant, Package, Plan, PlanFeature, PlanPrice, PricingSetting

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/payments/admin/pricing/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email="pr-admin@example.test", role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


@pytest.fixture
def cat():
    tailor = Feature.objects.create(key="cv_tailor", type="limit", period="month", label_en="CV tailor")
    Feature.objects.create(key="job_alerts", type="enum", enum_values=["weekly", "daily"], label_en="Alerts")
    Feature.objects.create(key="match_explanation", type="bool", label_en="Why")
    plan = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual")
    PlanFeature.objects.create(plan=plan, feature=tailor, value_json=40)
    return plan


def test_needs_pricing_permission():
    c, _ = _client("pr-cand@example.test", role="jobseeker")
    assert c.get(BASE + "plans/").status_code in (401, 403)
    c.force_authenticate(None)
    assert c.get(BASE + "plans/").status_code in (401, 403)


def test_matrix_edit_validates_types_and_audits(cat):
    c, _ = _client()
    url = f"{BASE}plans/{cat.uuid}/matrix/"
    ok = c.put(url, {"values": {"cv_tailor": 60, "job_alerts": "daily", "match_explanation": True},
                     "reason": "launch"}, format="json")
    assert ok.status_code == 200, ok.content
    assert PlanFeature.objects.get(plan=cat, feature__key="cv_tailor").value_json == 60
    assert AuditEvent.objects.filter(action="pricing.matrix.update", result="allowed").exists()
    for bad in ({"cv_tailor": -5}, {"cv_tailor": "many"}, {"job_alerts": "hourly"}, {"match_explanation": "yes"},
                {"nope": 1}):
        r = c.put(url, {"values": bad, "reason": "x"}, format="json")
        assert r.status_code == 400, (bad, r.content)
    assert c.put(url, {"values": {"cv_tailor": 1}}, format="json").status_code == 400  # reason
    assert PlanFeature.objects.get(plan=cat, feature__key="cv_tailor").value_json == 60
    r = c.put(url, {"values": {"match_explanation": None}, "reason": "drop"}, format="json")
    assert not PlanFeature.objects.filter(plan=cat, feature__key="match_explanation").exists()


def test_clone_plan_and_company_custom_plan(cat):
    from apps.jobs.models import Company
    c, _ = _client()
    r = c.post(BASE + "plans/", {"slug": "individual-pro-2", "name_en": "Pro 2", "clone_from": "individual-pro",
                                  "reason": "variant"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["features"] == {"cv_tailor": 40}
    assert r.json()["data"]["is_public"] is False
    co = Company.objects.create(name="Acme", slug="acme-pr")
    r = c.post(BASE + "plans/", {"slug": "acme-deal", "name_en": "Acme", "audience": "employer",
                                  "company_id": co.pk, "reason": "deal"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["is_custom"] is True
    assert c.post(BASE + "plans/", {"slug": "individual-pro", "name_en": "d", "reason": "x"},
                  format="json").status_code == 409


def test_cannot_make_paid_plan_public_without_active_price(cat):
    c, _ = _client()
    r = c.patch(f"{BASE}plans/{cat.uuid}/", {"is_public": True, "reason": "go"}, format="json")
    assert r.status_code == 400 and r.json()["errors"]["code"] == "no_active_price"


def test_price_change_is_a_new_version_live_only_after_second_approver(cat):
    pkg = Package.objects.create(name="Pro", slug="pro-m", audience="individual", price_amount=9900, interval="month")
    PlanPrice.objects.create(plan=cat, interval="month", amount=9900, version=1, is_active=True, package=pkg)
    c, requester = _client()
    r = c.post(f"{BASE}plans/{cat.uuid}/prices/", {"interval": "month", "amount": 12900, "reason": "inflation"},
               format="json")
    assert r.status_code == 201, r.content
    assert r.json()["data"]["price"]["version"] == 2 and r.json()["data"]["price"]["is_active"] is False
    pkg.refresh_from_db()
    assert pkg.price_amount == 9900  # nothing changed yet
    approval_id = r.json()["data"]["approval_id"]
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=approval_id, approver=requester, approve=True)
    assert e.value.code == "self_approval_too_early"  # the only approver: ten minutes first
    _, second = _client("pr-second@example.test")
    approvals.decide(approval_id=approval_id, approver=second, approve=True)
    pkg.refresh_from_db()
    assert pkg.price_amount == 12900
    active = list(PlanPrice.objects.filter(plan=cat, interval="month", is_active=True).values_list("version", flat=True))
    assert active == [2]


def test_bad_price_input(cat):
    c, _ = _client()
    for body in ({"interval": "week", "amount": 1}, {"interval": "month", "amount": -1},
                 {"interval": "month", "amount": "9"}, {"interval": "month", "amount": 1, "package": "missing"}):
        assert c.post(f"{BASE}plans/{cat.uuid}/prices/", dict(body, reason="x"), format="json").status_code == 400
    assert PlanPrice.objects.count() == 0


def test_single_user_grant_applies_at_once_and_can_be_revoked(cat):
    c, _ = _client()
    target = User.objects.create_user(email="pr-target@example.test", password=None, role="jobseeker")
    r = c.post(BASE + "grants/", {"target_type": "user", "target_id": str(target.pk), "kind": "extra_limit",
                                   "feature": "cv_tailor", "payload": {"amount": 10}, "reason": "support case"},
               format="json")
    assert r.status_code == 201, r.content
    assert ent.resolve(target, "cv_tailor").value == 10  # no plan row gives 0, grant adds 10
    assert AuditEvent.objects.filter(action="pricing.grant.create").exists()
    gid = r.json()["data"]["uuid"]
    assert c.delete(f"{BASE}grants/{gid}/", {}, format="json").status_code == 400
    assert c.delete(f"{BASE}grants/{gid}/", {"reason": "done"}, format="json").status_code == 200
    assert ent.resolve(target, "cv_tailor").value == 0


@pytest.mark.parametrize("patch", [
    {"reason": ""}, {"target_type": "user", "target_id": "999999"}, {"kind": "magic"},
    {"payload": {"amount": 0}}, {"payload": {"amount": "5"}}, {"expires_at": "2001-01-01T00:00:00Z"},
    {"expires_at": "soon"}, {"feature": "job_alerts"}, {"feature": "nope"},
])
def test_grant_validation(cat, patch):
    c, _ = _client()
    target = User.objects.create_user(email="pr-t2@example.test", password=None, role="jobseeker")
    body = {"target_type": "user", "target_id": str(target.pk), "kind": "extra_limit", "feature": "cv_tailor",
            "payload": {"amount": 5}, "reason": "r"} | patch
    assert c.post(BASE + "grants/", body, format="json").status_code == 400
    assert not Grant.objects.exists()


def test_grant_to_everyone_waits_for_second_approver(cat):
    c, requester = _client()
    r = c.post(BASE + "grants/", {"target_type": "all", "kind": "extra_limit", "feature": "cv_tailor",
                                   "payload": {"amount": 2}, "reason": "outage apology"}, format="json")
    assert r.status_code == 202 and not Grant.objects.exists()
    _, second = _client("pr-second2@example.test")
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)
    g = Grant.objects.get()
    assert g.target_type == "all" and g.granted_by_id == requester.pk


def test_segment_must_be_well_formed(cat):
    c, _ = _client()
    r = c.post(BASE + "grants/", {"target_type": "segment", "target_id": "everyone-ish", "kind": "extra_limit",
                                   "feature": "cv_tailor", "payload": {"amount": 2}, "reason": "r"}, format="json")
    assert r.status_code == 400


def test_settings_validation_and_subject_view(cat):
    c, _ = _client()
    ok = c.put(BASE + "settings/", {"key": "ai_credit_weights", "value": {"rashid_message": 2}, "reason": "cost"},
               format="json")
    assert ok.status_code == 200 and PricingSetting.objects.get(key="ai_credit_weights").value_json == {"rashid_message": 2}
    for body in ({"key": "ai_credit_weights", "value": {"x": -1}}, {"key": "vat", "value": {"rate_percent": 140}},
                 {"key": "other", "value": {}}):
        assert c.put(BASE + "settings/", dict(body, reason="r"), format="json").status_code == 400
    target = User.objects.create_user(email="pr-t3@example.test", password=None, role="jobseeker")
    r = c.get(f"{BASE}subject/user/{target.pk}/")
    # The snapshot lists every active catalogue feature; the catalogue grows (payments 0008), so check a subset.
    assert r.status_code == 200 and {"cv_tailor", "job_alerts", "match_explanation"} <= {
        f["key"] for f in r.json()["data"]["features"]}
    assert c.get(f"{BASE}subject/user/99999999/").status_code == 404


def test_feature_create_and_edit(cat):
    c, _ = _client()
    r = c.post(BASE + "features/", {"key": "new_thing", "type": "bool", "label_en": "New", "reason": "ship"}, format="json")
    assert r.status_code == 201
    assert c.post(BASE + "features/", {"key": "new_thing", "type": "bool", "label_en": "New", "reason": "ship"},
                  format="json").status_code == 409
    r = c.patch(f"{BASE}features/{r.json()['data']['uuid']}/", {"is_active": False, "reason": "off"}, format="json")
    assert r.status_code == 200 and Feature.objects.get(key="new_thing").is_active is False
