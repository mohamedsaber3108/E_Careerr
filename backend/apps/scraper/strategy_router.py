"""Scraping Strategy Router (Phase A).

A thin, testable abstraction over the existing crawler stack that makes the
tiered acquisition strategy EXPLICIT and documents where each tier lives. It
does NOT replace the working orchestrator/connectors — it routes a Source to
the correct tier and records which tier handled it, so behaviour is observable
and optional/heavy libraries stay out of the main runtime.

Tiers (cheap → expensive):
  TIER 0  STRUCTURED   official/public ATS API, JSON feed, RSS, JSON-LD, sitemap
  TIER 1  HTTP         fast deterministic HTTP + HTML parse (unknown career page)
  TIER 2  BROWSER      JS-rendered page (Playwright / Scrapling DynamicFetcher)
  TIER 3  ADAPTIVE     adaptive selectors (Scrapling) — out-of-process/optional
  TIER 4  AI           schema-guided LLM extraction (Crawl4AI/Bedrock) — optional
  TIER 5  AGENTIC      controlled agentic browser — last resort, NOT normal path

Routing rule (deterministic, cheapest capable tier first):
  if source has a known ATS platform with a real connector -> TIER 0
  elif source is a static career page                       -> TIER 1
  elif source requires JS rendering                         -> TIER 2
  else                                                       -> ADAPTIVE/AI (opt)

The router returns a decision (which tier + why); the caller executes it. TIER 0
delegates to the EXISTING connector dispatch so we never duplicate that logic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable, Optional

import structlog

from .source_secret import connector_slug, public_slug

logger = structlog.get_logger()


class Tier(IntEnum):
    STRUCTURED = 0
    HTTP = 1
    BROWSER = 2
    ADAPTIVE = 3
    AI = 4
    AGENTIC = 5


# ATS platforms that have a REAL structured connector today (Tier 0).
# Keep in sync with the connector dispatch in tasks.py / orchestrator.py.
STRUCTURED_ATS = {
    "greenhouse",
    "lever",
    "ashby",
    "bamboohr",
    "smartrecruiters",
    "workable",
    "teamtailor",
    "workday",   # Tier-2 under the hood (Playwright) but dispatched structurally
    "icims",
    "oracle",
    "sap",
    "recruitee",
    "eightfold",
    "personio",
    "jobvite",  # DISCOVERY_UNSUPPORTED stub (see ats/jobvite.py) - routes
                # structurally like oracle/sap, honestly returns [] until
                # per-tenant credentials exist.
    "breezy",   # public unauthenticated JSON feed at {slug}.breezy.hr/json,
                # verified live 2026-10-03 (see ats/breezy.py).
    "pinpoint",   # {slug}.pinpointhq.com/postings.json (shape unconfirmed live)
    "rippling",   # api.rippling.com ATS board jobs (shape unconfirmed live)
    "freshteam",  # {slug}.freshteam.com/hire/widgets/jobs.json (shape unconfirmed live)
    "manatal",    # api.manatal.com/open/v3/career-page/{slug}/jobs/ (shape unconfirmed live)
    "join",       # join.com/api/public/companies/{slug}/jobs (shape unconfirmed live)
    "gem",        # api.gem.com/job_board/v0/{slug}/job_posts/ (shape unconfirmed live)
    "comeet",     # www.comeet.co/careers-api/2.0 (slug "uid:token", shape unconfirmed live)
    "jobscore",   # careers.jobscore.com/jobs/{slug}/feed.json (shape unconfirmed live)
    "polymer",    # api.polymer.co/v1/hire/organizations/{slug}/jobs (shape unconfirmed live)
}


@dataclass
class RouteDecision:
    tier: Tier
    reason: str
    company_slug: str = field(repr=False)  # may carry a connector secret: never in a repr or a log
    platform: str


def _company_slug(source) -> str:
    return connector_slug(source)


def decide_route(source) -> RouteDecision:
    """Classify a Source into the cheapest capable acquisition tier."""
    platform = (getattr(source, "ats_platform", "") or "").lower()
    slug = _company_slug(source)

    if platform in STRUCTURED_ATS:
        return RouteDecision(
            tier=Tier.STRUCTURED,
            reason=f"known structured ATS connector: {platform}",
            company_slug=slug,
            platform=platform,
        )

    # requires_playwright is an existing Source flag for JS-heavy pages.
    if getattr(source, "requires_playwright", False):
        return RouteDecision(
            tier=Tier.BROWSER,
            reason="source flagged requires_playwright",
            company_slug=slug,
            platform=platform or "generic",
        )

    source_type = (getattr(source, "type", "") or "").lower()
    if source_type in ("careers_page", "html", "career_page"):
        return RouteDecision(
            tier=Tier.HTTP,
            reason="static career page (HTTP tier)",
            company_slug=slug,
            platform=platform or "generic",
        )

    # Unknown structure → adaptive/AI, which are OPTIONAL out-of-process tiers.
    return RouteDecision(
        tier=Tier.ADAPTIVE,
        reason="unknown layout → adaptive/AI fallback (optional service)",
        company_slug=slug,
        platform=platform or "generic",
    )


class StrategyRouter:
    """Routes a source to a tier and executes via an injected structured runner.

    The structured runner is the EXISTING connector dispatch (passed in) so this
    router adds routing/observability without duplicating connector logic. Higher
    tiers (adaptive/AI/agentic) are optional and only invoked if a runner for
    them is provided (they may live out-of-process to avoid dep conflicts).
    """

    def __init__(
        self,
        structured_runner: Callable[[str, str], list],
        http_runner: Optional[Callable[[object], list]] = None,
        browser_runner: Optional[Callable[[object], list]] = None,
        adaptive_runner: Optional[Callable[[object], list]] = None,
        ai_runner: Optional[Callable[[object], list]] = None,
        page_fetcher: Optional[Callable[[object], tuple]] = None,
    ):
        # page_fetcher(source) -> (html, page_url); enables the JSON-LD step.
        self._page_fetcher = page_fetcher
        self._structured = structured_runner
        self._http = http_runner
        self._browser = browser_runner
        self._adaptive = adaptive_runner
        self._ai = ai_runner

    def run(self, source) -> tuple[list, RouteDecision]:
        decision = decide_route(source)
        logger.info(
            "scrape_route_selected",
            source=public_slug(getattr(source, "slug", "?")),
            tier=decision.tier.name,
            reason=decision.reason,
        )
        jobs = self._execute(source, decision)
        logger.info(
            "scrape_route_result",
            source=public_slug(getattr(source, "slug", "?")),
            tier=decision.tier.name,
            jobs_found=len(jobs) if jobs else 0,
        )
        return jobs or [], decision

    def _try_jsonld(self, source) -> list:
        """Tier-0 structured data on a careers page: JSON-LD JobPosting first.

        Returns [] (fall through to HTML heuristics) when nothing is found or
        the fetch fails.
        """
        if not self._page_fetcher:
            return []
        try:
            from .pipeline.jsonld import extract_job_postings

            html, page_url = self._page_fetcher(source)
            return extract_job_postings(html, page_url)
        except Exception as exc:  # never let this step break the run
            logger.warning("jsonld_step_failed", source=public_slug(getattr(source, "slug", "?")),
                           error=type(exc).__name__)
            return []

    def _execute(self, source, decision: RouteDecision) -> list:
        # Every non-structured source is a careers page: JSON-LD runs before
        # HTTP/browser/adaptive heuristics and falls through when empty.
        if decision.tier != Tier.STRUCTURED:
            found = self._try_jsonld(source)
            if found:
                logger.info("scrape_jsonld_hit", source=public_slug(getattr(source, "slug", "?")),
                            jobs_found=len(found))
                return found
        if decision.tier == Tier.STRUCTURED:
            return self._structured(decision.platform, decision.company_slug)
        if decision.tier == Tier.HTTP and self._http:
            return self._http(source)
        if decision.tier == Tier.BROWSER and self._browser:
            return self._browser(source)
        if decision.tier == Tier.ADAPTIVE and self._adaptive:
            return self._adaptive(source)
        if decision.tier == Tier.AI and self._ai:
            return self._ai(source)
        # No runner available for the chosen optional tier → degrade gracefully.
        logger.warning(
            "scrape_route_no_runner",
            source=public_slug(getattr(source, "slug", "?")),
            tier=decision.tier.name,
        )
        return []
