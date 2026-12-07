"""P09 review Medium: the two-person threshold counts what is already refunded on the payment."""
import pytest
from django.contrib.auth import get_user_model

from apps.payments import services
from apps.payments.models import Package, Payment, PricingSetting

pytestmark = pytest.mark.django_db
User = get_user_model()


def test_small_refunds_that_add_up_past_the_threshold_need_a_second_person():
    PricingSetting.objects.update_or_create(key="refund_approval", defaults={"value_json": {"threshold_minor": 5000}})
    user = User.objects.create_user(email="rt@example.com", password="x")
    pkg = Package.objects.create(name="P", slug="pkg-rt", price_amount=10000, currency="EGP", audience="employer")
    order = services.create_order(user=user, package=pkg)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    pay.refresh_from_db()

    assert not services.refund_needs_second_approver(4000, pay)  # one person may do this one
    services.refund_payment(payment=pay, amount=4000, reason="first piece")
    assert not services.refund_needs_second_approver(2000)  # alone, the piece is under the threshold
    assert services.refund_needs_second_approver(2000, pay)  # but 4000 + 2000 is over it
