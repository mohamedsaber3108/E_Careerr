"""Polymer (polymer.co) job-board connector.

Endpoint: https://api.polymer.co/v1/hire/organizations/{org_slug}/jobs
Public and unauthenticated: it is the feed the hosted board
(https://jobs.polymer.co/{org_slug}) loads itself.

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network
access from the public response shape: {"items": [{"id", "title",
"job_location", "kind", "remote" (bool), "created_at"/"published_at",
"description", "job_url"}]}. Unknown fields are read defensively and left
empty rather than guessed.

The apply URL is each job's own page (`job_url`); if it is absent it is built
from the id on jobs.polymer.co, never the board home page.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$", re.I)


class PolymerScraper(BaseATSScraper):
    API_URL = "https://api.polymer.co/v1/hire/organizations/{org_slug}/jobs"
    JOB_URL = "https://jobs.polymer.co/{org_slug}/{id}"
    HEADERS = {"Accept": "application/json", "User-Agent": "USAM-Career-Compass/1.0"}

    def get_platform_name(self) -> str:
        return "polymer"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            url = self.API_URL.format(org_slug=self.company_slug)
            response = politeness.call(requests.get, url, headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"Polymer scrape failed for {self.company_slug}: {e}")
            return []
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []

        jobs = []
        for p in items:
            if not isinstance(p, dict) or not p.get("id") or not p.get("title"):
                continue
            loc = p.get("job_location")
            jobs.append(self.normalize_job({
                "title": p["title"],
                "apply_url": p.get("job_url") or self.JOB_URL.format(
                    org_slug=self.company_slug, id=p["id"]),
                "description": p.get("description", "") or "",
                "location": loc if isinstance(loc, str) else "",
                "id": p["id"],
                "posted_at": p.get("published_at") or p.get("created_at") or "",
                "employment_type": p.get("kind", ""),
                "remote_type": "remote" if p.get("remote") is True else "onsite",
            }))
        return jobs


def fetch_polymer_jobs(org_slug: str) -> List[Dict]:
    """Convenience function to fetch Polymer jobs."""
    return PolymerScraper(org_slug).fetch_jobs()
