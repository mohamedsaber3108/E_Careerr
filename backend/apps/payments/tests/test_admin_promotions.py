"""Spec 07 task 7: admin control of coupons, promotions, student verification and the referral program."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AuditEvent
from apps.payments import promotions
from apps.payments.models import Coupon, Package, Plan, PricingSetting, Promotion, StudentVerification

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/payments/admin/pricing/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email="promo-admin@example.test", role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


@pytest.fixture
def pro():
    return Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual")


ROUTES = ["coupons/", "promotions/", "student-verifications/", "referral-program/"]


@pytest.mark.parametrize("route", ROUTES)
def test_every_route_needs_the_pricing_permission(route):
    c, _ = _client("promo-cand@example.test", role="jobseeker")
    assert c.get(BASE + route).status_code in (401, 403)
    assert APIClient().get(BASE + route).status_code in (401, 403)


def test_coupon_create_starts_off_and_switching_on_needs_a_second_approver():
    c, requester = _client()
    Package.objects.create(name="Pro", slug="pro-m", audience="individual", price_amount=100)
    r = c.post(BASE + "coupons/", {"code": "launch20", "discount_type": "percent", "value": 20, "reason": "launch",
                                   "max_redemptions": 100, "per_user_limit": 1, "first_purchase_only": True,
                                   "packages": ["pro-m"]}, format="json")
    assert r.status_code == 201, r.content
    data = r.json()["data"]
    assert data["code"] == "LAUNCH20" and data["active"] is False and data["packages"] == ["pro-m"]
    assert AuditEvent.objects.filter(action="pricing.coupon.create", result="allowed").exists()

    r = c.patch(f"{BASE}coupons/{data['uuid']}/", {"active": True, "reason": "go"}, format="json")
    assert r.status_code == 202 and r.json()["data"]["status"] == "pending_approval"
    assert Coupon.objects.get(code="LAUNCH20").active is False
    approval_id = r.json()["data"]["approval_id"]
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(approval_id=approval_id, approver=requester, approve=True)
    _, second = _client("promo-second@example.test")
    approvals.decide(approval_id=approval_id, approver=second, approve=True)
    assert Coupon.objects.get(code="LAUNCH20").active is True

    r = c.patch(f"{BASE}coupons/{data['uuid']}/", {"active": False, "per_user_limit": 2, "reason": "pause"},
                format="json")
    assert r.status_code == 200 and r.json()["data"]["active"] is False and r.json()["data"]["per_user_limit"] == 2


@pytest.mark.parametrize("body", [
    {"code": "", "discount_type": "percent", "value": 10},
    {"code": "X", "discount_type": "other", "value": 10},
    {"code": "X", "discount_type": "percent", "value": 101},
    {"code": "X", "discount_type": "fixed", "value": 0},
    {"code": "X", "discount_type": "fixed", "value": 5, "audience": "everyone"},
    {"code": "X", "discount_type": "fixed", "value": 5, "per_user_limit": -1},
    {"code": "X", "discount_type": "fixed", "value": 5, "start_at": "not a date"},
])
def test_coupon_validation(body):
    c, _ = _client()
    assert c.post(BASE + "coupons/", {**body, "reason": "x"}, format="json").status_code == 400
    assert not Coupon.objects.exists()


def test_duplicate_coupon_code_conflicts():
    c, _ = _client()
    body = {"code": "DUP", "discount_type": "percent", "value": 10, "reason": "x"}
    assert c.post(BASE + "coupons/", body, format="json").status_code == 201
    assert c.post(BASE + "coupons/", body, format="json").status_code == 409


def test_promotion_create_validate_and_activate_with_approval(pro):
    c, _ = _client()
    r = c.post(BASE + "promotions/", {"code": "pro7", "kind": "trial", "value": 7, "plan": "individual-pro",
                                      "per_user_limit": 1, "reason": "trial"}, format="json")
    assert r.status_code == 201 and r.json()["data"]["is_active"] is False
    uuid = r.json()["data"]["uuid"]
    for bad in ({"code": "T", "kind": "trial", "value": 7},  # no plan
                {"code": "T", "kind": "trial", "plan": "individual-pro"},  # no days
                {"code": "P", "kind": "percent", "value": 150},
                {"code": "R", "kind": "percent", "value": 10, "requires": "magic"},
                {"code": "N", "kind": "percent", "value": 10, "plan": "missing"},
                {"code": "K", "kind": "nope"}):
        assert c.post(BASE + "promotions/", {**bad, "reason": "x"}, format="json").status_code == 400, bad
    r = c.patch(f"{BASE}promotions/{uuid}/", {"is_active": True, "budget_cap": 5000, "reason": "go"}, format="json")
    assert r.status_code == 202
    assert Promotion.objects.get(code="PRO7").budget_cap == 5000 and not Promotion.objects.get(code="PRO7").is_active
    _, second = _client("promo-second2@example.test")
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)
    assert Promotion.objects.get(code="PRO7").is_active is True
    r = c.patch(f"{BASE}promotions/{uuid}/", {"is_active": False, "reason": "stop"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["is_active"] is False
    assert c.get(BASE + "promotions/").json()["data"]["promotions"][0]["code"] == "PRO7"


def test_writes_need_a_reason():
    c, _ = _client()
    assert c.post(BASE + "coupons/", {"code": "A", "discount_type": "fixed", "value": 5}, format="json").status_code == 400
    assert c.post(BASE + "promotions/", {"code": "A", "kind": "percent", "value": 5}, format="json").status_code == 400


def test_student_queue_and_decision():
    c, staff = _client()
    u = User.objects.create_user(email="stu@example.test", password=None, role="jobseeker")
    v = promotions.submit_student_verification(u, "Cairo University", "upload:1")
    rows = c.get(BASE + "student-verifications/").json()["data"]["verifications"]
    assert [r["user"] for r in rows] == ["stu@example.test"] and rows[0]["evidence_ref"] == "upload:1"
    assert c.post(f"{BASE}student-verifications/{v.uuid}/decide/", {"approve": "yes", "reason": "x"},
                  format="json").status_code == 400
    r = c.post(f"{BASE}student-verifications/{v.uuid}/decide/",
               {"approve": True, "note": "ID ok", "reason": "checked"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["status"] == "approved"
    assert AuditEvent.objects.filter(action="pricing.student.decide", result="allowed").exists()
    assert promotions.student_ok(u)
    again = c.post(f"{BASE}student-verifications/{v.uuid}/decide/", {"approve": False, "reason": "x"}, format="json")
    assert again.status_code == 409
    assert c.get(BASE + "student-verifications/").json()["data"]["verifications"] == []
    assert len(c.get(BASE + "student-verifications/?status=all").json()["data"]["verifications"]) == 1
    assert StudentVerification.objects.get().decided_by == staff


def test_referral_program_defaults_off_and_switching_on_needs_a_second_approver(pro):
    c, _ = _client()
    assert c.get(BASE + "referral-program/").json()["data"]["program"]["enabled"] is False
    value = {"enabled": True, "reward_plan": "individual-pro", "reward_months": 1, "both_sides": True,
             "yearly_cap_months": 6}
    r = c.put(BASE + "referral-program/", {"value": value, "reason": "launch"}, format="json")
    assert r.status_code == 202 and r.json()["data"]["program"]["enabled"] is False
    assert PricingSetting.objects.get(key="referral_program").value_json["yearly_cap_months"] == 6
    _, second = _client("promo-second3@example.test")
    approvals.decide(approval_id=r.json()["data"]["approval_id"], approver=second, approve=True)
    assert promotions.referral_settings()["enabled"] is True
    off = c.put(BASE + "referral-program/", {"value": {**value, "enabled": False}, "reason": "pause"}, format="json")
    assert off.status_code == 200 and promotions.referral_settings()["enabled"] is False


@pytest.mark.parametrize("patch", [{"reward_plan": "nope"}, {"reward_months": 0}, {"reward_months": 13},
                                   {"yearly_cap_months": 0}, {"enabled": "yes"}])
def test_referral_program_validation(pro, patch):
    c, _ = _client()
    value = {"enabled": False, "reward_plan": "individual-pro", "reward_months": 1, "both_sides": True,
             "yearly_cap_months": 12, **patch}
    assert c.put(BASE + "referral-program/", {"value": value, "reason": "x"}, format="json").status_code == 400
