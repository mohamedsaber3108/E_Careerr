"""JOIN (join.com) ATS job-board connector.

Endpoint: https://join.com/api/public/companies/{slug}/jobs?pageSize=100
Public and unauthenticated: it is the feed the hosted company page
(https://join.com/companies/{slug}) loads itself.

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network
access from the public response shape: {"items": [{"id", "idParam", "title",
 "createdAt", "workplaceType", "city": {"cityName", "countryName"}}]}.
Only the first page (100 jobs) is read. Description is left empty.

The apply URL is the vacancy's own page on join.com
(https://join.com/companies/{slug}/{idParam}). Jobs without an idParam are
skipped; the company home page is never used as an apply URL.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,80}$", re.I)
_PARAM_RE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")


class JoinScraper(BaseATSScraper):
    API_URL = "https://join.com/api/public/companies/{slug}/jobs"
    JOB_URL = "https://join.com/companies/{slug}/{param}"
    HEADERS = {
        "Accept": "application/json",
        "User-Agent": "USAM-Career-Compass/1.0",
    }

    def get_platform_name(self) -> str:
        return "join"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            url = self.API_URL.format(slug=self.company_slug)
            response = politeness.call(
                requests.get, url, headers=self.HEADERS,
                params={"pageSize": 100}, timeout=15,
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"JOIN scrape failed for {self.company_slug}: {e}")
            return []

        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []

        jobs = []
        for j in items:
            if not isinstance(j, dict) or not j.get("id") or not j.get("title"):
                continue
            param = str(j.get("idParam") or "")
            if not _PARAM_RE.match(param):
                continue
            city = j.get("city") if isinstance(j.get("city"), dict) else {}
            location = ", ".join(
                str(city[k]) for k in ("cityName", "countryName") if city.get(k)
            )
            wt = str(j.get("workplaceType") or "").lower()
            jobs.append(self.normalize_job({
                "title": j["title"],
                "apply_url": self.JOB_URL.format(slug=self.company_slug, param=param),
                "description": "",
                "location": location,
                "id": str(j["id"]),
                "posted_at": j.get("createdAt") or "",
                "remote_type": "remote" if wt == "remote" else ("hybrid" if wt == "hybrid" else "onsite"),
            }))
        return jobs


def fetch_join_jobs(slug: str) -> List[Dict]:
    """Convenience function to fetch JOIN jobs."""
    return JoinScraper(slug).fetch_jobs()
