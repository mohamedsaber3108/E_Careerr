"""List companies that look like the same employer (dry run, changes nothing).

    manage.py company_merge_candidates [--limit N]

Reasons: same_domain, same_board_slug. Staff confirm and merge in the sources console
(audit action sources.company_merge); this command never merges.
"""
from django.core.management.base import BaseCommand

from apps.jobs.company_merge import find_candidates


class Command(BaseCommand):
    help = "Dry run: list company merge candidates with reasons. Changes nothing."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **opts):
        rows = find_candidates()[: max(opts["limit"], 1)]
        if not rows:
            self.stdout.write("No merge candidates.")
            return
        for r in rows:
            why = ", ".join(f"{x['reason']}={x['value']}" for x in r["reasons"])
            self.stdout.write(f"keep {r['keep'].name} ({r['keep'].uuid}, {r['keep_jobs']} jobs) <- "
                              f"duplicate {r['duplicate'].name} ({r['duplicate'].uuid}, {r['duplicate_jobs']} jobs): {why}")
        self.stdout.write(f"{len(rows)} candidate(s). Dry run: nothing was changed.")
