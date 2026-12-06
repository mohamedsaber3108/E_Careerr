"""Freshteam (Freshworks) ATS job-board connector.

Endpoint: https://{slug}.freshteam.com/hire/widgets/jobs.json
Public and unauthenticated: it is the feed the careers-page jobs widget loads.

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network
access from the public widget response: a JSON list of
{"id", "title", "remote", "type", "created_at", "applicant_apply_link",
 "branch": {"city", "state", "country_name"}}.
Description is not in the list payload and is left empty.

The apply URL is the vacancy's own `applicant_apply_link`, accepted only when
it is https on a *.freshteam.com host. Jobs without one are skipped; the
careers home page is never used as an apply URL.
"""
import re
from typing import Dict, List
from urllib.parse import urlparse

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$", re.I)


def _on_freshteam(url: str) -> bool:
    try:
        p = urlparse(url)
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    return p.scheme == "https" and (host == "freshteam.com" or host.endswith(".freshteam.com"))


class FreshteamScraper(BaseATSScraper):
    API_URL = "https://{slug}.freshteam.com/hire/widgets/jobs.json"
    HEADERS = {
        "Accept": "application/json",
        "User-Agent": "USAM-Career-Compass/1.0",
    }

    def get_platform_name(self) -> str:
        return "freshteam"

    def fetch_jobs(self) -> List[Dict]:
        if not _SLUG_RE.match(self.company_slug or ""):
            return []
        try:
            url = self.API_URL.format(slug=self.company_slug)
            response = politeness.call(requests.get, url, headers=self.HEADERS, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"Freshteam scrape failed for {self.company_slug}: {e}")
            return []

        if not isinstance(data, list):
            return []

        jobs = []
        for j in data:
            if not isinstance(j, dict) or not j.get("id") or not j.get("title"):
                continue
            apply_url = j.get("applicant_apply_link") or ""
            if not isinstance(apply_url, str) or not _on_freshteam(apply_url):
                continue
            branch = j.get("branch") if isinstance(j.get("branch"), dict) else {}
            location = ", ".join(
                str(branch[k]) for k in ("city", "state", "country_name") if branch.get(k)
            )
            jobs.append(self.normalize_job({
                "title": j["title"],
                "apply_url": apply_url,
                "description": "",
                "location": location,
                "id": str(j["id"]),
                "posted_at": j.get("created_at") or "",
                "remote_type": "remote" if j.get("remote") is True else "onsite",
            }))
        return jobs


def fetch_freshteam_jobs(slug: str) -> List[Dict]:
    """Convenience function to fetch Freshteam jobs."""
    return FreshteamScraper(slug).fetch_jobs()
