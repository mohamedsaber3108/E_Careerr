"""Import candidate company job boards as PAUSED sources awaiting admin review.

Input is a local CSV/JSON file (columns: company, platform, slug or board_url,
country optional) and/or, behind the explicit --from-common-crawl flag, the
existing Common Crawl discovery. Every created Source has is_active=False and
a 'imported, pending review' note; nothing is scraped until an admin activates
it. Idempotent: an existing source with the same platform+slug or URL is skipped.
"""
import csv
import json
import re
from urllib.parse import urlparse

from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from apps.jobs.models import Source
from apps.scraper.pipeline.source_discovery import ATS_ENDPOINTS
from apps.verification.models import is_blocked_domain

# Public board URL per connector platform (keys mirror ATS_ENDPOINTS).
BOARD_URLS = {
    "greenhouse": "https://boards.greenhouse.io/{slug}",
    "lever": "https://jobs.lever.co/{slug}",
    "ashby": "https://jobs.ashbyhq.com/{slug}",
    "smartrecruiters": "https://careers.smartrecruiters.com/{slug}",
    "workable": "https://apply.workable.com/{slug}",
    "recruitee": "https://{slug}.recruitee.com/",
    "personio": "https://{slug}.jobs.personio.de/",
    "breezy": "https://{slug}.breezy.hr/",
    "bamboohr": "https://{slug}.bamboohr.com/careers",
}
SUBDOMAIN_PLATFORMS = {"recruitee", "personio", "breezy", "bamboohr"}
SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
NOTE = "imported, pending review"


def slug_from_board_url(platform, board_url):
    parsed = urlparse(board_url)
    if platform in SUBDOMAIN_PLATFORMS:
        return (parsed.hostname or "").split(".")[0]
    parts = [p for p in parsed.path.split("/") if p]
    return parts[0] if parts else ""


def load_rows(path):
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            if path.lower().endswith(".json"):
                data = json.load(fh)
                return data if isinstance(data, list) else []
            return list(csv.DictReader(fh))
    except (OSError, ValueError) as exc:
        raise CommandError(f"Cannot read {path}: {exc}")


class Command(BaseCommand):
    help = "Import candidate company ATS boards as paused sources for admin review."

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", help="CSV or JSON file of candidate boards")
        parser.add_argument("--from-common-crawl", action="store_true",
                            help="Also use Common Crawl discovery (network)")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--limit", type=int, default=0, help="Max sources to create")

    def handle(self, *args, **opts):
        rows = []
        if opts["path"]:
            rows.extend(load_rows(opts["path"]))
        if opts["from_common_crawl"]:
            from apps.scraper.discovery.common_crawl import common_crawl_discovery
            for c in common_crawl_discovery.discover_companies():
                rows.append({"company": c.get("name", ""), "platform": c.get("ats_platform", ""),
                             "slug": c.get("slug", "")})
        if not rows:
            raise CommandError("Provide a file path and/or --from-common-crawl")

        dry, limit = opts["dry_run"], opts["limit"]
        stats = {"created": 0, "skipped_platform": 0, "skipped_invalid": 0,
                 "skipped_aggregator": 0, "skipped_duplicate": 0}
        for row in rows:
            if limit and stats["created"] >= limit:
                break
            outcome = self._import_row(row, dry)
            stats[outcome] += 1
        verb = "would create" if dry else "created"
        self.stdout.write(
            f"{verb} {stats['created']}; skipped: platform={stats['skipped_platform']} "
            f"invalid={stats['skipped_invalid']} aggregator={stats['skipped_aggregator']} "
            f"duplicate={stats['skipped_duplicate']}"
        )

    def _import_row(self, row, dry):
        platform = (row.get("platform") or "").strip().lower()
        if platform not in ATS_ENDPOINTS or platform not in BOARD_URLS:
            return "skipped_platform"
        slug = (row.get("slug") or "").strip()
        board_url = (row.get("board_url") or "").strip()
        if board_url:
            host = urlparse(board_url).hostname or ""
            if is_blocked_domain(host):
                return "skipped_aggregator"
            if not slug:
                slug = slug_from_board_url(platform, board_url)
        if not SLUG_RE.match(slug):
            return "skipped_invalid"
        url = BOARD_URLS[platform].format(slug=slug)
        if is_blocked_domain(urlparse(url).hostname or ""):
            return "skipped_aggregator"
        source_slug = slugify(f"{slug}-{platform}")[:120]
        if Source.objects.filter(slug=source_slug).exists() or \
                Source.objects.filter(url__iexact=url).exists() or \
                Source.objects.filter(ats_platform=platform, slug__istartswith=slug.lower() + "-").exists():
            return "skipped_duplicate"
        name = ((row.get("company") or "").strip() or slug)[:100]
        self.stdout.write(f"  {'[dry-run] ' if dry else ''}{platform} {slug} -> {url}")
        if not dry:
            Source.objects.create(
                name=name, slug=source_slug, url=url, type="scraper",
                ats_platform=platform, is_active=False, notes=NOTE,
                country=(row.get("country") or "").strip()[:80],
                terms_review_status="pending",
            )
        return "created"
