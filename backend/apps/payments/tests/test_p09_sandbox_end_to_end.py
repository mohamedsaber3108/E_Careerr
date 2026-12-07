"""P09: local sandbox end to end against a fake gateway that exists only in this test.

checkout -> pay -> webhook -> grant -> invoice (VAT) -> two-person refund -> revoke.
Every ledger transaction sums to zero and no reference changes. The fake is injected by patching the factory
used by the views; the real factory never knows its name, and the shipped test double refuses to run without DEBUG.
"""
import re
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.core.models import FeatureFlag
from apps.payments.models import (FinancialAuditLog, Invoice, LedgerEntry, LedgerTransaction, Order, Package,
                                  Payment, Plan, PlanPrice, PricingSetting, Refund, RefundRequest, Subscription)
from apps.payments.providers.base import PaymentProvider, ProviderError, ProviderResult, get_provider

pytestmark = pytest.mark.django_db
User = get_user_model()
REF = re.compile(r"^C-(ORD|PAY|REF|INV|TXN)-\d{8}-[0-9A-Z]{8}$")


class FakeGateway(PaymentProvider):
    """Test-only gateway: records calls, never touches a network."""

    name = "fakepay"

    def __init__(self):
        self.created, self.refunded = [], []
        self.event = {}

    def create_payment(self, *, amount, currency, reference, metadata=None):
        self.created.append((amount, currency, reference))
        return ProviderResult(ok=True, provider_reference=f"fp_{reference}", status="created",
                              checkout_url="https://sandbox.fakepay.invalid/pay")

    def verify_payment(self, provider_reference):
        return ProviderResult(ok=True, provider_reference=provider_reference, status="captured")

    def refund_payment(self, *, provider_reference, amount):
        self.refunded.append((provider_reference, amount))
        return ProviderResult(ok=True, provider_reference=f"re_{provider_reference}", status="refunded")

    def parse_webhook(self, *, body, headers):
        if headers.get("X-Fake-Signature") != "valid":
            raise ProviderError("bad signature")
        return dict(self.event)


@pytest.fixture
def gw(settings):
    settings.PAYMENTS_ENABLED = True
    for key in ("checkout",):
        FeatureFlag.objects.update_or_create(key=key, defaults={"label": key, "is_enabled": True})
    cache.clear()
    fake = FakeGateway()
    with mock.patch("apps.payments.views.get_provider", return_value=fake), \
            mock.patch("apps.payments.providers.get_provider", return_value=fake), \
            mock.patch("apps.accounts.mfa.RequiresStepUp.has_permission", return_value=True):
        yield fake


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def _webhook(fake, payment, status, signature="valid"):
    fake.event = {"event_id": f"evt-{status}-{payment.reference}", "event_type": f"payment.{status}",
                  "provider_reference": payment.provider_reference, "status": status, "signature_valid": True,
                  "amount": payment.amount, "currency": payment.currency, "raw": {}}
    return APIClient().post("/api/v1/payments/webhooks/fakepay/", {}, format="json",
                            HTTP_X_FAKE_SIGNATURE=signature)


def _all_refs():
    refs = {}
    for model in (Order, Payment, Invoice, Refund, RefundRequest, LedgerTransaction):
        for pk, ref in model.objects.values_list("pk", "reference"):
            refs[(model.__name__, pk)] = ref
    return refs


