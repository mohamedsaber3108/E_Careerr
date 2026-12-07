"""P09 review High 2: approving a refund request is locked and never ends APPROVED with a failed refund."""
from unittest import mock

import pytest
from django.contrib.auth import get_user_model

from apps.payments import services
from apps.payments.models import FinancialAuditLog, Package, Payment, Refund, RefundRequest
from apps.payments.providers.base import ProviderResult

pytestmark = pytest.mark.django_db
User = get_user_model()


def _setup(tag, provider=""):
    user = User.objects.create_user(email=f"ra-{tag}@test.com", password="x")
    pkg = Package.objects.create(name=f"P {tag}", slug=f"pkg-ra-{tag}", price_amount=10000,
                                 currency="EGP", audience="employer")
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP",
                                 provider=provider, provider_reference="pi_ra" if provider else "",
                                 status="pending")
    services.mark_order_paid(order=order, payment=pay)
    pay.refresh_from_db()
    maker = User.objects.create_user(email=f"ra-m-{tag}@test.com", password="x", role="admin")
    checker = User.objects.create_user(email=f"ra-c-{tag}@test.com", password="x", role="admin")
    return pay, services.request_refund(requester=maker, payment=pay, reason="r"), checker


def test_two_stale_handles_approve_only_once():
    pay, req, checker = _setup("dbl")
    stale = RefundRequest.objects.get(pk=req.pk)  # a second approver loaded the request while it was PENDING
    services.approve_refund_request(refund_request=req, approver=checker)
    with pytest.raises(ValueError):
        services.approve_refund_request(refund_request=stale, approver=checker)
    assert Refund.objects.filter(payment=pay).count() == 1


@pytest.mark.django_db(transaction=True)
def test_booking_failure_after_the_provider_refunded_leaves_a_traceable_processing_row():
    pay, req, checker = _setup("orph", provider="stripe")
    fake = mock.Mock()
    fake.refund_payment.return_value = ProviderResult(ok=True, provider_reference="re_orph", status="succeeded",
                                                      raw={})
    with mock.patch("apps.payments.providers.get_provider", return_value=fake), \
            mock.patch("apps.payments.services.post_transaction", side_effect=RuntimeError("ledger down")):
        with pytest.raises(RuntimeError):
            services.refund_payment(payment=pay, amount=2000, reason="orphan check")
    row = Refund.objects.get(payment=pay)
    assert fake.refund_payment.call_count == 1
    assert row.status == Refund.Status.PROCESSING and row.provider_refund_id == "re_orph"
    assert row.ledger_transaction_id is None


def test_a_claimed_request_cannot_be_approved_or_rejected_again():
    pay, req, checker = _setup("claim")
    refund = services.begin_refund(payment=pay, amount=req.amount, reason="r")
    RefundRequest.objects.filter(pk=req.pk).update(executed_refund=refund)  # an approval is mid-flight
    req.refresh_from_db()
    with pytest.raises(ValueError):
        services.approve_refund_request(refund_request=req, approver=checker)
    with pytest.raises(ValueError):
        services.reject_refund_request(refund_request=req, approver=checker)


def test_declined_refund_leaves_request_pending():
    pay, req, checker = _setup("decl", provider="stripe")
    fake = mock.Mock()
    fake.refund_payment.return_value = ProviderResult(ok=False, provider_reference="", status="failed", raw={})
    with mock.patch("apps.payments.providers.get_provider", return_value=fake):
        with pytest.raises(services.RefundDeclined):
            services.approve_refund_request(refund_request=req, approver=checker)
    req.refresh_from_db(); pay.refresh_from_db()
    assert req.status == RefundRequest.Status.PENDING and req.executed_refund is None and req.resolved_at is None
    assert pay.status == Payment.Status.SUCCEEDED
    assert Refund.objects.get(payment=pay).status == Refund.Status.FAILED  # kept as evidence
    assert FinancialAuditLog.objects.filter(action="refund.failed").exists()
    assert not FinancialAuditLog.objects.filter(action="refund_request.approved").exists()
    assert services.refundable_amount(pay) == pay.amount  # a failed refund does not use up the balance
