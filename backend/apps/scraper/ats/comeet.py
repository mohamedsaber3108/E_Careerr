"""Comeet careers API connector.

Endpoint: https://www.comeet.co/careers-api/2.0/company/{company_uid}/positions?token={token}&details=true
Documented public API (developers.comeet.com, "Careers API"). The token is the company's PUBLIC careers
token that its own careers page embeds; it is not a login. A source's slug is therefore "{company_uid}:{token}".

FIXTURE SHAPE MUST BE CONFIRMED ON FIRST LIVE RUN. Written without network access from the documented shape:
a JSON list of {"uid", "name", "department", "employment_type", "experience_level", "location": {"name",
"city", "country", "is_remote"}, "time_updated", "url_active_page", "url_comeet_hosted_page", "details":
[{"name", "value"}]}. Unknown fields are read defensively and left empty rather than guessed.

The apply URL is the vacancy's own page (`url_active_page`, else `url_comeet_hosted_page`). A position with
neither is skipped: the board home page is never used as an apply link.
"""
import re
from typing import Dict, List

import requests

from apps.scraper import politeness
from .base import BaseATSScraper

_SLUG_RE = re.compile(r"^([A-Za-z0-9.]{3,40}):([A-Za-z0-9]{8,64})$")


class ComeetScraper(BaseATSScraper):
    API_URL = "https://www.comeet.co/careers-api/2.0/company/{uid}/positions"
    HEADERS = {"Accept": "application/json", "User-Agent": "USAM-Career-Compass/1.0"}

    def get_platform_name(self) -> str:
        return "comeet"

    def normalize_job(self, raw_job: Dict) -> Dict:
        job = super().normalize_job(raw_job)
        job["company_slug"] = self.company_slug.split(":", 1)[0]  # the token never leaves this connector
        return job

    def fetch_jobs(self) -> List[Dict]:
        m = _SLUG_RE.match(self.company_slug or "")
        if not m:
            return []
        uid, token = m.groups()
        try:
            response = politeness.call(requests.get, self.API_URL.format(uid=uid), headers=self.HEADERS,
                                       params={"token": token, "details": "true"}, timeout=15)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            print(f"Comeet scrape failed for {uid}: {type(e).__name__}")  # never print the URL: it holds the token
            return []
        if not isinstance(data, list):
            return []

        jobs = []
        for p in data:
            if not isinstance(p, dict) or not p.get("uid") or not p.get("name"):
                continue
            apply_url = p.get("url_active_page") or p.get("url_comeet_hosted_page") or ""
            if not apply_url:
                continue
            loc = p.get("location") if isinstance(p.get("location"), dict) else {}
            desc = "".join(f"<h3>{d.get('name', '')}</h3>{d.get('value', '')}"
                           for d in (p.get("details") or []) if isinstance(d, dict) and d.get("value"))
            jobs.append(self.normalize_job({
                "title": p["name"],
                "apply_url": apply_url,
                "description": desc,
                "location": loc.get("name") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x),
                "id": p["uid"],
                "posted_at": "",  # the feed has only an update time
                "employment_type": p.get("employment_type", ""),
                "experience_level": p.get("experience_level", ""),
                "remote_type": "remote" if loc.get("is_remote") is True else "onsite",
            }))
        return jobs


def fetch_comeet_jobs(company_slug: str) -> List[Dict]:
    """Convenience function to fetch Comeet jobs. `company_slug` is "{company_uid}:{token}"."""
    return ComeetScraper(company_slug).fetch_jobs()
