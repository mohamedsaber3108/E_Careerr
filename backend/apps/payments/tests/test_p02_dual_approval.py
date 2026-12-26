"""P02 follow-up: dual approval on price changes and on mass (segment/all) grants."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core import approvals
from apps.core.models import AuditEvent
from apps.payments.models import Grant, Plan, PlanPrice

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/payments/admin/pricing/"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _client(email, role="admin"):
    u = User.objects.create_user(email=email, password=None, role=role)
    c = APIClient()
    c.force_authenticate(u)
    return c, u


def _propose_price():
    call_command("seed_pricing_catalog", verbosity=0)
    c, proposer = _client("da-proposer@example.test")
    plan = Plan.objects.get(slug="employer-growth")
    r = c.post(f"{BASE}plans/{plan.uuid}/prices/", {"interval": "month", "amount": 160000, "reason": "raise"},
               format="json")
    assert r.status_code == 201, r.content
    return plan, proposer, r.json()["data"]["approval_id"], r.json()["data"]["price"]["uuid"]


def test_price_change_proposer_cannot_approve_second_staff_can_and_both_are_audited():
    plan, proposer, approval_id, price_uuid = _propose_price()
    assert AuditEvent.objects.filter(action="pricing.price.propose", result="allowed").exists()
    assert AuditEvent.objects.filter(action="approvals.request", actor=proposer).exists()
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=approval_id, approver=proposer, approve=True)
    assert e.value.code == "self_approval_too_early"  # the only approver: ten minutes first
    assert AuditEvent.objects.filter(action="approvals.decide", result="denied", actor=proposer).exists()
    assert not PlanPrice.objects.get(uuid=price_uuid).is_active  # still not live
    _, second = _client("da-second@example.test")
    approvals.decide(approval_id=approval_id, approver=second, approve=True)
    assert PlanPrice.objects.get(uuid=price_uuid).is_active
    assert AuditEvent.objects.filter(action="approvals.approve", actor=second).exists()


def test_a_user_without_pricing_manage_cannot_approve_a_price():
    _, _, approval_id, price_uuid = _propose_price()
    _, nobody = _client("da-nobody@example.test", role="jobseeker")
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(approval_id=approval_id, approver=nobody, approve=True)
    assert not PlanPrice.objects.get(uuid=price_uuid).is_active


@pytest.mark.parametrize("target", [{"target_type": "all"}, {"target_type": "segment", "target_id": "audience:employer"}])
def test_mass_grant_needs_a_second_person_and_is_audited(target):
    call_command("seed_pricing_catalog", verbosity=0)
    c, proposer = _client("dg-proposer@example.test")
    body = {"kind": "extra_limit", "feature": "cv_tailor", "payload": {"amount": 3}, "reason": "outage", **target}
    r = c.post(BASE + "grants/", body, format="json")
    assert r.status_code == 202 and not Grant.objects.exists()
    approval_id = r.json()["data"]["approval_id"]
    assert AuditEvent.objects.filter(action="approvals.request", actor=proposer).exists()
    with pytest.raises(approvals.ApprovalError) as e:
        approvals.decide(approval_id=approval_id, approver=proposer, approve=True)
    assert e.value.code == "self_approval_blocked"
    assert AuditEvent.objects.filter(action="approvals.decide", result="denied", actor=proposer).exists()
    assert not Grant.objects.exists()
    _, second = _client("dg-second@example.test")
    approvals.decide(approval_id=approval_id, approver=second, approve=True)
    g = Grant.objects.get()
    assert g.target_type == target["target_type"] and g.granted_by_id == proposer.pk
    assert AuditEvent.objects.filter(action="approvals.approve", actor=second).exists()
