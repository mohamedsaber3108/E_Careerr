"""Public contact form (AUDIT 13): POST /api/v1/core/contact/.

Anyone can send a message from the Contact page. The endpoint
- validates every field (lengths, e-mail, a fixed topic list, no line breaks in short fields),
- is throttled per trusted client IP (5 per hour) and per sender address hash (3 per hour),
- ignores bots that fill the hidden `website` field (answers 200 and sends nothing),
- sends the message to the support mailbox through Django's configured e-mail backend, with the sender as Reply-To,
- raises a staff notification (category `users`) that holds the message, so it is never lost when e-mail is down,
- writes an audit row that holds the topic and a hash of the sender, not the message text.
It answers 202 when at least one of mail or staff notification worked, and 503 only when both failed.
"""
from __future__ import annotations

import hashlib
import logging
import re
import time

from django.conf import settings
from django.core.mail import EmailMessage
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle
from rest_framework.views import APIView

from apps.core import audit
from apps.core.admin_notifications import raise_notification

logger = logging.getLogger(__name__)

TOPICS = {
    "general": "General inquiry",
    "quote": "Request a quote",
    "support": "Technical support",
    "employers": "Employers & hiring",
    "billing": "Billing",
    "partnerships": "Partnerships",
}
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ContactThrottle(AnonRateThrottle):
    """5 per hour per client IP. `get_ident` reads the trusted client address: with REST_FRAMEWORK NUM_PROXIES set
    (production settings, one proxy) it takes the address the proxy appended, not whatever the caller put in
    X-Forwarded-For, so a new header value per request does not get a new bucket."""

    scope = "contact"
    rate = "5/hour"


class ContactSenderThrottle(SimpleRateThrottle):
    """3 per hour per sender e-mail address (hash), whatever the IP, so one address cannot be flooded from many IPs."""

    scope = "contact_sender"
    rate = "3/hour"

    def get_cache_key(self, request, view):
        email = request.data.get("email") if hasattr(request.data, "get") else None
        if not isinstance(email, str) or not email.strip():
            return None  # the serializer rejects it; nothing to key on
        return self.cache_format % {"scope": self.scope, "ident": sender_hash(email)}


class ContactSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=100, trim_whitespace=True)
    email = serializers.EmailField(max_length=254)
    topic = serializers.ChoiceField(choices=list(TOPICS), default="general")
    message = serializers.CharField(min_length=10, max_length=3000, trim_whitespace=True)
    locale = serializers.ChoiceField(choices=["en", "ar"], default="en", required=False)
    website = serializers.CharField(required=False, allow_blank=True, max_length=200)  # honeypot

    def validate_name(self, value):
        if "\n" in value or "\r" in value:
            raise serializers.ValidationError("Use one line.")
        return _CONTROL.sub("", value)

    def validate_message(self, value):
        return _CONTROL.sub("", value)


def sender_hash(email: str) -> str:
    """Pseudonymous key of a sender: the first 16 hex characters of sha256 of the lower-cased e-mail address.

    Stored in the staff notification's `entity_ref` (``contact:<hash>``) and in the audit row target, so the
    messages of one address can be found for export and erasure without a new table.
    """
    return hashlib.sha256((email or "").strip().lower().encode()).hexdigest()[:16]


CONTACT_REF_PREFIX = "contact:"


def contact_messages_for(email: str):
    """Staff notifications that hold contact messages sent from this e-mail address."""
    from apps.core.models import AdminNotification

    return AdminNotification.objects.filter(entity_ref=f"{CONTACT_REF_PREFIX}{sender_hash(email)}")


def support_recipient() -> str:
    return getattr(settings, "CONTACT_RECIPIENT_EMAIL", "") or "support@usamif.com"


class ContactView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [ContactThrottle, ContactSenderThrottle]

    def post(self, request):
        ser = ContactSerializer(data=request.data)
        if not ser.is_valid():
            return Response({"success": False, "data": None, "message": "Please check the form.",
                             "errors": ser.errors}, status=status.HTTP_400_BAD_REQUEST)
        d = ser.validated_data
        if d.get("website"):
            # A bot filled the hidden field. Look successful, send nothing.
            return Response({"success": True, "data": {"received": True}, "message": "Message received.", "errors": None})

        topic_label = TOPICS[d["topic"]]
        key = sender_hash(d["email"])
        body = f"Topic: {topic_label}\nName: {d['name']}\nEmail: {d['email']}\nLanguage: {d.get('locale', 'en')}\n\n{d['message']}\n"

        mailed = False
        try:
            EmailMessage(
                subject=f"[USAM contact] {topic_label}", body=body,
                from_email=settings.DEFAULT_FROM_EMAIL, to=[support_recipient()], reply_to=[d["email"]],
            ).send(fail_silently=False)
            mailed = True
        except Exception:
            logger.error("contact_mail_failed", exc_info=True)

        notified = raise_notification(
            category="users", severity="info", title=f"Contact form: {topic_label}"[:200],
            dedupe_key=f"contact:{key}:{int(time.time() * 1000)}", body=body, entity_ref=f"{CONTACT_REF_PREFIX}{key}",
        ) is not None

        audit.record(request=request, action="contact.message", target=f"{CONTACT_REF_PREFIX}{key}",
                     result="allowed" if (mailed or notified) else "error",
                     after={"topic": d["topic"], "mailed": mailed, "notified": notified, "locale": d.get("locale", "en")})

        if not (mailed or notified):
            return Response({"success": False, "data": None, "message": "We could not send your message. Please email us instead.",
                             "errors": ["unavailable"]}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"success": True, "data": {"received": True}, "message": "Message received.", "errors": None},
                        status=status.HTTP_202_ACCEPTED)
