"""Check that every go-live feature has an admin screen or a written gap (ADM-19).

    python manage.py feature_admin_map           # exit 1 when a feature has no entry or a screen does not resolve
    python manage.py feature_admin_map --write   # also render docs/go-live/FEATURE_ADMIN_MAP.md

The mapping lives in apps/core/feature_admin_map.py.
"""
from django.core.management.base import BaseCommand, CommandError

from apps.core import feature_admin_map, go_live

DOC_PATH = go_live.REPO_ROOT / "docs" / "go-live" / "FEATURE_ADMIN_MAP.md"


class Command(BaseCommand):
    help = "Verify the feature-to-admin-screen map; --write renders docs/go-live/FEATURE_ADMIN_MAP.md."

    def add_arguments(self, parser):
        parser.add_argument("--write", action="store_true", help="render docs/go-live/FEATURE_ADMIN_MAP.md")

    def handle(self, *args, **opts):
        if not go_live.repo_files_available():
            raise CommandError("docs/go-live/feature_inventory.json not found: run from a full checkout.")
        inv = go_live.load_inventory()
        found = feature_admin_map.problems(inv)
        if found:
            raise CommandError("feature admin map problems:\n" + "\n".join(f"  {p}" for p in found))
        if opts["write"]:
            DOC_PATH.write_text(feature_admin_map.render_markdown(inv), encoding="utf-8")
            self.stdout.write(f"wrote {DOC_PATH}")
        self.stdout.write("feature admin map OK: every feature has a screen or a written gap")
