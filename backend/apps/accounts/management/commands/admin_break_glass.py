"""Server-side emergency access for a Super Admin who cannot pass the authenticator step (M20.3b).

    python manage.py admin_break_glass --email owner@example.com --minutes 30 --reason "lost phone and recovery codes"

Prints a one-time code once. The account types it on the two-step page instead of an authenticator code. It works
once, for that account, until the window ends. The issue is audited (actor "cli"), raises a critical security
notification and e-mails the account owner. Run it only on the server, as the app user.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.accounts import break_glass


class Command(BaseCommand):
    help = "Make a one-time break-glass code that lets one Super Admin skip the authenticator once."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--minutes", type=int, default=30)
        parser.add_argument("--reason", required=True)

    def handle(self, *args, **opts):
        user = get_user_model().objects.filter(email__iexact=opts["email"]).first()
        if user is None:
            raise CommandError("No user with this e-mail.")
        try:
            code, row = break_glass.issue(user, minutes=opts["minutes"], reason=opts["reason"])
        except break_glass.BreakGlassError as exc:
            raise CommandError(str(exc))
        self.stdout.write(f"Break-glass code for user {user.pk} (valid until {row.expires_at:%Y-%m-%d %H:%M} UTC, one use):")
        self.stdout.write(code)
        self.stdout.write("Give it to the account owner over a safe channel. It is not stored and cannot be shown again.")
