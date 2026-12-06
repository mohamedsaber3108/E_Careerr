"""Employer resolver: find the direct employer/ATS apply URL for a job that
was discovered on an aggregator (spec 02-direct-apply-links, req 2.1-2.3).

Strategy (no new dependency, no login or CAPTCHA bypass):
  1. The aggregator page itself exposes an outbound employer/ATS link in its
     public HTML or JSON -> take it.
  2. Otherwise, if the company has a known ATS board (CompanyResolutionIdentity),
     list that board through the existing connector and match title + location.
Every candidate gets a confidence score. At or above the threshold the URL
becomes a candidate direct_apply_url with apply_url_verified=False (the
verification engine verifies it later). Below it the job is held for review
and nothing is published. An aggregator URL is never written to direct_apply_url.

Review queue: no model exists yet, so a held result is recorded in the job's
legitimacy_flags and field_provenance. The admin approvals queue is a follow-up.
"""
from __future__ import annotations

import difflib
import html
import logging
import re
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import parse_qs, unquote, urlparse

from django.conf import settings

from apps.verification.models import is_blocked_domain

from .url_resolver import extract_domain, is_direct_company_url

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.85  # spec 02 req 2.2 default; the admin value is read by confidence_threshold()


def confidence_threshold() -> float:
    """The admin-set threshold (apps.verification.policy), 0.85 when unset or unreadable."""
    try:
        from apps.verification.policy import resolver_threshold

        return resolver_threshold()
    except Exception:
        return CONFIDENCE_THRESHOLD
HELD_FLAG = "employer_link_low_confidence"

# Defense in depth beside the BlockedDomain table (which is DB-driven).
AGGREGATOR_DOMAINS = (
    "linkedin.com", "indeed.com", "wuzzuf.net", "bayt.com", "naukri.com",
    "naukrigulf.com", "tanqeeb.com", "ziprecruiter.com", "glassdoor.com",
)

# Hosts of known ATS platforms (public apply pages).
ATS_HOSTS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "workable.com",
    "smartrecruiters.com", "bamboohr.com", "teamtailor.com", "recruitee.com",
    "breezy.hr", "jobvite.com", "icims.com", "personio.de", "personio.com",
    "eightfold.ai", "oraclecloud.com", "successfactors.com",
)

# CompanyResolutionIdentity.platform -> connector class name in apps.scraper.ats
CONNECTORS = {
    "greenhouse": "GreenhouseScraper", "lever": "LeverScraper", "ashby": "AshbyScraper",
    "workable": "WorkableScraper", "smartrecruiters": "SmartRecruitersScraper",
    "recruitee": "RecruiteeScraper", "teamtailor": "TeamtailorScraper",
    "breezy": "BreezyScraper", "bamboohr": "BambooHRScraper",
}

_URL_RE = re.compile(r"""https?://[^\s"'<>\\)]+""", re.I)
_REDIRECT_PARAMS = ("url", "u", "redirect", "redirect_url", "dest", "target", "to")


@dataclass
class ResolverQuery:
    title: str
    company_name: str
    location: str
    aggregator_url: str
    company_id: Optional[object] = None


@dataclass
class ResolverResult:
    url: str = ""
    confidence: float = 0.0
    method: str = ""
    evidence: dict = field(default_factory=dict)

    @property
    def accepted(self) -> bool:
        return bool(self.url) and self.confidence >= confidence_threshold()


def quality_sweep_enabled() -> bool:
    from apps.core.flags import is_enabled as flag_enabled

    return flag_enabled("job_quality_sweep", default=False)


def is_enabled() -> bool:
    return bool(getattr(settings, "SCRAPER_EMPLOYER_RESOLVER_ENABLED", False))


def _host_matches(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def is_aggregator_url(url: str) -> bool:
    host = extract_domain(url)
    return bool(host) and (_host_matches(host, AGGREGATOR_DOMAINS) or is_blocked_domain(host))


def is_ats_url(url: str) -> bool:
    return _host_matches(extract_domain(url), ATS_HOSTS)


def _tokens(text: str) -> list:
    return re.findall(r"[a-z0-9\u0600-\u06ff]+", (text or "").lower())


def title_similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, " ".join(_tokens(a)), " ".join(_tokens(b))).ratio()


def location_score(a: str, b: str) -> float:
    ta, tb = set(_tokens(a)), set(_tokens(b))
    if not ta or not tb:
        return 0.5  # unknown on either side: neutral
    return 1.0 if ta & tb else 0.0


def company_match(company: str, url: str) -> float:
    host_path = (extract_domain(url) + urlparse(url).path).replace("-", "").replace("_", "").lower()
    core = "".join(t for t in _tokens(company) if t not in {"inc", "ltd", "llc", "co", "company", "group", "the"})
    return 1.0 if len(core) >= 3 and core in host_path else 0.0


def _unwrap(url: str) -> str:
    """Aggregators wrap outbound links in redirects such as /redirect?url=<encoded>."""
    qs = parse_qs(urlparse(url).query)
    for key in _REDIRECT_PARAMS:
        for value in qs.get(key, []):
            inner = unquote(value)
            if inner.lower().startswith(("http://", "https://")):
                return inner
    return url


