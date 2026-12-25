"""Create the draft "Plans v2" on the admin page Plan changes. Changes nothing for customers.

    python manage.py load_plans_v2
"""
from django.core.management.base import BaseCommand, CommandError

from apps.payments import plan_changes, plans_v2
from apps.payments.admin_pricing import _Bad
from apps.payments.models import PlanChange


class Command(BaseCommand):
    help = "Create the plans v2 draft (idempotent; nothing goes live until a person publishes it)."

    def handle(self, *args, **opts):
        existing = PlanChange.objects.filter(title=plans_v2.TITLE).exclude(status=PlanChange.Status.DISCARDED).first()
        if existing:
            self.stdout.write(f"The draft is already there ({existing.status}). Nothing was changed.")
            return
        try:
            payload = plan_changes.clean(plans_v2.payload())
        except _Bad as e:
            raise CommandError(f"{e.message} Run seed_pricing_catalog first.") from e
        change = PlanChange.objects.create(title=plans_v2.TITLE, payload=payload)
        self.stdout.write(self.style.SUCCESS(
            f"Draft created with {len(plan_changes.diff(payload))} changes. Open Plan changes in the admin to check "
            f"and publish it. Draft number {change.pk}."))
