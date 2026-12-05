"""Tests for import_company_boards (spec 03 task 6)."""
import io
import os
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from apps.jobs.models import Source

FIXTURE = os.path.join(
    os.path.dirname(__file__), "..", "..", "discovery", "fixtures", "sample_boards.csv"
)
MOD = "apps.scraper.management.commands.import_company_boards"


def _blocked(host):
    return host.endswith("indeed.com")


def run(*args):
    out = io.StringIO()
    with patch(f"{MOD}.is_blocked_domain", side_effect=_blocked):
        call_command("import_company_boards", FIXTURE, *args, stdout=out)
    return out.getvalue()


class ImportCompanyBoardsTests(TestCase):
    def test_creates_paused_sources(self):
        run()
        slugs = set(Source.objects.values_list("slug", flat=True))
        self.assertEqual(
            slugs,
            {"example-alpha-test-greenhouse", "example-beta-test-lever",
             "example-gamma-test-recruitee"},
        )
        for s in Source.objects.all():
            self.assertFalse(s.is_active)
            self.assertIn("pending review", s.notes)
        self.assertEqual(
            Source.objects.get(slug="example-alpha-test-greenhouse").url,
            "https://boards.greenhouse.io/example-alpha-test",
        )

    def test_skips_unknown_platform(self):
        out = run()
        self.assertFalse(Source.objects.filter(slug__contains="delta").exists())
        self.assertIn("platform=1", out)

    def test_skips_aggregator(self):
        out = run()
        self.assertFalse(Source.objects.filter(slug__contains="aggregator").exists())
        self.assertIn("aggregator=1", out)

    def test_skips_duplicates(self):
        Source.objects.create(
            name="Existing", slug="whatever", ats_platform="lever", is_active=True,
            url="https://jobs.lever.co/example-beta-test",
        )
        out = run()
        self.assertEqual(Source.objects.filter(ats_platform="lever").count(), 1)
        self.assertIn("duplicate=1", out)

    def test_idempotent(self):
        run()
        first = Source.objects.count()
        out = run()
        self.assertEqual(Source.objects.count(), first)
        self.assertIn("duplicate=3", out)

    def test_dry_run_creates_nothing(self):
        out = run("--dry-run")
        self.assertEqual(Source.objects.count(), 0)
        self.assertIn("would create 3", out)

    def test_limit(self):
        run("--limit", "1")
        self.assertEqual(Source.objects.count(), 1)
