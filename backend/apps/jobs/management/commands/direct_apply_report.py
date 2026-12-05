"""Measure how many publicly visible jobs have a verified direct apply link.

Read-only: runs SELECT queries only and never writes to the database.
"Visible" is exactly what the public job list shows
(apps.jobs.visibility.public_visible_jobs).

Run on production (read-only), from the backend directory:

    python manage.py direct_apply_report --output audit/direct_apply_baseline.md

Add --json to print the numbers as JSON on stdout.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.jobs.direct_apply_metrics import build_report


def render_markdown(r):
    lines = [
        "# Direct apply link baseline",
        "",
        f"Generated: {r['generated_at']}",
        "",
        "| Metric | Count |",
        "|---|---|",
        f"| Total visible jobs | {r['total_visible']} |",
        f"| With verified direct link | {r['verified_direct']} ({r['verified_percent']}%) |",
        f"| Missing direct url | {r['missing_direct_url']} |",
        f"| Direct url present, unverified | {r['unverified_direct_url']} |",
        f"| Apply host on blocked aggregator domain | {r['blocked_aggregator_host']} |",
        f"| Checked in last 7 days | {r['checked_last_7_days']} |",
        "",
        "## By source",
        "",
        "| Source | Visible | Verified | % |",
        "|---|---|---|---|",
    ]
    for s in r["by_source"]:
        lines.append(f"| {s['source']} | {s['visible']} | {s['verified']} | {s['percent']} |")
    return "\n".join(lines) + "\n"


class Command(BaseCommand):
    help = "Report the share of visible jobs with a verified direct apply link, by source (read-only)."

    def add_arguments(self, parser):
        parser.add_argument("--output", default="audit/direct_apply_baseline.md")
        parser.add_argument("--json", action="store_true", help="Print the report as JSON.")

    def handle(self, *args, **options):
        report = build_report()
        path = Path(options["output"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_markdown(report), encoding="utf-8")
        if options["json"]:
            self.stdout.write(json.dumps(report, indent=2))
        else:
            self.stdout.write(f"Wrote {path}")
