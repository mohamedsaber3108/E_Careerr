"""
MPGS Hosted Checkout, P1: the server creates the gateway session for the
signed-in buyer's own pending order. The browser sends only the order
reference, never an amount.

POST /api/v1/payments/mpgs/session/   body: {"order": "<order reference>"}
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from apps.core.flags import FeatureEnabled
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from .models import Order, Payment, PaymentAttempt
from .providers import AlexBankConfigError, AlexBankProvider, ProviderError
from .views import PaymentsEnabled

log = logging.getLogger(__name__)

PROVIDER = "alexbank"


class MpgsSessionThrottle(UserRateThrottle):
    """Per-user limit on session creation (each call hits the gateway)."""
    scope = "mpgs_session"

    def get_rate(self):
        return getattr(settings, "MPGS_SESSION_THROTTLE_RATE", "10/min")


class MpgsSessionView(APIView):
    permission_classes = [IsAuthenticated, PaymentsEnabled, FeatureEnabled("checkout", default=False)]
    throttle_classes = [MpgsSessionThrottle]

    def post(self, request):
        # Fail closed before touching the DB or the gateway.
        if not getattr(settings, "PAYMENTS_ENABLED", False):
            return Response({"success": False, "message": "Payments are not open yet"},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)

        ref = request.data.get("order")
        order = None
        payment = None
        if isinstance(ref, str):
            # N1: lock the Order row so parallel calls cannot make two open Payments.
            with transaction.atomic():
                order = (Order.objects.select_for_update()
                         .filter(reference=ref, user=request.user,
                                 status__in=[Order.Status.CREATED, Order.Status.PENDING])
                         .first())
                if order is not None and order.total > 0:
                    payment = self._open_payment(order)
        if order is None:
            return Response({"success": False, "message": "Order not found"},
                            status=status.HTTP_404_NOT_FOUND)
        if order.total <= 0:
            return Response({"success": False, "message": "Nothing to pay"},
                            status=status.HTTP_400_BAD_REQUEST)
        if payment is None:
            return Response({"success": False, "message": "A payment for this order is under review"},
                            status=status.HTTP_409_CONFLICT)

        try:
            session = AlexBankProvider().create_checkout_session(order)
        except AlexBankConfigError:
            log.error("MPGS not configured for order %s", order.reference)
            return Response({"success": False, "message": "Payments are not available"},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except ProviderError as e:
            log.warning("MPGS session failed for order %s: %s", order.reference, e)
            return Response({"success": False, "message": "Payment provider error, try again"},
                            status=status.HTTP_502_BAD_GATEWAY)

        # P2 compares the browser's resultIndicator with this stored value.
        PaymentAttempt.objects.create(
            payment=payment, provider=PROVIDER, succeeded=True, http_status=200,
            response_payload={"session_id": session.session_id,
                              "successIndicator": session.success_indicator},
        )
        return Response({"success": True, "data": {
            "order": order.reference, "session_id": session.session_id,
        }})

    @staticmethod
    def _open_payment(order):
        """Caller holds the Order row lock. Returns the open Payment (created if
        none), or None while an earlier payment is under review (PROCESSING)."""
        base = Payment.objects.filter(order=order, provider=PROVIDER)
        if base.filter(status=Payment.Status.PROCESSING).exists():
            return None
        payment = base.filter(
            status__in=[Payment.Status.CREATED, Payment.Status.PENDING]).first()
        if payment is None:
            # The gateway order id is our order reference (Retrieve Order uses it).
            payment = Payment.objects.create(
                order=order, amount=order.total, currency=order.currency,
                provider=PROVIDER, status=Payment.Status.PENDING,
                platform_code=order.platform_code, provider_reference=order.reference)
        return payment
