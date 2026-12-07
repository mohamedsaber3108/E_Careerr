"""
MPGS (AlexBank Mastercard Gateway) notification receiver.

POST /api/v1/payments/webhooks/mpgs/   JSON body, no login, no CSRF (no session auth).

The secret header proves the sender. The body is never trusted for money: it is read only for the order
reference. Retrieve Order (mpgs_confirm.confirm_order) is the only proof of payment.

Answers: 401 wrong or missing secret (audit row written, no secret value logged); 400 body is not JSON;
503 when the gateway cannot be reached (MPGS retries, and the same notification id is processed again);
200 for everything else, including duplicates, unknown orders and payments switched off.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from . import mpgs_confirm
from .models import FinancialAuditLog, WebhookEvent
from .providers import ProviderError

log = logging.getLogger(__name__)

PROVIDER = "mpgs"
MAX_BODY_BYTES = 64 * 1024
ID_MAX_LEN = 200


class MpgsWebhookThrottle(AnonRateThrottle):
    """Per-IP limit. MPGS retries a 429, so a burst is delayed, not lost."""
    scope = "mpgs_webhook"

    def get_rate(self):
        return getattr(settings, "MPGS_WEBHOOK_THROTTLE_RATE", "120/min")


def _client_ip(request):
    return request.META.get("REMOTE_ADDR") or None


def _secret_ok(request) -> bool:
    expected = str(getattr(settings, "MPGS_WEBHOOK_SECRET", "") or "")
    if not expected:
        return False  # fail closed: no secret configured means nothing is accepted
    header = getattr(settings, "MPGS_WEBHOOK_SECRET_HEADER", "X-Notification-Secret")
    given = request.headers.get(header, "")
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _notification_id(request, raw: bytes) -> str:
    header = getattr(settings, "MPGS_WEBHOOK_ID_HEADER", "X-Notification-Id")
    value = (request.headers.get(header, "") or "").strip()[:ID_MAX_LEN]
    # A retry of the same notification has the same body, so a body hash dedupes when the gateway sends no id.
    return value or "body-" + hashlib.sha256(raw).hexdigest()


def _order_reference(data) -> str:
    order = data.get("order") if isinstance(data, dict) else None
    ref = order.get("id") if isinstance(order, dict) else None
    return ref if isinstance(ref, str) else ""


class MpgsWebhookView(APIView):
    authentication_classes: list = []  # no session, so no CSRF check and no login
    permission_classes = [AllowAny]
    throttle_classes = [MpgsWebhookThrottle]

    def post(self, request):
        if not _secret_ok(request):
            FinancialAuditLog.objects.create(
                action="webhook.rejected", entity_type="Webhook", entity_ref=PROVIDER,
                ip_address=_client_ip(request), context={"reason": "bad or missing secret"})
            log.warning("MPGS notification rejected: bad or missing secret")
            return Response({"success": False, "message": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED)

        raw = request.body[: MAX_BODY_BYTES + 1]
        if len(raw) > MAX_BODY_BYTES:
            return Response({"success": False, "message": "Body too large"},
                            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return Response({"success": False, "message": "Body is not JSON"}, status=status.HTTP_400_BAD_REQUEST)

        reference = _order_reference(data)
        event, created = WebhookEvent.objects.get_or_create(
            provider=PROVIDER, provider_event_id=_notification_id(request, raw),
            defaults={"event_type": "notification", "signature_valid": True,
                      "status": WebhookEvent.Status.VERIFIED,
                      "payload": {"order_id": reference[:60]}})  # the body is not stored
        if not created and event.status in (WebhookEvent.Status.PROCESSED, WebhookEvent.Status.IGNORED):
            return Response({"success": True, "message": "duplicate ignored"})

        if not getattr(settings, "PAYMENTS_ENABLED", False):
            return self._finish(event, WebhookEvent.Status.IGNORED, "payments are off: recorded only")
        if not reference:
            return self._finish(event, WebhookEvent.Status.IGNORED, "no order id in the notification")

        try:
            outcome = mpgs_confirm.confirm_order(reference)
        except ProviderError as e:
            event.status = WebhookEvent.Status.FAILED
            event.error = f"gateway unavailable: {type(e).__name__}"
            event.save(update_fields=["status", "error"])
            log.warning("MPGS notification for %s: gateway unavailable (%s)", reference, type(e).__name__)
            return Response({"success": False, "message": "Gateway unavailable, retry"},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)

        done = outcome in (mpgs_confirm.PAID, mpgs_confirm.ALREADY_PAID)
        return self._finish(event, WebhookEvent.Status.PROCESSED if done else WebhookEvent.Status.IGNORED,
                            "" if done else f"outcome: {outcome}")

    @staticmethod
    def _finish(event, state, detail):
        event.status = state
        event.error = detail
        event.processed_at = timezone.now()
        event.save(update_fields=["status", "error", "processed_at"])
        return Response({"success": True})
