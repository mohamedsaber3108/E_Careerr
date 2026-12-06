"""Server-side break-glass for a locked-out Super Admin: remove one user's authenticator.

    python manage.py reset_staff_mfa --email owner@example.com --reason "lost phone"

The user is signed out everywhere (refresh tokens blacklisted), gets an e-mail, and enrols again at the next
sign-in. The reset is written to the audit log with actor "cli". Run it only on the server, as the app user.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.mfa import _notify_user
from apps.accounts.models_mfa import StaffMFA
from apps.accounts.admin_session import revoke_user_sessions as revoke_sessions
from apps.core.models import AuditEvent


class Command(BaseCommand):
    help = "Remove a staff user's authenticator so they can enrol a new one."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--reason", required=True)

    def handle(self, *args, **opts):
        user = get_user_model().objects.filter(email__iexact=opts["email"]).first()
        if user is None:
            raise CommandError("No user with this e-mail.")
        device = StaffMFA.objects.filter(user=user).first()
        if device is None:
            raise CommandError("This user has no authenticator.")
        confirmed = device.confirmed
        device.delete()
        revoked = revoke_sessions(user)
        AuditEvent.objects.create(
            actor=None, actor_email="cli", action="mfa.reset", target=f"user:{user.pk}", result="allowed",
            reason=opts["reason"][:500], before={"mfa_confirmed": confirmed},
            after={"mfa_confirmed": False, "sessions_revoked": revoked},
        )
        _notify_user(user, "Your two-step sign-in was reset",
                     "An administrator removed the authenticator from your account on the server and signed you out. "
                     "Sign in again and set up a new authenticator.")
        self.stdout.write(f"Authenticator removed for user {user.pk}; {revoked} sessions ended. "
                          "They enrol again at next sign-in.")
