from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.monitoring import test_history


class Command(BaseCommand):
    help = "Import a JUnit XML test report: python manage.py import_test_report junit.xml --sha <commit>"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--sha", required=True, help="commit the run belongs to")
        parser.add_argument("--label", default="", help="optional label, for example the CI job name")

    def handle(self, *args, path, sha, label, **opts):
        file = Path(path)
        if not file.is_file():
            raise CommandError(f"file not found: {path}")
        try:
            run = test_history.import_report(file.read_bytes(), sha, label)
        except test_history.ReportError as exc:
            raise CommandError(str(exc))
        flakes = run.sha and test_history.TestFlake.objects.filter(passed_run=run).count()
        self.stdout.write(f"run {run.pk}: {run.passed} passed, {run.failed} failed, {run.skipped} skipped, "
                          f"{run.duration_seconds}s, {flakes} flaky")
