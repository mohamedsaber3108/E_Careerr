"""JSON-LD ``JobPosting`` extraction (spec 03, req 3.3).

First extraction step for employer careers pages: structured data embedded by
the employer is cheaper and more reliable than HTML heuristics. Implemented
with beautifulsoup4 + json (see docs/decisions/0003-jsonld-without-extruct.md).

Page content is untrusted DATA: it is only parsed, never executed, and no URL
inside it is fetched here.
"""
from __future__ import annotations

import html as _html
import json
import re
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

_EMPLOYMENT = {
    "FULL_TIME": "full_time", "PART_TIME": "part_time", "CONTRACTOR": "contract",
    "TEMPORARY": "temporary", "INTERN": "internship", "VOLUNTEER": "volunteer",
    "PER_DIEM": "per_diem", "OTHER": "other",
}


def _types(node: Dict[str, Any]) -> List[str]:
    t = node.get("@type")
    return [str(x) for x in t] if isinstance(t, list) else [str(t)] if t else []


def _walk(node: Any, depth: int = 0) -> Iterator[Dict[str, Any]]:
    """Yield every JobPosting in a JSON-LD value (list, @graph, ItemList...)."""
    if depth > 8:
        return
    if isinstance(node, list):
        for item in node:
            yield from _walk(item, depth + 1)
    elif isinstance(node, dict):
        if "JobPosting" in _types(node):
            yield node
            return
        for key, val in node.items():
            if key != "@context" and isinstance(val, (dict, list)):
                yield from _walk(val, depth + 1)


def _text(v: Any) -> str:
    if isinstance(v, dict):
        v = v.get("name") or v.get("@value") or ""
    return str(v).strip() if v is not None else ""


def _unescape(v: Any) -> str:
    s = _text(v)
    return _html.unescape(s) if "&" in s else s


def _location(posting: Dict[str, Any]) -> Dict[str, str]:
    locs = posting.get("jobLocation")
    locs = locs if isinstance(locs, list) else [locs] if locs else []
    parts: Dict[str, str] = {"city": "", "region": "", "country": ""}
    for loc in locs:
        addr = loc.get("address") if isinstance(loc, dict) else None
        if isinstance(addr, str):
            parts["city"] = parts["city"] or addr.strip()
        elif isinstance(addr, dict):
            parts["city"] = parts["city"] or _unescape(addr.get("addressLocality"))
            parts["region"] = parts["region"] or _unescape(addr.get("addressRegion"))
            parts["country"] = parts["country"] or _unescape(addr.get("addressCountry"))
    return parts


def _salary(posting: Dict[str, Any]) -> Dict[str, Any]:
    """Only what the page states; absent stays absent."""
    base = posting.get("baseSalary")
    if not isinstance(base, dict):
        return {}
    value = base.get("value")
    cur = _text(base.get("currency")) or None
    lo = hi = None
    period = ""
    if isinstance(value, dict):
        lo, hi = value.get("minValue"), value.get("maxValue")
        if lo is None and hi is None:
            lo = hi = value.get("value")
        period = _text(value.get("unitText")).lower()
    elif value is not None:
        lo = hi = value

    def _num(x: Any) -> Optional[int]:
        try:
            return int(float(x))
        except (TypeError, ValueError):
            return None

    lo, hi = _num(lo), _num(hi)
    if lo is None and hi is None:
        return {}
    return {"salary_min": lo, "salary_max": hi, "salary_currency": cur,
            "salary_period": period}


def _apply_url(posting: Dict[str, Any], base_url: str) -> str:
    url = _text(posting.get("url"))
    if not url:
        contact = posting.get("applicationContact")
        if isinstance(contact, dict):
            url = _text(contact.get("url"))
    return urljoin(base_url, url) if url else base_url


def _normalize(posting: Dict[str, Any], base_url: str) -> Optional[Dict[str, Any]]:
    title = _unescape(posting.get("title") or posting.get("name"))
    if not title:
        return None
    org = posting.get("hiringOrganization")
    org = org if isinstance(org, dict) else {"name": org}
    loc = _location(posting)
    emp = posting.get("employmentType")
    emp = emp[0] if isinstance(emp, list) and emp else emp
    emp_s = _text(emp)
    apply_url = _apply_url(posting, base_url)
    out: Dict[str, Any] = {
        "title": title,
        "description": _text(posting.get("description")),  # raw, kept as-is
        "company_name": _unescape(org.get("name")),
        "company_url": _text(org.get("sameAs")),
        "location": ", ".join(p for p in (loc["city"], loc["region"], loc["country"]) if p),
        "city": loc["city"], "region": loc["region"], "country": loc["country"],
        "remote_type": "remote" if _text(posting.get("jobLocationType")).upper() == "TELECOMMUTE" else "",
        "employment_type": _EMPLOYMENT.get(emp_s.upper(), emp_s.lower() or None) if emp_s else None,
        "posted_at": _text(posting.get("datePosted")) or None,
        "expires_at": _text(posting.get("validThrough")) or None,
        "apply_url": apply_url,
        "canonical_job_url": apply_url,
        "source_url": base_url,
        "direct_apply": bool(posting.get("directApply") is True
                             or str(posting.get("directApply")).lower() == "true"),
        "extraction_method": "jsonld",
        "raw_data": posting,
    }
    out.update(_salary(posting))
    return out


def extract_job_postings(html: str, base_url: str) -> List[Dict[str, Any]]:
    """Return normalized job dicts found in JSON-LD blocks; [] if none."""
    if not html:
        return []
    try:
        soup = BeautifulSoup(html, "html.parser")
        scripts = soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)})
    except Exception:  # parser failure must never break a scrape run
        return []
    jobs: List[Dict[str, Any]] = []
    for tag in scripts:
        raw = (tag.string or tag.get_text() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw, strict=False)
        except (ValueError, RecursionError):
            continue
        for posting in _walk(data):
            job = _normalize(posting, base_url)
            if job:
                jobs.append(job)
    return jobs