def test_full_money_flow_against_a_fake_gateway(gw):
    PricingSetting.objects.update_or_create(key="vat", defaults={"value_json": {"rate_percent": 14}})
    plan = Plan.objects.create(slug="sbx-pro", name_en="Pro", name_ar="برو", audience="individual")
    pkg = Package.objects.create(name="Pro monthly", slug="sbx-pro-m", price_amount=11400, interval="month")
    PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=11400, version=1, is_active=True)
    buyer = User.objects.create_user(email="buyer@example.com", password="x")

    # checkout: the server prices it; a tampered amount is ignored
    r = _client(buyer).post("/api/v1/payments/checkout/", {"package": "sbx-pro-m", "provider": "fakepay",
                                                           "amount": 1}, format="json")
    assert r.status_code == 200 and r.json()["data"]["checkout_url"].startswith("https://sandbox.")
    order = Order.objects.get()
    payment = Payment.objects.get()
    assert gw.created == [(11400, "EGP", order.reference)]
    assert (order.status, payment.status) == ("pending", "processing")
    refs_at_checkout = _all_refs()

    # a forged webhook is refused and changes nothing
    assert _webhook(gw, payment, "paid", signature="forged").status_code == 400
    assert Subscription.objects.count() == 0

    # pay -> webhook -> grant -> invoice
    assert _webhook(gw, payment, "paid").status_code == 200
    assert _webhook(gw, payment, "paid").status_code == 200  # delivered twice, granted once
    order.refresh_from_db(); payment.refresh_from_db()
    assert (order.status, payment.status) == ("paid", "succeeded")
    sub = Subscription.objects.get()
    assert sub.status == "active" and sub.plan == plan and sub.order == order
    inv = Invoice.objects.get(order=order)
    items = dict(inv.items.values_list("description", "amount"))
    assert items == {"Pro monthly": 10000, "VAT 14% (included)": 1400} and inv.total == 11400

    # two-person refund: maker opens a request, checker approves, the gateway refunds
    maker = User.objects.create_user(email="maker@example.com", password="x", role="admin")
    checker = User.objects.create_user(email="checker@example.com", password="x", role="admin")
    r = _client(maker).post("/api/v1/payments/admin/refund/", {"payment_reference": payment.reference,
                                                               "reason": "sandbox test"}, format="json")
    assert r.status_code == 202 and gw.refunded == []
    req = RefundRequest.objects.get()
    assert _client(maker).post(f"/api/v1/payments/admin/refund-requests/{req.reference}/decide/",
                               {"decision": "approve"}, format="json").status_code == 400
    assert _client(checker).post(f"/api/v1/payments/admin/refund-requests/{req.reference}/decide/",
                                 {"decision": "approve"}, format="json").status_code == 200
    assert gw.refunded == [(payment.provider_reference, 11400)]

    # revoke
    order.refresh_from_db(); payment.refresh_from_db(); sub.refresh_from_db()
    assert (order.status, payment.status, sub.status) == ("refunded", "refunded", "cancelled")
    assert Refund.objects.get().status == "succeeded"
    assert FinancialAuditLog.objects.filter(action="refund.issued", after__entitlement_revoked=True).exists()

    # books: every transaction sums to zero; sale and refund cancel out
    assert LedgerTransaction.objects.count() == 2
    for txn in LedgerTransaction.objects.all():
        assert sum(LedgerEntry.objects.filter(transaction=txn).values_list("amount", flat=True)) == 0
    from apps.payments import analytics

    assert analytics.reconcile()["exception_count"] == 0

    # references: well formed, and none changed during the flow
    final = _all_refs()
    for key, ref in refs_at_checkout.items():
        assert final[key] == ref
    assert all(REF.match(ref) for ref in final.values()), final


def test_the_fake_is_not_selectable_and_the_shipped_double_needs_debug(settings, monkeypatch):
    with pytest.raises(ProviderError):
        get_provider("fakepay")
    settings.DEBUG = False
    monkeypatch.setenv("ALEXBANK_ALLOW_MOCK", "1")
    with pytest.raises(ProviderError):
        get_provider("alexbank_mock")
    from django.core.exceptions import ImproperlyConfigured

    from apps.core import startup_checks

    with pytest.raises(ImproperlyConfigured):
        startup_checks.assert_no_mock_providers_in_production()


def test_readiness_command_prints_names_only_and_fails_while_items_are_missing(settings, capsys, monkeypatch):
    settings.MPGS_API_PASSWORD = "super-secret-value"
    settings.BILLING_SELLER_NAME = ""
    with pytest.raises(SystemExit) as e:
        call_command("payments_readiness")
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "super-secret-value" not in out
    assert "MISSING  seller details on invoices" in out and "BILLING_SELLER_NAME" in out
    assert "MISSING  webhook signature test on sandbox" in out
    assert out.startswith("PAYMENTS_ENABLED is ")
    assert Order.objects.count() == 0  # read-only
