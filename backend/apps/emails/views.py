"""
Email tracking views.
Handles open tracking, click tracking, and unsubscribe.
"""

from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
import logging
from urllib.parse import urlparse

from .models import EmailLog, EmailTemplate

logger = logging.getLogger(__name__)


# 1x1 transparent GIF pixel
TRACKING_PIXEL = (
    b'\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff'
    b'\x00\x00\x00\x21\xf9\x04\x01\x00\x00\x00\x00\x2c\x00\x00\x00\x00'
    b'\x01\x00\x01\x00\x00\x02\x02\x44\x01\x00\x3b'
)


def _center_mark(tracking_id, field):
    """Open or click of an Email Center message (apps.emails.models_center.CenterRecipient)."""
    from .center_service import mark
    from .models_center import CenterRecipient

    rec = CenterRecipient.objects.filter(tracking_id=tracking_id).first()
    if rec is None:
        logger.warning(f"Tracking ID not found: {tracking_id}")
    else:
        mark(rec, field)


@method_decorator(csrf_exempt, name='dispatch')
class TrackOpenView(View):
    """
    Track email open via tracking pixel.
    Returns a 1x1 transparent GIF.
    """
    
    def get(self, request, tracking_id):
        try:
            email_log = EmailLog.objects.get(tracking_id=tracking_id)
            
            if not email_log.opened:
                email_log.opened = True
                email_log.opened_at = timezone.now()
                email_log.save()
                logger.info(f"Email opened: {email_log.recipient} - {email_log.subject}")
        
        except EmailLog.DoesNotExist:
            _center_mark(tracking_id, "opened_at")  # a Center campaign mail has its own tracking row
        
        # Return transparent pixel
        return HttpResponse(TRACKING_PIXEL, content_type='image/gif')


@method_decorator(csrf_exempt, name='dispatch')
class TrackClickView(View):
    """
    Track email link click and redirect to destination.
    Validates URL to prevent open redirect attacks.
    """
    
    # Hosts a tracked email link may send the reader to. The check is on the
    # parsed host name only: the old regex fallback matched
    # "https://localhost:@evil.example/" (host evil.example), an open redirect.
    SAFE_HOSTS = ("jobs.usamif.com", "www.jobs.usamif.com")
    DEV_HOSTS = ("localhost", "127.0.0.1")

    def _is_safe_url(self, url):
        """Check if URL is safe for redirect."""
        from django.conf import settings

        if not url:
            return False

        url_lower = url.lower().strip()
        if url_lower.startswith(('javascript:', 'data:', 'vbscript:')):
            return False

        # Must start with https://
        if not url_lower.startswith('https://'):
            return False

        try:
            parsed = urlparse(url.strip())
            hostname = (parsed.hostname or '').lower()
            if parsed.username or parsed.password:
                return False
            if hostname in self.SAFE_HOSTS:
                return True
            # Local hosts only while developing.
            if settings.DEBUG and hostname in self.DEV_HOSTS:
                return True
            return False
        except Exception:
            return False

    def get(self, request, tracking_id):
        destination = request.GET.get('url', '/')
        
        # Validate URL
        if not self._is_safe_url(destination):
            logger.warning("Unsafe redirect attempt blocked (target not logged)")
            destination = '/'  # Default to home
        
        try:
            email_log = EmailLog.objects.get(tracking_id=tracking_id)
            
            if not email_log.clicked:
                email_log.clicked = True
                email_log.clicked_at = timezone.now()
                email_log.save()
                logger.info("Email link clicked: log %s", email_log.pk)
        
        except EmailLog.DoesNotExist:
            _center_mark(tracking_id, "clicked_at")
        
        return HttpResponseRedirect(destination)


UNSUBSCRIBE_SALT = "emails.unsubscribe"
UNSUBSCRIBE_MAX_AGE = 60 * 60 * 24 * 365  # a link in an old mail must keep working for a year


def unsubscribe_token(user) -> str:
    """Signed, expiring token for one-click unsubscribe links (finding F6)."""
    from django.core import signing

    return signing.TimestampSigner(salt=UNSUBSCRIBE_SALT).sign(str(user.pk))


