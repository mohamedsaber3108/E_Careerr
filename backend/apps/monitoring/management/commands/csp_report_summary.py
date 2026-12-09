"""Prints the stored CSP violation reports of the last N days, grouped by directive and by blocked origin.

Use it before setting CSP_ENFORCE=true: every blocked origin listed here that is a real part of the site must be
added to the policy in apps/core/csp_middleware.py first. Reads counts only (no page address, user or IP).
Reports are kept 8 days, and only while the `csp_reports` switch is ON.
"""
from django.core.management.base import BaseCommand, CommandError

from apps.monitoring import csp_reports


class Command(BaseCommand):
    help = "Group stored CSP violation reports by directive and blocked origin over the last N days."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7, help="days to include (1 to 8, default 7)")

    def handle(self, *args, **options):
        days = options["days"]
        if not 1 <= days <= csp_reports.KEEP_DAYS:
            raise CommandError(f"--days must be between 1 and {csp_reports.KEEP_DAYS}")
        data = csp_reports.grouped(days=days)
        out = self.stdout.write
        out(f"CSP reports, last {days} day(s): {data['total']} total")
        out("")
        out("By directive:")
        for name, n in data["by_directive"].items():
            out(f"  {n:6d}  {name}")
        out("By blocked origin:")
        for name, n in data["by_blocked"].items():
            out(f"  {n:6d}  {name}")
        out("Directive and origin pairs:")
        for r in data["pairs"]:
            out(f"  {r['count']:6d}  {r['directive']}  {r['blocked']}")
        if not data["total"]:
            out("No reports stored. Check that the csp_reports switch is ON before reading this as clean.")
