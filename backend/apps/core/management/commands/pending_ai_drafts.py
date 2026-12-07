"""Read-only: how many AI drafts wait for a staff decision, per type. Changes nothing.

    python manage.py pending_ai_drafts

Prints pending requests per AI-draft action, and how many job summaries exist that have no request yet
(written before the approval rule; they join the queue with `backfill_summary_approvals`; a page view never queues them).
"""
from django.core.management.base import BaseCommand
from django.db.models import Count
from django.utils import timezone

from apps.core import ai_drafts, approvals
from apps.core.models import ApprovalRequest


def backlog() -> dict:
    kinds = sorted(k for k, a in approvals.ACTIONS.items() if a.ai_draft)
    rows = dict(ApprovalRequest.objects.filter(action__in=kinds, status="pending", expires_at__gt=timezone.now())
                .values_list("action").annotate(n=Count("pk")))
    return {"pending": {k: rows.get(k, 0) for k in kinds}, "summaries_without_request": unqueued_summaries().count()}


def unqueued_summaries():
    from apps.jobs.models import JobAISummary

    queued = ApprovalRequest.objects.filter(action=ai_drafts.SUMMARY_ACTION).values_list("payload__summary_id", flat=True)
    return JobAISummary.objects.exclude(pk__in=[i for i in queued if i is not None])


class Command(BaseCommand):
    help = "Print the number of AI drafts waiting for approval, per type (read only)."

    def handle(self, *args, **options):
        data = backlog()
        self.stdout.write("AI drafts waiting for a staff decision:")
        for kind, n in data["pending"].items():
            self.stdout.write(f"  {kind}: {n}")
        self.stdout.write(f"Job summaries with no approval request yet: {data['summaries_without_request']}")
        self.stdout.write(f"Job summaries are shown to visitors only after approval (switch ai_content_approval: "
                          f"{'on' if ai_drafts.approval_required() else 'OFF'}).")