@method_decorator(csrf_exempt, name='dispatch')
class UnsubscribeView(View):
    """
    Handle email unsubscribe requests.

    The link carries a signed token, not the raw user id: before (F6), anyone
    could unsubscribe any user by trying ids 1, 2, 3...

    POST is the RFC 8058 one-click request a mail client sends for the List-Unsubscribe-Post header; it needs
    no CSRF token because the signed token in the address is the proof.
    """

    def post(self, request, token):
        return self.get(request, token)

    def get(self, request, token):
        from django.contrib.auth import get_user_model
        from django.core import signing
        User = get_user_model()
        
        try:
            user_id = signing.TimestampSigner(salt=UNSUBSCRIBE_SALT).unsign(token, max_age=UNSUBSCRIBE_MAX_AGE)
        except signing.BadSignature:
            return HttpResponse(
                "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>Link not valid - USAM Career</title></head>"
                "<body><p>This unsubscribe link is not valid or has expired. "
                "Sign in and change email alerts in your notification settings.</p>"
                "<p dir=\"rtl\" lang=\"ar\">رابط إلغاء الاشتراك غير صالح أو انتهت مدته. "
                "سجّل الدخول وغيّر التنبيهات من إعدادات الإشعارات.</p></body></html>",
                status=400,
            )

        try:
            user = User.objects.get(pk=user_id)
            
            # The real gate for marketing email is legal.MarketingPreference
            # (apps/legal/services.py can_send_marketing). The old code set
            # profile.email_alerts_enabled, which is not a model field, so the
            # save stored nothing and the unsubscribe silently did nothing.
            from apps.legal.models import MarketingPreference

            pref, _ = MarketingPreference.objects.get_or_create(user=user)
            pref.email_marketing_opt_in = False
            pref.unsubscribed_at = timezone.now()
            pref.save(update_fields=["email_marketing_opt_in", "unsubscribed_at"])
            
            logger.info("User %s unsubscribed from emails", user.pk)
            
            return HttpResponse(
                """
                <!DOCTYPE html>
                <html>
                <head>
                    <meta charset="utf-8">
                    <title>Unsubscribed - USAM Career</title>
                    <style>
                        body { font-family: Arial, sans-serif; text-align: center; padding: 50px; }
                        .container { max-width: 500px; margin: 0 auto; }
                        h1 { color: #2563eb; }
                        p { color: #666; }
                    </style>
                </head>
                <body>
                    <div class="container">
                        <h1>You've been unsubscribed</h1>
                        <p>You will no longer receive email alerts from USAM Career.</p>
                        <p>You can re-enable notifications in your account settings.</p>
                    </div>
                </body>
                </html>
                """,
                content_type='text/html'
            )
        
        except User.DoesNotExist:
            return HttpResponse("User not found", status=404)


class EmailPreviewView(View):
    """
    Preview email template (admin only).
    """
    
    def get(self, request, template_id):
        from django.contrib.admin.views.decorators import staff_member_required
        from django.utils.decorators import method_decorator
        
        # Check if user is staff
        if not request.user.is_staff:
            return HttpResponse("Unauthorized", status=403)
        from apps.accounts import mfa

        if mfa.django_block_reason(request):
            return HttpResponse("Two-step sign-in is required", status=403)
        
        template = get_object_or_404(EmailTemplate, id=template_id)
        
        # Sample context for preview
        context = {
            'user': request.user,
            'site_url': request.build_absolute_uri('/'),
            'unsubscribe_url': '#unsubscribe',
            'jobs': [
                {'title': 'Software Engineer', 'company': 'Tech Corp', 'location': 'Cairo, Egypt'},
                {'title': 'Product Manager', 'company': 'Startup Inc', 'location': 'Remote'},
            ],
            'total_jobs': 2,
            'stats': {
                'new_jobs': 150,
                'total_companies': 50,
            }
        }
        
        from django.template import Template, Context
        html_content = Template(template.html_body).render(Context(context))
        
        return HttpResponse(html_content, content_type='text/html')


@method_decorator(csrf_exempt, name='dispatch')
class CenterUnsubscribeView(View):
    """Unsubscribe from an Email Center message.

    GET only shows a confirm page (mail scanners and link previews open links; they must not unsubscribe anyone).
    POST unsubscribes: the button on that page, and the RFC 8058 one-click request a mail client sends for the
    List-Unsubscribe-Post header. The signed token holds the recipient's tracking id, so one address cannot
    unsubscribe another. The token does not expire, so the link in an old mail keeps working.
    """

    _STYLE = ("<style>body{font-family:Inter,Cairo,Arial,sans-serif;background:#f5f7fa;margin:0;padding:48px 16px;"
              "color:#1f2937}.card{max-width:460px;margin:0 auto;background:#fff;border-radius:12px;padding:28px 24px;"
              "box-shadow:0 1px 4px rgba(0,0,0,.12);text-align:center}.card+.card{margin-top:16px}h1{font-size:20px;"
              "margin:0 0 10px}p{color:#4b5563;line-height:1.6;margin:0 0 14px}button{background:#2563eb;color:#fff;"
              "border:0;border-radius:8px;padding:11px 22px;font-size:15px;cursor:pointer}</style>")

    def _page(self, title, en, ar, button=False, status=200):
        form = ('<div class="card"><form method="post"><button type="submit">Unsubscribe / إلغاء الاشتراك</button>'
                "</form></div>" if button else "")
        return HttpResponse(
            '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<meta name="robots" content="noindex"><title>{title}</title>{self._STYLE}</head><body>'
            f'<div class="card"><p>{en}</p></div><div class="card" dir="rtl" lang="ar"><p>{ar}</p></div>'
            f"{form}</body></html>", status=status)

    def get(self, request, token):
        from .center_service import recipient_from_unsub_token

        if recipient_from_unsub_token(token) is None:
            return self._invalid()
        return self._page(
            "Unsubscribe", "Do you want to stop receiving email from USAM Career? Press the button to confirm.",
            "هل تريد التوقف عن استلام رسائل البريد من USAM Career؟ اضغط الزر للتأكيد.", button=True)

    def _invalid(self):
        return self._page("Link not valid", "This unsubscribe link is not valid.", "رابط إلغاء الاشتراك غير صالح.",
                          status=400)

    def post(self, request, token):
        from .center_service import apply_unsubscribe, recipient_from_unsub_token

        rec = recipient_from_unsub_token(token)
        if rec is None:
            return self._invalid()
        apply_unsubscribe(rec)
        return self._page("Unsubscribed", "You have been unsubscribed and will not receive more email from us.",
                          "تم إلغاء اشتراكك ولن تصلك رسائل أخرى منا.")
