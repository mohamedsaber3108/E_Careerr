"""Gem job-board connector.

Endpoint: https://api.gem.com/job_board/v0/{board_slug}/job_posts/
Public and unauthenticated: it is the feed the hosted board
(https://jobs.gem.com/{board_slug}) loads itself.

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network
access from the public response shape: a JSON list of
{"id", "title", "absolute_url", "location": {"name"}, "content",
"first_published_at"/"updated_at", "employment_type", "location_type"}.
Unknown fields are read defensively and left empty rather than guessed.

The apply URL is each post's own page (`absolute_url`); if it is absent it is
built from the post id on jobs.gem.com, never the board home page.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$", re.I)


class GemScraper(BaseATSScraper):
    API_URL = "https://api.gem.com/job_board/v0/{board_slug}/job_posts/"
    POST_URL = "https://jobs.gem.com/{board_slug}/{id}"
    HEADERS = {"Accept": "application/json", "User-Agent": "USAM-Career-Compass/1.0"}

    def get_platform_name(self) -> str:
        return "gem"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            url = self.API_URL.format(board_slug=self.company_slug)
            response = politeness.call(requests.get, url, headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"Gem scrape failed for {self.company_slug}: {e}")
            return []
        if not isinstance(data, list):
            return []

        jobs = []
        for p in data:
            if not isinstance(p, dict) or not p.get("id") or not p.get("title"):
                continue
            loc = p.get("location") if isinstance(p.get("location"), dict) else {}
            kind = str(p.get("location_type") or "").lower()
            remote = "remote" if kind == "remote" else "hybrid" if kind == "hybrid" else "onsite"
            jobs.append(self.normalize_job({
                "title": p["title"],
                "apply_url": p.get("absolute_url") or self.POST_URL.format(
                    board_slug=self.company_slug, id=p["id"]),
                "description": p.get("content", "") or "",
                "location": loc.get("name", "") or "",
                "id": p["id"],
                "posted_at": p.get("first_published_at") or p.get("updated_at") or "",
                "employment_type": p.get("employment_type", ""),
                "remote_type": remote,
            }))
        return jobs


def fetch_gem_jobs(board_slug: str) -> List[Dict]:
    """Convenience function to fetch Gem jobs."""
    return GemScraper(board_slug).fetch_jobs()
