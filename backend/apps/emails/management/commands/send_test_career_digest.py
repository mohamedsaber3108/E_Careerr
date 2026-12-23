"""Send ONE test weekly career digest (Arabic and English in one message) to one staff account.

    python manage.py send_test_career_digest --to owner@example.com

Why it exists: the digest switch `weekly_career_digest` is OFF and has never sent. This lets the owner see the real
message, built by the same code as the real digest, before anyone else gets one.

Guard rails (each has a test):
  * the address must belong to a staff or admin account: a job seeker or employer is refused;
  * exactly one message goes out, to that account only, never to a list;
  * the normal sending rules still apply (unsubscribed, suppressed, no marketing consent, email turned off, rate cap):
    if one of them blocks the message the command says which, and sends nothing. It never changes anyone's consent;
  * the tip is the fixed default, so the test never calls the AI model and costs nothing;
  * it works while the switch is OFF, because it sends one message to the owner, not the weekly job.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

TEMPLATE_TYPE = "weekly_career_digest"


class Command(BaseCommand):
    help = "Send one test weekly career digest to a staff account (never to a job seeker)."

    def add_arguments(self, parser):
        parser.add_argument("--to", required=True, help="Email address of a staff or admin account.")

    def handle(self, *args, **opts):
        from apps.emails import policy
        from apps.emails.models import EmailTemplate
        from apps.emails.service import email_service
        from apps.emails.tasks import build_career_digest_context

        email = (opts["to"] or "").strip()
        user = get_user_model().objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError(f"No account has the address {email}.")
        if not (user.is_staff or getattr(user, "role", "") == "admin"):
            raise CommandError("Refused: a test digest goes to a staff or admin account only, never to a user.")
        if not EmailTemplate.objects.filter(template_type=TEMPLATE_TYPE, is_active=True).exists():
            raise CommandError("There is no active email template of type weekly_career_digest.")
        reason = policy.blocked_reason(user, user.email, TEMPLATE_TYPE)
        if reason:
            raise CommandError(f"Not sent: the sending rules block this account ({reason}).")

        context = build_career_digest_context(user, with_ai_tip=False)
        ok, tracking_id = email_service.send_template_email(user=user, template_type=TEMPLATE_TYPE, context_data=context)
        if not ok:
            raise CommandError("Not sent: the mail service did not accept the message (see the log).")
        self.stdout.write(self.style.SUCCESS(f"Sent one test digest to {user.email} (tracking {tracking_id})."))
