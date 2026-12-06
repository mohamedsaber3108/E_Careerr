"""Propose a Source from an employer careers URL (sources console wizard).

One GET of the page (SSRF-safe `safe_fetch`), after the existing robots check. The ATS is detected from the
URL, the final URL after redirects, and any ATS link in the page (`ATSFingerprintStage` patterns); the page's
JSON-LD is read with the existing extractor. A preview of the first jobs comes from the connector's
`fetch_jobs` or from JSON-LD. Nothing is written to the database here.

Aggregator hosts are refused before any request. A robots.txt that disallows the path stops the proposal.
"""
from __future__ import annotations

import re
from typing import Callable, Optional
from urllib.parse import urlsplit

from apps.core.safe_fetch import SSRFBlockedError, safe_fetch
from apps.scraper import compliance
from apps.scraper.pipeline.jsonld import extract_job_postings
from apps.verification.models import is_blocked_domain
from apps.verification.stages.ats_fingerprint import ATS_PATTERNS, ATSFingerprintStage

PREVIEW_JOBS = 5
MAX_PAGE_BYTES = 1024 * 1024

# platform -> (regex that captures the tenant slug from a URL, board URL template). Only platforms that have
# a connector in apps/scraper/ats and a public unauthenticated feed.
SLUG_RULES: dict[str, tuple[str, str]] = {
    "greenhouse": (r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([a-z0-9_-]+)",
                   "https://boards.greenhouse.io/{slug}"),
    "lever": (r"jobs\.lever\.co/([a-z0-9_-]+)", "https://jobs.lever.co/{slug}"),
    "ashby": (r"jobs\.ashbyhq\.com/([a-z0-9_.-]+)", "https://jobs.ashbyhq.com/{slug}"),
    "smartrecruiters": (r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)",
                        "https://jobs.smartrecruiters.com/{slug}"),
    "workable": (r"apply\.workable\.com/([a-z0-9_-]+)", "https://apply.workable.com/{slug}"),
    "recruitee": (r"([a-z0-9-]+)\.recruitee\.com", "https://{slug}.recruitee.com"),
    "breezy": (r"([a-z0-9-]+)\.breezy\.hr", "https://{slug}.breezy.hr"),
    "bamboohr": (r"([a-z0-9-]+)\.bamboohr\.com", "https://{slug}.bamboohr.com/careers"),
    "teamtailor": (r"([a-z0-9-]+)\.teamtailor\.com", "https://{slug}.teamtailor.com"),
    "personio": (r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)", "https://{slug}.jobs.personio.de"),
    "pinpoint": (r"([a-z0-9-]+)\.pinpointhq\.com", "https://{slug}.pinpointhq.com"),
    "freshteam": (r"([a-z0-9-]+)\.freshteam\.com", "https://{slug}.freshteam.com/jobs"),
    "jobscore": (r"careers\.jobscore\.com/(?:careers|jobs)/([a-z0-9._-]+)", "https://careers.jobscore.com/careers/{slug}"),
    "gem": (r"jobs\.gem\.com/([a-z0-9._-]+)", "https://jobs.gem.com/{slug}"),
    "polymer": (r"jobs\.polymer\.co/([a-z0-9._-]+)", "https://jobs.polymer.co/{slug}"),
    "join": (r"join\.com/companies/([a-z0-9._-]+)", "https://join.com/companies/{slug}"),
    "rippling": (r"ats\.rippling\.com/([a-z0-9._-]+)", "https://ats.rippling.com/{slug}/jobs"),
}
_RESERVED = {"embed", "api", "www", "jobs", "careers", "static", "assets", "cdn"}
_URL_RE = re.compile(r"""https?://[^\s"'<>\\)]+""", re.I)


