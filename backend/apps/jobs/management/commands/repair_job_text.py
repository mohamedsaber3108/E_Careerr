"""Take back the defaults that were invented when a source said nothing: "on site", "mid", "full time", "technology".

A value is taken back only when nothing supports it: the stored provenance has no trace of the source giving it and
the title and location do not say it either. If the source does state it, the next sighting of the job fills it in
again (enrich.fill_missing). Resumable: each finished row is marked in field_provenance, so a second run goes on.

    python manage.py repair_job_text --dry-run
    python manage.py repair_job_text --batch 500
"""
from collections import Counter

from django.core.management.base import BaseCommand

from apps.jobs.models import Job
from apps.scraper.pipeline.job_facts import NOT_STATED, level_of, parse_source_date
from apps.scraper.pipeline.normalizer import infer_work_arrangement, normalize_employment_type
from apps.scraper.pipeline.text import to_plain

DONE_KEY = "_defaults_repaired"
# Until December 2026 these connectors stored the last EDIT as the posting date in raw_data; it proves nothing.
UPDATE_DATE_PLATFORMS = {"greenhouse", "comeet", "gem", "jobscore", "eightfold"}
_MODE_KEYS = ("remote_type", "workplaceType", "workplace_type", "location_type", "workplace")


def repaired(job) -> dict:
    """The columns to change on this job. Empty when every value has support."""
    prov, raw = job.field_provenance or {}, job.raw_data if isinstance(job.raw_data, dict) else {}
    new = {}
    said = next((str(raw[k]) for k in _MODE_KEYS if isinstance(raw.get(k), str) and raw[k]), "")
    mode = infer_work_arrangement(said, job.title, job.location or "")
    if mode and mode != job.location_type:
        new.update(location_type=mode, work_arrangement=mode)
    elif not mode and job.location_type == "onsite" and "work_arrangement" not in prov:
        new.update(location_type=NOT_STATED, work_arrangement=None)
    if job.experience_level == "mid" and "experience_level" not in prov \
            and level_of(job.title, str(raw.get("experience_level") or "")) == NOT_STATED:
        new["experience_level"] = NOT_STATED
    if job.employment_type == "full_time" and "employment_type" not in prov \
            and not normalize_employment_type(str(raw.get("employment_type") or "")):
        new["employment_type"] = None
    if job.industry == "technology" and getattr(job.company, "industry", "") in ("", "other"):
        new["industry"] = "other"
    if job.posted_at_source == "first_seen" and job.ats_platform not in UPDATE_DATE_PLATFORMS:
        day = parse_source_date(raw.get("posted_at"))
        if day and day <= job.posted_at:
            new.update(posted_at=day, posted_at_source="source")
    if "<" in (job.description or "") or "&lt;" in (job.description or ""):
        text = to_plain(job.description)
        if text and text != job.description:
            new["description"] = text
    return new


class Command(BaseCommand):
    help = "Replace invented job defaults with 'not stated' on collected jobs."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=500)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        counts, last = Counter(), 0
        while True:
            jobs = list(Job.objects.filter(pk__gt=last, source_type="scraped").select_related("company")
                        .order_by("pk")[:max(1, options["batch"])])
            if not jobs:
                break
            last = jobs[-1].pk
            for job in jobs:
                if (job.field_provenance or {}).get(DONE_KEY):
                    continue
                counts["checked"] += 1
                new = repaired(job)
                counts.update(new.keys())
                if not options["dry_run"]:
                    # An update, not save(): updated_at means "last seen on the employer's site".
                    Job.objects.filter(pk=job.pk).update(
                        **new, field_provenance={**(job.field_provenance or {}), DONE_KEY: True})
        word = "would change" if options["dry_run"] else "changed"
        self.stdout.write(f"checked {counts.pop('checked', 0)}; {word}: {dict(sorted(counts.items()))}")
        if not options["dry_run"]:
            self.stdout.write("Next: refresh the search index so filters see the new values.")
