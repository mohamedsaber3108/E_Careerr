"""One posting's full text, for platforms whose job list leaves it out.

Each reader gets the split apply link of a job we already hold. The caller checks the host against DETAIL first, so
only the platform's own hosts are ever asked.
"""
from __future__ import annotations

import requests

from apps.scraper import politeness

_SR_SECTIONS = ("jobDescription", "qualifications", "additionalInformation", "companyDescription")


class DetailError(Exception):
    """The posting could not be read this time."""


def _get(url: str) -> dict:
    try:
        response = politeness.call(requests.get, url, headers={"Accept": "application/json"}, timeout=15, allow_redirects=False)
        response.raise_for_status()
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise DetailError(type(exc).__name__) from exc
    return body if isinstance(body, dict) else {}


def _smartrecruiters(parts) -> str:
    company, _, posting = parts.path.strip("/").partition("/")
    data = _get(f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{posting.split('-')[0]}")
    sections = (data.get("jobAd") or {}).get("sections") or {}
    return "".join(f"<h3>{s.get('title', '')}</h3>{s['text']}" for key in _SR_SECTIONS
                   if (s := sections.get(key) or {}).get("text"))


def _workday(parts) -> str:
    site, _, path = parts.path.strip("/").partition("/")
    tenant = parts.netloc.split(".")[0]
    data = _get(f"https://{parts.netloc}/wday/cxs/{tenant}/{site}/{path}")
    return (data.get("jobPostingInfo") or {}).get("jobDescription") or ""


DETAIL = {  # platform: (host the apply link must have, reader)
    "smartrecruiters": ("jobs.smartrecruiters.com", _smartrecruiters),
    "workday": (".myworkdayjobs.com", _workday),
}
