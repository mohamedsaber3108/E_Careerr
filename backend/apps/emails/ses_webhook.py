"""Amazon SES delivery notifications through an SNS HTTPS subscription: POST /emails/ses-webhook/.

* The SNS signature is verified with the signing certificate (the certificate address must be an https
  sns.<region>.amazonaws.com address). A message that does not verify is refused with 403 and changes nothing.
* A subscription confirmation is confirmed only after the same check (and only for the configured topic, when
  SES_SNS_TOPIC_ARN is set).
* Idempotent: every SNS MessageId is stored once (SesEvent); a repeat is answered 200 and ignored.
* SES_SNS_TOPIC_ARN must be set: with it empty every request is refused (403).
* Hard bounces and complaints add the address to the suppression list (apps.outreach.OutreachSuppression) and mark the
  contact, but only when mail.messageId belongs to a CenterRecipient we sent and the address is that recipient's.
  Soft bounces only mark the recipient row. (EmailLog keeps no provider message id, so it cannot be matched.)
"""
from __future__ import annotations

import base64
import json
import logging
import re

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import center_service as svc
from .models_center import CenterRecipient, EmailContact, SesEvent

logger = logging.getLogger(__name__)
_CERT_HOST = re.compile(r"^sns\.[a-z0-9-]+\.amazonaws\.com(\.cn)?$")
_SIGNED = {
    "Notification": ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type"),
    "SubscriptionConfirmation": ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"),
    "UnsubscribeConfirmation": ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"),
}


def _aws_url_ok(url: str) -> bool:
    from urllib.parse import urlparse

    p = urlparse(url or "")
    return p.scheme == "https" and bool(_CERT_HOST.match(p.hostname or "")) and not p.username


def _fetch_cert(url: str) -> bytes:
    cached = cache.get("ses:cert:" + url)
    if cached:
        return cached
    if cache.get("ses:certfail:" + url):  # a failed fetch is not tried again for a minute: no outbound call per request
        raise RuntimeError("signing certificate fetch failed recently")
    import requests

    try:
        r = requests.get(url, timeout=5, allow_redirects=False)  # a redirect would leave the checked amazonaws.com host
        if r.status_code != 200:
            raise RuntimeError(f"signing certificate fetch answered {r.status_code}")
    except Exception:
        cache.set("ses:certfail:" + url, 1, 60)
        raise
    cache.set("ses:cert:" + url, r.content, 86400)
    return r.content


def string_to_sign(msg: dict) -> bytes | None:
    keys = _SIGNED.get(msg.get("Type"))
    if keys is None:
        return None
    out = ""
    for k in keys:
        if k in msg:
            out += f"{k}\n{msg[k]}\n"
    return out.encode()


def verify(msg: dict) -> bool:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        url = msg.get("SigningCertURL", "")
        if not _aws_url_ok(url):
            return False
        data = string_to_sign(msg)
        if data is None:
            return False
        algo = hashes.SHA256() if msg.get("SignatureVersion") == "2" else hashes.SHA1()  # noqa: S303 (SNS version 1)
        cert = x509.load_pem_x509_certificate(_fetch_cert(url))
        cert.public_key().verify(base64.b64decode(msg["Signature"]), data, padding.PKCS1v15(), algo)
        return True
    except Exception:
        return False


def _recipients(message_id: str):
    return CenterRecipient.objects.filter(message_id=message_id) if message_id else CenterRecipient.objects.none()


def _handle_event(body: dict) -> str:
    kind = (body.get("eventType") or body.get("notificationType") or "").lower()
    mail = body.get("mail") or {}
    mid = str(mail.get("messageId") or "")
    now = timezone.now()
    recs = list(_recipients(mid))
    # Only a message this system sent can suppress an address, and only the address it was sent to.
    known = {r.email.strip().lower() for r in recs}
    if kind == "delivery":
        for r in recs:
            svc.mark(r, "delivered_at")
    elif kind == "bounce":
        b = body.get("bounce") or {}
        hard = b.get("bounceType") == "Permanent"
        addrs = [str(x.get("emailAddress", "")).lower() for x in b.get("bouncedRecipients", []) if x.get("emailAddress")]
        for r in recs:
            svc.mark(r, "bounced_at")
        if hard:
            for a in (x for x in addrs if x in known):
                svc.suppress(a, "bounce", "ses hard bounce")
                EmailContact.objects.filter(email=a).update(status=EmailContact.BOUNCED)
    elif kind == "complaint":
        addrs = [str(x.get("emailAddress", "")).lower()
                 for x in (body.get("complaint") or {}).get("complainedRecipients", []) if x.get("emailAddress")]
        for r in recs:
            svc.mark(r, "complained_at")
        for a in (x for x in addrs if x in known):
            svc.suppress(a, "unsubscribe", "ses complaint")
            EmailContact.objects.filter(email=a).update(status=EmailContact.COMPLAINED)
    else:
        return "ignored"
    return kind


@csrf_exempt
@require_POST
def ses_webhook(request):
    try:
        msg = json.loads(request.body.decode("utf-8"))
        if not isinstance(msg, dict):
            raise ValueError
    except ValueError:
        return HttpResponse(status=400)
    if not verify(msg):
        return HttpResponse(status=403)
    # SES_SNS_TOPIC_ARN is required: without it a validly signed message from anyone's AWS topic would be accepted.
    topic = getattr(settings, "SES_SNS_TOPIC_ARN", "")
    if not topic or msg.get("TopicArn") != topic:
        return HttpResponse(status=403)
    kind = msg.get("Type")
    if kind == "SubscriptionConfirmation":
        if _aws_url_ok(msg.get("SubscribeURL", "")):
            try:
                import requests

                requests.get(msg["SubscribeURL"], timeout=5, allow_redirects=False)
            except Exception:
                logger.warning("ses_webhook subscription confirm failed")
                return HttpResponse(status=502)
        return JsonResponse({"ok": True})
    if kind != "Notification":
        return JsonResponse({"ok": True})
    try:
        body = json.loads(msg.get("Message") or "{}")
    except ValueError:
        return HttpResponse(status=400)
    try:
        with transaction.atomic():
            event = SesEvent.objects.create(
                sns_message_id=str(msg.get("MessageId"))[:100],
                event_type=str(body.get("eventType") or body.get("notificationType") or "")[:30],
                ses_message_id=str((body.get("mail") or {}).get("messageId") or "")[:200])
            _handle_event(body)
    except IntegrityError:
        return JsonResponse({"ok": True, "duplicate": True})
    return JsonResponse({"ok": True, "event": event.event_type})
