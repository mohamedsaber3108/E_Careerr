"""P09 AUDIT 12.3 money integrity: integer minor units, balanced ledger, wallet never overdrawn or double applied,
cumulative refunds capped at the paid amount, references keep their format and never change."""
import re
from unittest import mock

import pytest
from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.db import models

from apps.payments import services, wallet
from apps.payments.models import (Invoice, LedgerEntry, LedgerTransaction, Order, Package, Payment, Refund,
                                  RefundRequest, ReferenceImmutable)
from apps.payments.providers.base import ProviderResult

User = get_user_model()
pytestmark = pytest.mark.django_db

MONEY_NAME = re.compile(r"(amount|total|subtotal|discount|price|balance|value)$")
REF = re.compile(r"^[A-Z]-(ORD|PAY|REF|INV|SUB|ADJ|TXN)-\d{8}-[0-9A-Z]{8}$")


def test_every_money_field_in_payments_is_an_integer():
    """Money is stored as integer minor units. Float or Decimal fields would round."""
    bad = []
    for model in django_apps.get_app_config("payments").get_models():
        for f in model._meta.get_fields():
            if isinstance(f, (models.FloatField, models.DecimalField)):
                bad.append(f"{model.__name__}.{f.name}")
            elif isinstance(f, models.Field) and MONEY_NAME.search(f.name) and not isinstance(f, models.JSONField):
                if not isinstance(f, (models.IntegerField, models.BigIntegerField, models.PositiveIntegerField,
                                      models.CharField, models.BooleanField, models.ForeignKey)):
                    bad.append(f"{model.__name__}.{f.name}:{type(f).__name__}")
    assert bad == []


def _paid(email, amount=20000, provider=""):
    user = User.objects.create_user(email=email, password="x")
    pkg = Package.objects.create(name="P", slug=f"p-{email}", price_amount=amount)
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider=provider,
                                 provider_reference="pi_1" if provider else "", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    pay.refresh_from_db()
    return user, order, pay


def test_every_ledger_transaction_sums_to_zero():
    _u, _o, pay = _paid("l@example.com")
    services.refund_payment(payment=pay, amount=5000, reason="partial")
    user = User.objects.create_user(email="w@example.com", password="x")
    wallet.credit(user=user, amount=300, idempotency_key="c1")
    wallet.debit(user=user, amount=100, idempotency_key="d1")
    assert LedgerTransaction.objects.count() == 4
    for txn in LedgerTransaction.objects.all():
        assert txn.is_balanced()
        assert sum(LedgerEntry.objects.filter(transaction=txn).values_list("amount", flat=True)) == 0


def test_partial_refunds_can_never_exceed_the_paid_amount():
    _u, order, pay = _paid("r@example.com", amount=10000)
    services.refund_payment(payment=pay, amount=6000, reason="a")
    with pytest.raises(ValueError):
        services.refund_payment(payment=pay, amount=5000, reason="b")  # 6000 + 5000 > 10000
    with pytest.raises(ValueError):
        services.request_refund(requester=order.user, payment=pay, amount=4001, reason="c")
    services.refund_payment(payment=pay, reason="rest")  # no amount: the remaining 4000
    pay.refresh_from_db(); order.refresh_from_db()
    assert sum(Refund.objects.values_list("amount", flat=True)) == 10000
    assert pay.status == "refunded" and order.status == "refunded"
    with pytest.raises(ValueError):
        services.refund_payment(payment=pay, amount=1, reason="more")


def test_partial_refunds_that_complete_the_payment_revoke_like_a_full_refund():
    _u, order, pay = _paid("rr@example.com", amount=10000)
    services.refund_payment(payment=pay, amount=4000, reason="a")
    pay.refresh_from_db()
    assert pay.status == "succeeded"
    services.refund_payment(payment=pay, amount=6000, reason="b")
    pay.refresh_from_db()
    assert pay.status == "refunded"


