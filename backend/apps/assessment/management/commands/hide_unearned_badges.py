"""Hide test badges that no passed attempt supports. Until December 2026 a user could write one for themselves.

Without --write it only prints the count. Nothing is deleted; clearing `hidden_at` in the admin shows a badge again.
"""
from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.assessment.models import AssessmentAttempt, SkillBadge


class Command(BaseCommand):
    help = "Count (or with --write, hide) test badges that no passed attempt supports."

    def add_arguments(self, parser):
        parser.add_argument("--write", action="store_true")

    def handle(self, *args, **options):
        earned = AssessmentAttempt.objects.filter(
            user=OuterRef("user"), assessment__skills=OuterRef("skill"), status="graded", passed=True)
        unearned = SkillBadge.objects.filter(
            ~Exists(earned), verification_method="assessment", hidden_at=None)
        if options["write"]:
            self.stdout.write(f"hidden: {unearned.update(hidden_at=timezone.now())}")
        else:
            self.stdout.write(f"would hide: {unearned.count()} (add --write to do it)")
