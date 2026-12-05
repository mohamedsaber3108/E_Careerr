"""Measure how many publicly visible jobs have a verified direct apply link.

Read-only: runs SELECT queries only and never writes to the database.
"Visible" is exactly what the public job list shows
(apps.jobs.visibility.public_visible_jobs).

Run on production (read-only), from the backend directory:

    python manage.py direct_apply_report --output audit/direct_apply_baseline.md

Add --json to print the numbers as JSON on stdout.
"""
import json
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db.models import Count, Q
from django.utils import timezone

from apps.jobs.visibility import public_visible_jobs
from apps.verification.models import is_blocked_domain


def _pct(part, total):
    return round(100.0 * part / total, 1) if total else 0.0


def build_report():
    qs = public_visible_jobs()
    verified_q = Q(apply_url_verified=True) & ~Q(direct_apply_url="")
    missing_q = Q(direct_apply_url="")
    week_ago = timezone.now() - timedelta(days=7)

    totals = qs.aggregate(
        total=Count("id"),
        verified=Count("id", filter=verified_q),
        missing=Count("id", filter=missing_q),
        unverified=Count("id", filter=~missing_q & ~Q(apply_url_verified=True)),
        checked_7d=Count("id", filter=Q(apply_url_checked_at__gte=week_ago)),
    )

    rows = (
        qs.values("source__name")
        .annotate(visible=Count("id"), verified=Count("id", filter=verified_q))
        .order_by("-visible", "source__name")
    )
    by_source = [
        {
            "source": r["source__name"] or "(no source)",
            "visible": r["visible"],
            "verified": r["verified"],
            "percent": _pct(r["verified"], r["visible"]),
        }
        for r in rows
    ]

    blocked = 0
    for url in qs.exclude(direct_apply_url="").values_list("direct_apply_url", flat=True).iterator():
        if is_blocked_domain(url):
            blocked += 1

    return {
        "generated_at": timezone.now().isoformat(),
        "total_visible": totals["total"],
        "verified_direct": totals["verified"],
        "verified_percent": _pct(totals["verified"], totals["total"]),
        "missing_direct_url": totals["missing"],
        "unverified_direct_url": totals["unverified"],
        "blocked_aggregator_host": blocked,
        "checked_last_7_days": totals["checked_7d"],
        "by_source": by_source,
    }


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