class ProposalError(Exception):
    def __init__(self, code: str, message: str):
        self.code, self.message = code, message
        super().__init__(message)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def match_board(url: str) -> Optional[tuple[str, str, float]]:
    """(platform, slug, confidence) when `url` is a board URL of a supported ATS, else None."""
    conf = {}
    for pattern, platform, c in ATS_PATTERNS:
        if re.search(pattern, url, re.I):
            conf[platform] = max(conf.get(platform, 0), c)
    for platform, (rx, _tpl) in SLUG_RULES.items():
        m = re.search(rx, url, re.I)
        if m and m.group(1).lower() not in _RESERVED:
            return platform, m.group(1), conf.get(platform, 0.9)
    return None


def detect(url: str, final_url: str, html: str) -> Optional[tuple[str, str, float, str]]:
    """Best (platform, slug, confidence, found_in) from the URL, the final URL, then links in the page."""
    for where, candidate in (("url", url), ("final_url", final_url)):
        hit = match_board(candidate)
        if hit:
            return (*hit, where)
    best = None
    for link in _URL_RE.findall(html or ""):
        link = link.rstrip(".,;")
        if is_blocked_domain(_host(link)):
            continue
        hit = match_board(link)
        if hit and (best is None or hit[2] > best[2]):
            best = (*hit, "page_link")
    return best


def _preview_rows(jobs: list) -> list[dict]:
    return [{"title": j.get("title", ""), "location": j.get("location", "") or "",
             "apply_url": j.get("direct_apply_url") or j.get("apply_url") or ""} for j in jobs[:PREVIEW_JOBS]]


def propose(url: str, fetch: Optional[Callable] = None, robots: Optional[Callable] = None,
            connector: Optional[Callable] = None) -> dict:
    fetch = fetch or safe_fetch
    robots = robots or compliance.check_robots
    parts = urlsplit((url or "").strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ProposalError("bad_url", "Enter a full http or https address.")
    from apps.scraper.pipeline.employer_resolver import is_aggregator_url

    if is_blocked_domain(_host(url)) or is_aggregator_url(url):
        raise ProposalError("aggregator_host", "Job aggregators are not accepted as sources.")

    from apps.jobs.models import Source

    probe = Source(url=url)
    allowed = robots(probe, save=False)
    if allowed is False:
        raise ProposalError("robots_disallowed", "robots.txt does not allow this address.")

    try:
        res = fetch(url, method="GET", allow_http=False, read_body=True, max_size=MAX_PAGE_BYTES)
    except SSRFBlockedError as exc:
        raise ProposalError("blocked_target", f"This address cannot be fetched: {exc.reason}") from exc
    if not res.is_live:
        raise ProposalError("unreachable", f"The page answered with status {res.status_code}.")
    final_url = res.final_url or url
    if is_blocked_domain(_host(final_url)):
        raise ProposalError("aggregator_host", "The page redirects to a job aggregator.")
    html = res.content.decode("utf-8", errors="ignore")

    fp = ATSFingerprintStage().run(final_url)
    hit = detect(url, final_url, html)
    postings = extract_job_postings(html, final_url)
    out = {"url": url, "final_url": final_url, "robots_allowed": allowed, "fingerprint": fp.platform,
           "platform": "", "slug": "", "board_url": "", "confidence": 0.0, "found_in": "",
           "source_kind": "careers_page", "preview": [], "preview_total": 0, "jsonld_postings": len(postings),
           "suggested_name": _host(final_url)}
    if hit:
        platform, slug, conf, where = hit
        out.update(platform=platform, slug=slug, confidence=conf, found_in=where, source_kind="ats_board",
                   board_url=SLUG_RULES[platform][1].format(slug=slug))
        if connector is None:
            from apps.scraper.tasks import _dispatch_structured_ats as connector  # noqa: N813
        try:
            jobs = connector(platform, slug) or []
        except Exception:  # a failing connector is shown as an empty preview, never a crash
            jobs = []
        out["preview"], out["preview_total"] = _preview_rows(jobs), len(jobs)
    elif postings:
        out["preview"], out["preview_total"] = _preview_rows(postings), len(postings)
    return out
