from django.core.management.base import BaseCommand

from apps.monitoring import security_summary


class Command(BaseCommand):
    help = ("Create security summary history rows from security summaries sent before runs were stored. "
            "Safe to run again: notifications that already have a run are skipped.")

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=30, help="Newest notifications to read (default 30)")

    def handle(self, *args, limit, **opts):
        created = security_summary.backfill_from_notifications(max(1, limit))
        self.stdout.write(f"Created {created} summary run(s) from old notifications.")
