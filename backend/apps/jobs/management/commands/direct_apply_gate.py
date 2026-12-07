"""Spec 02 release gate: no visible job may show Apply without a verified direct link.

Read-only (SELECT queries only). Builds on the same "visible" definition as direct_apply_report
(apps.jobs.visibility.public_visible_jobs) and prints:
  - visible jobs, visible jobs with Apply shown, and how many of those are verified direct on a non-aggregator host;
  - visible jobs without a verified direct link (labelled, or hidden when the admin policy is "hide");
  - up to 20 offenders as job id and host (never full URLs).

Exit code 1 when the BlockedDomain table lacks any aggregator on a fixed list (LinkedIn, Indeed, Wuzzuf, Bayt,
Naukri, Glassdoor and others), and when any visible job shows Apply without a verified direct link. With --strict it also exits 1 when
any visible job lacks a verified direct link (the "100% of visible jobs" target, which holds under the "hide" policy).

Run on production (read-only), from the backend directory:

    python manage.py direct_apply_gate --strict

Add --json to print the numbers as JSON.
"""
import json

from django.core.management.base import BaseCommand, CommandError

from apps.jobs.direct_apply_metrics import gate_report


class Command(BaseCommand):
    help = "Read-only release gate: every Apply button must lead to a verified direct link."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--strict", action="store_true",
                            help="also fail when any visible job lacks a verified direct link")

    def handle(self, *args, **opts):
        r = gate_report()
        if opts["json"]:
            self.stdout.write(json.dumps(r, indent=2))
        else:
            self.stdout.write(f"Policy for jobs without a verified link: {r['unverified_policy']}")
            self.stdout.write(f"Visible jobs:                                   {r['visible_jobs']}")
            self.stdout.write(f"Visible with Apply shown:                       {r['visible_with_apply_shown']}")
            self.stdout.write(f"  of those verified direct, non-aggregator host: {r['apply_shown_verified_direct_non_aggregator']}")
            self.stdout.write(f"Visible without a verified direct link:         {r['visible_without_verified_direct_link']}")
            self.stdout.write(f"Offenders (Apply shown, no verified link):      {r['offender_count']}")
            for o in r["offenders"]:
                self.stdout.write(f"  job {o['id']}  host {o['host']}")
        if r["blocklist_missing"]:
            raise CommandError("GATE FAILED: the blocked-domain list lacks known aggregators: "
                               + ", ".join(r["blocklist_missing"]))
        if r["offender_count"]:
            raise CommandError(f"GATE FAILED: {r['offender_count']} visible job(s) show Apply without a verified direct link.")
        if opts["strict"] and r["visible_without_verified_direct_link"]:
            raise CommandError(
                f"GATE FAILED (strict): {r['visible_without_verified_direct_link']} visible job(s) have no verified direct link."
            )
        if not opts["json"]:
            self.stdout.write("GATE PASSED")
