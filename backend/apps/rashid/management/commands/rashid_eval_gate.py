"""
Run the Rashid eval gate (AI-10) and print the pass rate per mode and for the policy tests.

    python manage.py rashid_eval_gate          # table; exit code 1 when the gate fails
    python manage.py rashid_eval_gate --json   # the same report as JSON

No network and no live model. Everything runs in one transaction that is rolled back, so no data is kept.
"""
import json

from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

# The gate lives with the tests: it swaps the model for a fake, which production code may not do.
from apps.rashid.tests.eval_gate import format_report, run_gate


class Command(BaseCommand):
    help = "Run the Rashid eval gate: bilingual scripted tasks per mode with the no-key and fake-model paths."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", help="Print the report as JSON.")

    def handle(self, *args, **options):
        try:
            with transaction.atomic():
                report = run_gate()
                transaction.set_rollback(True)  # keep nothing the gate wrote
        finally:
            cache.clear()  # the gate switches the rashid_brain flag; do not leave it cached
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=1) if options["json"] else format_report(report))
        if not report["ok"]:
            raise CommandError("Rashid eval gate failed: " + "; ".join(report["violations"]))
