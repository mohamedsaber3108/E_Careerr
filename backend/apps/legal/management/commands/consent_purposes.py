"""Print the consent purpose catalogue (read-only). Usage: manage.py consent_purposes [--json]"""
import json

from django.core.management.base import BaseCommand
from django.utils import translation

from apps.legal.consent_purposes import ALIASES, CONSENT_PURPOSES


class Command(BaseCommand):
    help = "Print the consent purpose catalogue and the aliases that map onto it."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true")

    def handle(self, *args, **opts):
        rows = []
        for p in CONSENT_PURPOSES.values():
            with translation.override("ar"):
                label_ar = str(p.label)
            rows.append({
                "id": p.id, "label": str(p.label), "label_ar": label_ar, "legal_basis": str(p.legal_basis),
                "default": p.default, "required": p.required, "read_by": list(p.read_by),
                "aliases": sorted(a for a, t in ALIASES.items() if t == p.id and a != p.id),
            })
        if opts["json"]:
            self.stdout.write(json.dumps(rows, ensure_ascii=False, indent=2))
            return
        for r in rows:
            self.stdout.write(f"{r['id']}: {r['label']} / {r['label_ar']} default={r['default']} "
                              f"required={r['required']} aliases={','.join(r['aliases']) or '-'}")
