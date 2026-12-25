"""Write Career's assessment content to a JSON file for the Education product (FT-25 step 3).

    python manage.py export_practice_content --out career_practice_content.json [--include-drafts]

Read only: it changes nothing in the database and holds no personal data.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.assessment.content_export import build_export


class Command(BaseCommand):
    help = "Export assessments and questions (no user data) as JSON for the Education product."

    def add_arguments(self, parser):
        parser.add_argument("--out", required=True, help="File to write.")
        parser.add_argument("--include-drafts", action="store_true", help="Also export draft assessments.")

    def handle(self, *args, **opts):
        path = Path(opts["out"])
        if path.exists():
            raise CommandError(f"{path} exists. Choose a new file name; nothing was overwritten.")
        data = build_export(include_drafts=opts["include_drafts"])
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        questions = sum(len(a["questions"]) for a in data["assessments"])
        self.stdout.write(f"Wrote {len(data['assessments'])} assessments and {questions} questions to {path}")
