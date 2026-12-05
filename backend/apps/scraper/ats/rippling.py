"""Rippling ATS job-board connector.

Endpoint: https://api.rippling.com/platform/api/ats/v1/board/{board_slug}/jobs
Public and unauthenticated: it is the feed the hosted board
(https://ats.rippling.com/{board_slug}/jobs) loads itself.

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network
access from the public response shape: a JSON list of
{"uuid", "name", "url", "department": {"label"}, "workLocation": {"label"}}.
Posted date and employment type are not part of the list payload, so they are
left empty rather than guessed. Remote is inferred from the location label.

The apply URL is each job's own page on ats.rippling.com
(.../{board_slug}/jobs/{uuid}); if `url` is absent it is built from the uuid,
never the board home page.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$", re.I)


class RipplingScraper(BaseATSScraper):
    API_URL = "https://api.rippling.com/platform/api/ats/v1/board/{board_slug}/jobs"
    JOB_URL = "https://ats.rippling.com/{board_slug}/jobs/{uuid}"
    HEADERS = {
        "Accept": "application/json",
        "User-Agent": "USAM-Career-Compass/1.0",
    }

    def get_platform_name(self) -> str:
        return "rippling"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            url = self.API_URL.format(board_slug=self.company_slug)
            response = politeness.call(requests.get, url, headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"Rippling scrape failed for {self.company_slug}: {e}")
            return []

        if not isinstance(data, list):
            return []

        jobs = []
        for j in data:
            if not isinstance(j, dict) or not j.get("uuid") or not j.get("name"):
                continue
            apply_url = j.get("url") or self.JOB_URL.format(
                board_slug=self.company_slug, uuid=j["uuid"]
            )
            wl = j.get("workLocation") if isinstance(j.get("workLocation"), dict) else {}
            location = wl.get("label") or ""
            jobs.append(self.normalize_job({
                "title": j.get("name", ""),
                "apply_url": apply_url,
                "description": "",
                "location": location,
                "id": j["uuid"],
                "posted_at": "",
                "remote_type": "remote" if "remote" in location.lower() else "onsite",
            }))
        return jobs


def fetch_rippling_jobs(board_slug: str) -> List[Dict]:
    """Convenience function to fetch Rippling jobs."""
    return RipplingScraper(board_slug).fetch_jobs()
