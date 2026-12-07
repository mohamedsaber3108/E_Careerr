"""JobScore careers-feed connector.

Endpoint: https://careers.jobscore.com/jobs/{company_slug}/feed.json
Public and unauthenticated: JobScore publishes each customer's job feed for job boards and career sites.

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network access. Accepted shapes: a JSON
list of jobs, or {"jobs": [...]}. Each job: {"id", "title", "detail_url"/"url", "location", "description",
"date_published"/"updated_at", "employment_type"}. Unknown fields are read defensively and left empty.

The apply URL is the vacancy's own detail page. A job with no URL of its own is skipped: the board home page
is never used as an apply link.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$", re.I)


class JobScoreScraper(BaseATSScraper):
    API_URL = "https://careers.jobscore.com/jobs/{company_slug}/feed.json"
    HEADERS = {"Accept": "application/json", "User-Agent": "USAM-Career-Compass/1.0"}

    def get_platform_name(self) -> str:
        return "jobscore"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            response = politeness.call(requests.get, self.API_URL.format(company_slug=self.company_slug),
                                       headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"JobScore scrape failed for {self.company_slug}: {e}")
            return []
        items = data.get("jobs") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []

        jobs = []
        for p in items:
            if not isinstance(p, dict) or not p.get("title"):
                continue
            url = p.get("detail_url") or p.get("url") or ""
            job_id = p.get("id") or url
            if not url or not job_id:
                continue
            loc = p.get("location")
            jobs.append(self.normalize_job({
                "title": p["title"],
                "apply_url": url,
                "description": p.get("description", "") or "",
                "location": loc if isinstance(loc, str) else "",
                "id": job_id,
                "posted_at": p.get("date_published") or p.get("updated_at") or "",
                "employment_type": p.get("employment_type", ""),
                "remote_type": "remote" if "remote" in (loc or "").lower() else "onsite",
            }))
        return jobs


def fetch_jobscore_jobs(company_slug: str) -> List[Dict]:
    """Convenience function to fetch JobScore jobs."""
    return JobScoreScraper(company_slug).fetch_jobs()
