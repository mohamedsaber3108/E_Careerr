"""Set the `is_visible` field on every job document already in the Typesense index.

Read-only by default: it counts how many jobs are visible and hidden under the public-list rule
(apps.jobs.visibility) and says whether the index still lacks the field. With --apply it adds the field to the
collection if needed, then updates the documents in batches (partial update, one `is_visible` value each).
Jobs that are not in the index are skipped and counted, never created. Safe to run again.

Run it once after deploying the search change, before search traffic depends on the filter:
    python manage.py reindex_jobs_visibility            # report only
    python manage.py reindex_jobs_visibility --apply    # write
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.jobs.models import Job
from apps.jobs.visibility import is_publicly_visible
from apps.search.service import IS_VISIBLE_FIELD, JOBS_COLLECTION, get_search_service

DEFAULT_BATCH = 500


class Command(BaseCommand):
    help = "Report (default) or write (--apply) the is_visible field of indexed jobs, in batches."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write to the index (default: report only)")
        parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH, help="Documents per request")

    def handle(self, *args, **options):
        batch_size = options["batch_size"]
        if batch_size < 1:
            raise CommandError("--batch-size must be at least 1")
        apply = options["apply"]
        plugin = get_search_service().primary

        visible = hidden = 0
        updated = missing = failed = 0
        last_id = 0
        if apply:
            try:
                if plugin.ensure_field(JOBS_COLLECTION, IS_VISIBLE_FIELD):
                    self.stdout.write("Added the is_visible field to the collection.")
            except Exception as exc:
                raise CommandError(f"Could not read or change the collection: {exc}")

        while True:
            batch = list(Job.objects.filter(id__gt=last_id).order_by("id")[:batch_size])
            if not batch:
                break
            last_id = batch[-1].id
            docs = [{"id": str(j.id), "is_visible": is_publicly_visible(j)} for j in batch]
            visible += sum(d["is_visible"] for d in docs)
            hidden += sum(not d["is_visible"] for d in docs)
            if apply:
                try:
                    result = plugin.update_documents_batch(JOBS_COLLECTION, docs)
                except Exception as exc:
                    raise CommandError(f"Batch ending at job {last_id} failed: {exc}. Run again to continue.")
                updated += result["updated"]
                missing += result["missing"]
                failed += result["failed"]
                self.stdout.write(f"  up to job {last_id}: updated {updated}, not in index {missing}, failed {failed}")

        self.stdout.write(f"Jobs in database: {visible + hidden} (visible {visible}, hidden {hidden}).")
        if not apply:
            self.stdout.write("Report only. Nothing was written. Use --apply to update the index.")
            return
        style = self.style.SUCCESS if not failed else self.style.WARNING
        self.stdout.write(style(f"Done. Updated {updated}, not in index {missing}, failed {failed}."))
