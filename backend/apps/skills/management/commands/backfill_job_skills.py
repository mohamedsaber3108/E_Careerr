"""Store the skills that visible jobs name in their own text. Dry run unless --write. No model, no network.

    python manage.py backfill_job_skills --limit 500            # counts only
    python manage.py backfill_job_skills --write                # all visible jobs, resumable
    python manage.py backfill_job_skills --write --after 81234  # continue after a job id
"""
from collections import Counter

from django.core.management.base import BaseCommand

from apps.skills.job_skills import store


class Command(BaseCommand):
    help = "Fill JobSkill rows from job titles and descriptions (dry run by default)."

    def add_arguments(self, parser):
        parser.add_argument("--write", action="store_true")
        parser.add_argument("--limit", type=int, default=0)
        parser.add_argument("--after", type=int, default=0, help="Only jobs with a larger id.")

    def handle(self, *args, **options):
        from apps.jobs.visibility import public_visible_jobs

        jobs = public_visible_jobs().filter(pk__gt=options["after"]).select_related("company").order_by("pk")
        if options["limit"]:
            jobs = jobs[:options["limit"]]
        seen = with_skills = empty = last = 0
        top = Counter()
        for job in jobs.iterator(chunk_size=200):
            seen, last = seen + 1, job.pk
            empty += not (job.description or "").strip()
            found = store(job, dry_run=not options["write"])
            with_skills += bool(found)
            top.update(found)
        self.stdout.write(f"{'written' if options['write'] else 'dry run'}: jobs={seen} with_skills={with_skills} "
                          f"empty_text={empty} last_id={last}")
        self.stdout.write("top: " + ", ".join(f"{n} {c}" for n, c in top.most_common(15)))
