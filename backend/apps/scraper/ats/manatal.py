"""Manatal careers-page connector.

Endpoint: https://api.manatal.com/open/v3/career-page/{slug}/jobs/
Public and unauthenticated: it is the feed the hosted careers page
(https://www.careers-page.com/{slug}) loads itself.

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network
access from the public response shape: a paginated object
{"count", "next", "results": [{"id", "hash", "position_name",
 "location_display", "is_remote", "created_at"}]}.
Only the first page is read. Description is not read from the list payload.

The apply URL is the vacancy's own page on careers-page.com
(https://www.careers-page.com/{slug}/job/{hash}). Jobs without a hash are
skipped; the careers home page is never used as an apply URL.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,80}$", re.I)
_HASH_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class ManatalScraper(BaseATSScraper):
    API_URL = "https://api.manatal.com/open/v3/career-page/{slug}/jobs/"
    JOB_URL = "https://www.careers-page.com/{slug}/job/{hash}"
    HEADERS = {
        "Accept": "application/json",
        "User-Agent": "USAM-Career-Compass/1.0",
    }

    def get_platform_name(self) -> str:
        return "manatal"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            url = self.API_URL.format(slug=self.company_slug)
            response = politeness.call(requests.get, url, headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"Manatal scrape failed for {self.company_slug}: {e}")
            return []

        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list):
            return []

        jobs = []
        for j in results:
            if not isinstance(j, dict) or not j.get("id") or not j.get("position_name"):
                continue
            h = str(j.get("hash") or "")
            if not _HASH_RE.match(h):
                continue
            location = j.get("location_display") or ""
            jobs.append(self.normalize_job({
                "title": j["position_name"],
                "apply_url": self.JOB_URL.format(slug=self.company_slug, hash=h),
                "description": "",
                "location": location if isinstance(location, str) else "",
                "id": str(j["id"]),
                "posted_at": j.get("created_at") or "",
                "remote_type": "remote" if j.get("is_remote") is True else "onsite",
            }))
        return jobs


def fetch_manatal_jobs(slug: str) -> List[Dict]:
    """Convenience function to fetch Manatal careers-page jobs."""
    return ManatalScraper(slug).fetch_jobs()
