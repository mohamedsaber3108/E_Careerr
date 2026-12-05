"""Pinpoint (pinpointhq.com) careers-site connector.

Endpoint: https://{company_subdomain}.pinpointhq.com/postings.json
Public and unauthenticated: it is the feed the hosted career site itself loads
(no key, login or CAPTCHA).

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. This module was written
without network access from the platform's documented/public response shape:
{"data": [{"id", "title", "url", "location": {"name", "city"},
"workplace_type": "remote|hybrid|onsite", "employment_type", "description",
"published_at"/"created_at"}]}. Field names that are uncertain are read
defensively (several fallbacks) and missing fields yield empty values.

The apply URL is each posting's own page on the Pinpoint host
(https://{sub}.pinpointhq.com/en/postings/{id}); if `url` is absent it is
built from the posting id, never the board home page.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$", re.I)


class PinpointScraper(BaseATSScraper):
    API_URL = "https://{company_subdomain}.pinpointhq.com/postings.json"
    POSTING_URL = "https://{company_subdomain}.pinpointhq.com/en/postings/{id}"
    HEADERS = {
        "Accept": "application/json",
        "User-Agent": "USAM-Career-Compass/1.0",
    }

    def get_platform_name(self) -> str:
        return "pinpoint"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            url = self.API_URL.format(company_subdomain=self.company_slug)
            response = politeness.call(requests.get, url, headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"Pinpoint scrape failed for {self.company_slug}: {e}")
            return []

        postings = data.get("data") if isinstance(data, dict) else None
        if not isinstance(postings, list):
            return []

        jobs = []
        for p in postings:
            if not isinstance(p, dict) or not p.get("id") or not p.get("title"):
                continue
            apply_url = p.get("url") or self.POSTING_URL.format(
                company_subdomain=self.company_slug, id=p["id"]
            )
            loc = p.get("location") if isinstance(p.get("location"), dict) else {}
            workplace = (p.get("workplace_type") or "").lower()
            if workplace not in ("remote", "hybrid", "onsite"):
                workplace = "onsite"
            jobs.append(self.normalize_job({
                "title": p.get("title", ""),
                "apply_url": apply_url,
                "description": p.get("description", ""),
                "location": loc.get("name") or loc.get("city") or "",
                "id": p["id"],
                "posted_at": p.get("published_at") or p.get("created_at") or "",
                "employment_type": p.get("employment_type", ""),
                "remote_type": workplace,
            }))
        return jobs


def fetch_pinpoint_jobs(company_subdomain: str) -> List[Dict]:
    """Convenience function to fetch Pinpoint jobs."""
    return PinpointScraper(company_subdomain).fetch_jobs()
