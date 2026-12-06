"""Queue approval requests for job summaries written before the approval rule. Dry run unless --apply.

    python manage.py backfill_summary_approvals              # shows what would be queued
    python manage.py backfill_summary_approvals --apply --limit 200

At most 500 per run, oldest first, so the queue grows in steps a person can work through. Run it again for more.
Nothing is published: each request waits for a staff member to approve it with a reason.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core import ai_drafts
from apps.core.management.commands.pending_ai_drafts import unqueued_summaries

MAX_LIMIT = 500


class Command(BaseCommand):
    help = "Queue approval requests for existing AI job summaries (dry run by default, capped at 500 per run)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Create the requests. Without it nothing changes.")
        parser.add_argument("--limit", type=int, default=100, help=f"How many to queue (1 to {MAX_LIMIT}, default 100).")

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= MAX_LIMIT:
            raise CommandError(f"--limit must be between 1 and {MAX_LIMIT}.")
        waiting = unqueued_summaries()
        total = waiting.count()
        batch = list(waiting.select_related("job").order_by("generated_at")[:limit])
        if not options["apply"]:
            self.stdout.write(f"DRY RUN: {len(batch)} of {total} summaries would be queued. Add --apply to do it.")
            return
        for row in batch:
            with transaction.atomic():
                ai_drafts.request_summary_publish(row)
        self.stdout.write(f"Queued {len(batch)} of {total} summaries. {total - len(batch)} still without a request.")
