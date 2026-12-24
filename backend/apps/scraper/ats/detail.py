"""One posting's full text, for platforms whose job list leaves it out.

Each reader gets the split apply link of a job we already hold. The caller checks the host against DETAIL first, so
only the platform's own hosts are ever asked.
"""
from __future__ import annotations

import json
import re

import requests

from apps.scraper import politeness

_SR_SECTIONS = ("jobDescription", "qualifications", "additionalInformation", "companyDescription")


class DetailError(Exception):
    """The posting could not be read this time."""


def _fetch(url: str, accept: str):
    try:
        response = politeness.call(requests.get, url, headers={"Accept": accept}, timeout=15, allow_redirects=False)
        response.raise_for_status()
        return response
    except requests.RequestException as exc:
        raise DetailError(type(exc).__name__) from exc


def _get(url: str) -> dict:
    try:
        body = _fetch(url, "application/json").json()
    except ValueError as exc:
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


_JSON_LD = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.IGNORECASE | re.DOTALL)


def _icims(parts) -> str:
    """The portal shows the job in a frame; the framed page carries the JobPosting data meant for search engines."""
    page = _fetch(f"https://{parts.netloc}{parts.path}?in_iframe=1", "text/html").text
    for block in _JSON_LD.findall(page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item.get("description") or ""
    return ""


DETAIL = {  # platform: (host the apply link must have, reader)
    "smartrecruiters": ("jobs.smartrecruiters.com", _smartrecruiters),
    "workday": (".myworkdayjobs.com", _workday),
    "icims": (".icims.com", _icims),
}
