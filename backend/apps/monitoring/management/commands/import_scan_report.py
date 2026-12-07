from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.monitoring import scan_import


class Command(BaseCommand):
    help = "Import a scan result: python manage.py import_scan_report --kind pip-audit|npm-audit|gitleaks file.json"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--kind", required=True, choices=scan_import.KINDS)
        parser.add_argument("--label", default="")

    def handle(self, *args, path, kind, label, **opts):
        file = Path(path)
        if not file.is_file():
            raise CommandError(f"file not found: {path}")
        try:
            r = scan_import.import_scan(kind, file.read_bytes(), label)
        except scan_import.ScanError as exc:
            raise CommandError(str(exc))
        self.stdout.write(f"scan {r.pk} ({r.kind}): {r.total} findings "
                          f"(critical {r.critical}, high {r.high}, moderate {r.moderate}, low {r.low})")