def _default_fetch(url: str) -> str:
    from apps.core.safe_fetch import safe_fetch
    from apps.scraper import politeness

    from apps.scraper.compliance import fetch_allowed

    if not fetch_allowed(url):  # robots.txt disallows this page: do not read it
        return ""
    politeness._wait_for_host(urlparse(url).hostname or "")
    res = safe_fetch(url, method="GET", allow_http=False, read_body=True)
    if not res.is_live:
        return ""
    return res.content.decode("utf-8", errors="ignore")


def _find_outbound(page: str, query: ResolverQuery) -> Optional[ResolverResult]:
    page = html.unescape(page.replace("\\u002F", "/").replace("\\/", "/"))
    best = None
    for raw in _URL_RE.findall(page):
        url = _unwrap(raw.rstrip(".,;"))
        if is_aggregator_url(url) or not is_direct_company_url(url):
            continue
        ats = is_ats_url(url)
        comp = company_match(query.company_name, url)
        if not (ats or comp):
            continue  # random outbound link (ads, social, CDN): ignore
        score = round(min(1.0, 0.55 + 0.25 * ats + 0.2 * comp), 3)
        if best is None or score > best.confidence:
            best = ResolverResult(
                url=url, confidence=score, method="outbound_link",
                evidence={"ats_host": ats, "company_match": comp, "found_on": query.aggregator_url},
            )
    return best


def _make_connector(platform: str, slug: str):
    from apps.scraper import ats

    name = CONNECTORS.get(platform)
    cls = getattr(ats, name, None) if name else None
    return cls(slug) if cls else None


def _known_boards(query: ResolverQuery):
    if not query.company_id:
        return []
    from apps.jobs.models import CompanyResolutionIdentity

    return list(
        CompanyResolutionIdentity.objects.filter(company_id=query.company_id)
        .values_list("platform", "tenant_slug")
    )


def _match_board(query: ResolverQuery, connector_factory: Callable) -> Optional[ResolverResult]:
    best = None
    for platform, slug in _known_boards(query):
        connector = connector_factory(platform, slug)
        if connector is None:
            continue
        try:
            jobs = connector.fetch_jobs()
        except Exception:  # connector failures must never break ingestion
            logger.warning("employer_resolver_board_failed platform=%s slug=%s", platform, slug)
            continue
        for job in jobs:
            url = job.get("direct_apply_url") or ""
            if not url or is_aggregator_url(url):
                continue
            sim = title_similarity(query.title, job.get("title", ""))
            loc = location_score(query.location, job.get("location", ""))
            ats = is_ats_url(url)
            score = 0.5 * sim + 0.2 + 0.15 * loc + 0.15 * ats  # 0.2: board belongs to the company
            threshold = confidence_threshold()
            if sim < threshold:
                score = min(score, threshold - 0.01)  # weak title never auto-accepts
            score = round(score, 3)
            if best is None or score > best.confidence:
                best = ResolverResult(
                    url=url, confidence=score, method="ats_board",
                    evidence={"platform": platform, "slug": slug, "title_similarity": round(sim, 3),
                              "location_score": loc, "ats_host": ats, "matched_title": job.get("title", "")},
                )
    return best


def resolve_employer_link(
    query: ResolverQuery,
    fetch: Optional[Callable[[str], str]] = None,
    connector_factory: Optional[Callable] = None,
) -> ResolverResult:
    """Return the best candidate (possibly below threshold). Empty result if none."""
    if not is_enabled():
        return ResolverResult(method="disabled")
    candidates = []
    try:
        page = (fetch or _default_fetch)(query.aggregator_url)
    except Exception:  # SSRF block, network error: fall through to the board strategy
        logger.info("employer_resolver_fetch_failed url=%s", query.aggregator_url)
        page = ""
    if page:
        found = _find_outbound(page, query)
        if found:
            candidates.append(found)
    if not candidates or not candidates[0].accepted:
        found = _match_board(query, connector_factory or _make_connector)
        if found:
            candidates.append(found)
    if not candidates:
        return ResolverResult(method="none")
    return max(candidates, key=lambda r: r.confidence)


def apply_resolution(job, result: ResolverResult) -> str:
    """Record a result on a Job. Returns 'resolved', 'held' or 'noop'."""
    if not is_enabled() or not result.url:
        return "noop"
    # Hard guard: an aggregator URL is never stored as a direct apply link.
    if is_aggregator_url(result.url) or is_blocked_domain(extract_domain(result.url)):
        return "noop"
    prov = dict(job.field_provenance or {})
    prov["employer_resolution"] = {
        "url": result.url, "confidence": result.confidence,
        "method": result.method, "evidence": result.evidence,
    }
    job.field_provenance = prov
    if result.accepted:
        job.direct_apply_url = result.url
        job.apply_url_verified = False  # verification engine decides
        fields = ["direct_apply_url", "apply_url_verified", "field_provenance"]
        outcome = "resolved"
    else:
        flags = list(job.legitimacy_flags or [])
        if HELD_FLAG not in flags:
            flags.append(HELD_FLAG)
        job.legitimacy_flags = flags
        # Switch `job_quality_sweep` on: a held job waits in the admin review list as `pending_review`
        # (non-visible). Off: unchanged, it stays needs_verification.
        job.quality_state = "pending_review" if quality_sweep_enabled() else "needs_verification"
        fields = ["legitimacy_flags", "quality_state", "field_provenance"]
        outcome = "held"
    job.save(update_fields=fields)
    return outcome