def test_a_declined_provider_refund_moves_no_money():
    _u, _o, pay = _paid("d@example.com", amount=10000, provider="stripe")
    declined = ProviderResult(ok=False, provider_reference="re_x", status="declined")
    with mock.patch("apps.payments.providers.get_provider") as gp:
        gp.return_value.refund_payment.return_value = declined
        r = services.refund_payment(payment=pay, amount=10000, reason="x")
    assert r.status == "failed" and r.ledger_transaction is None
    assert LedgerTransaction.objects.count() == 1  # only the sale
    pay.refresh_from_db()
    assert pay.status == "succeeded" and services.refundable_amount(pay) == 10000


def test_wallet_debit_never_overdraws_and_a_replay_is_not_applied_twice():
    user = User.objects.create_user(email="wd@example.com", password="x")
    wallet.credit(user=user, amount=1000, idempotency_key="top-up")
    first = wallet.debit(user=user, amount=700, idempotency_key="buy-1")
    again = wallet.debit(user=user, amount=700, idempotency_key="buy-1")  # replay: same transaction
    assert first.pk == again.pk and wallet.balance(user) == 300
    with pytest.raises(ValueError):
        wallet.debit(user=user, amount=301, idempotency_key="buy-2")
    assert wallet.balance(user) == 300


@pytest.mark.django_db(transaction=True)
def test_parallel_wallet_debits_cannot_both_pass():
    """Two threads race for the same balance. SQLite has no row locks, so this runs on PostgreSQL only;
    on SQLite the lock path is covered by the sequential test above plus the select_for_update in wallet.debit."""
    from django.db import connection

    if connection.vendor == "sqlite":
        pytest.skip("sqlite has no row locks; the lock is exercised on PostgreSQL")
    import threading

    user = User.objects.create_user(email="wp@example.com", password="x")
    wallet.credit(user=user, amount=1000, idempotency_key="top")
    results = []

    def go(key):
        try:
            wallet.debit(user=user, amount=700, idempotency_key=key)
            results.append("ok")
        except ValueError:
            results.append("refused")
        finally:
            connection.close()

    threads = [threading.Thread(target=go, args=(f"k{i}",)) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok", "refused"]
    assert wallet.balance(user) == 300


def test_wallet_debit_locks_the_wallet_row_before_checking():
    user = User.objects.create_user(email="wl@example.com", password="x")
    wallet.credit(user=user, amount=500, idempotency_key="t")
    from apps.payments.models_ledger import LedgerAccount

    real = LedgerAccount.objects.select_for_update
    with mock.patch.object(LedgerAccount.objects, "select_for_update", side_effect=real) as sfu:
        wallet.debit(user=user, amount=100, idempotency_key="x")
    assert sfu.called


def test_references_keep_the_format():
    _u, order, pay = _paid("f@example.com")
    refund = services.refund_payment(payment=pay, amount=100, reason="x")
    req = services.request_refund(requester=order.user, payment=pay, amount=100, reason="y")
    inv = Invoice.objects.get(order=order)
    for ref in (order.reference, pay.reference, refund.reference, req.reference, inv.reference,
                *LedgerTransaction.objects.values_list("reference", flat=True)):
        assert REF.match(ref), ref
    assert order.reference.split("-")[1] == "ORD" and pay.reference.split("-")[1] == "PAY"


@pytest.mark.parametrize("model", [Order, Payment, Refund, RefundRequest, Invoice])
def test_a_stored_reference_can_never_change(model):
    _u, order, pay = _paid(f"i-{model.__name__}@example.com")
    if model is Refund:
        obj = services.refund_payment(payment=pay, amount=100, reason="x")
    elif model is RefundRequest:
        obj = services.request_refund(requester=order.user, payment=pay, amount=100, reason="x")
    elif model is Invoice:
        obj = Invoice.objects.get(order=order)
    else:
        obj = order if model is Order else pay
    before = obj.reference
    obj.reference = "C-ORD-20260101-AAAAAAAA"
    with pytest.raises(ReferenceImmutable):
        obj.save()
    obj.refresh_from_db()
    assert obj.reference == before
    obj.save()  # a normal save keeps working
