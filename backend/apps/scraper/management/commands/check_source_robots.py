from django.core.management.base import BaseCommand, CommandError

from apps.jobs.models import Source
from apps.scraper.compliance import check_robots


class Command(BaseCommand):
    help = "Check robots.txt for sources and record robots_allowed/robots_checked_at (only those fields are written)."

    def add_arguments(self, parser):
        parser.add_argument("--source", help="Source id or uuid; default all sources")

    def handle(self, *args, **opts):
        qs = Source.objects.all()
        if opts.get("source"):
            ident = str(opts["source"])
            qs = qs.filter(pk=int(ident)) if ident.isdigit() else qs.filter(uuid=ident)
            if not qs.exists():
                raise CommandError(f"Source {ident} not found")
        for src in qs:
            result = check_robots(src)
            self.stdout.write(f"{src.slug}: robots_allowed={result}")
