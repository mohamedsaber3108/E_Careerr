"""Build Rashid's knowledge-base collections from platform data (spec 05 R2.1). Safe to run again: unchanged
sources change nothing. Stops unless the `rashid_kb_builder` switch is on.

    python manage.py build_rashid_kb                      # every collection
    python manage.py build_rashid_kb --kind company_facts --kind salary_data
    python manage.py build_rashid_kb --limit 50           # a sample; retires nothing
"""
import json

from django.core.management.base import BaseCommand, CommandError

from apps.core import flags
from apps.rashid.brain import kb_builder


class Command(BaseCommand):
    help = "Build Rashid knowledge collections (skills, salary estimates, verified companies, platform help)."

    def add_arguments(self, parser):
        parser.add_argument("--kind", action="append", choices=kb_builder.KINDS, help="Collection to build (repeat).")
        parser.add_argument("--limit", type=int, default=None, help="Records per collection (a sample run).")

    def handle(self, *args, **opts):
        if not flags.is_enabled(kb_builder.FLAG_KEY, default=False):
            raise CommandError(f"The '{kb_builder.FLAG_KEY}' switch is off. Turn it on in Feature switches first.")
        result = kb_builder.build(opts.get("kind") or None, limit=opts.get("limit"))
        from apps.core.audit import record

        record(action="rashid.kb.build", target="kb:" + ",".join(result), result="allowed",
               reason=json.dumps(result)[:500])
        self.stdout.write(json.dumps(result, indent=2))
