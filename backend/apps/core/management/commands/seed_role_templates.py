"""Create editable copies of the built-in staff role bundles (spec 01 task 1.3).

Safe to run many times: existing rows are left as they are, so edits made in
the admin are never overwritten.
"""
from django.core.management.base import BaseCommand

from apps.core import rbac
from apps.core.models import CustomRole

SKIP = ("super_admin", "admin")


class Command(BaseCommand):
    help = "Seed editable role templates from apps.core.rbac.ROLE_BUNDLES."

    def handle(self, *args, **options):
        created = 0
        for key, (_level, label, perms) in rbac.ROLE_BUNDLES.items():
            if key in SKIP:
                continue
            _, was_created = CustomRole.objects.get_or_create(
                name=label,
                defaults={"description": f"Template of the built-in {key} role.",
                          "permissions": list(perms), "is_template": True},
            )
            created += int(was_created)
        self.stdout.write(f"role templates created: {created}")
