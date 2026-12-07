"""Discovered employers become source PROPOSALS for staff review (spec 03 discovery).

Aggregators (JobSpy on Indeed) and Common Crawl are used for discovery only. Nothing here fetches anything: a
candidate is a name plus, at best, a URL; it is turned into a `SourceProposal` row. No Source is created, nothing is
activated, and aggregator URLs are never stored: JobSpy rows contribute the company name, a posting count and a few
titles, and their job URLs are dropped. Everything is behind the switch `scraper_discovery` (default OFF).

Dedupe: by employer domain (or `platform:slug` for an ATS board, or `name:<canonical name>` when only a name is known),
against open, accepted and dismissed proposals (a dismissed employer is not queued again), and against existing Sources.
"""
from __future__ import annotations

import logging
import re
from collections import OrderedDict
from urllib.parse import urlsplit

from django.db.models import F
from django.utils.text import slugify

logger = logging.getLogger(__name__)

FLAG = "scraper_discovery"
MAX_TITLES = 5
GULF_TLDS = {"sa", "ae", "qa", "kw", "bh", "om"}
_COUNTRY_WORDS = {
    "EG": ("egypt", "cairo", "giza", "alexandria", "مصر", "القاهرة"),
    "SA": ("saudi", "riyadh", "jeddah", "dammam", "ksa", "السعودية"),
    "AE": ("uae", "emirates", "dubai", "abu dhabi", "sharjah", "الإمارات"),
    "QA": ("qatar", "doha", "قطر"),
    "KW": ("kuwait", "الكويت"),
    "BH": ("bahrain", "manama", "البحرين"),
    "OM": ("oman", "muscat", "عمان"),
}


def enabled() -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, default=False)


def _host(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower().removeprefix("www.")


def country_from_text(text: str) -> str:
    low = (text or "").lower()
    for code, words in _COUNTRY_WORDS.items():
        if any(w in low for w in words):
            return code
    return ""


def region_for(origin: str, host: str = "", location: str = "") -> tuple[str, str]:
    """(region, ISO-2 country or "") from the discovery origin, the employer host's TLD and a location text."""
    country = country_from_text(location)
    tld = host.rsplit(".", 1)[-1] if host else ""
    if not country:
        country = "EG" if tld == "eg" else tld.upper() if tld in GULF_TLDS else ""
    if origin == "jobspy_egypt":
        return "egypt", country or "EG"
    if origin == "jobspy_gulf":
        return "gulf", country if country in {c.upper() for c in GULF_TLDS} else ""
    if country == "EG":
        return "egypt", "EG"
    if country in {c.upper() for c in GULF_TLDS}:
        return "gulf", country
    return "other", country


def _source_exists(domain: str, platform: str, slug: str, board_url: str, name: str) -> bool:
    from apps.jobs.models import Source

    qs = Source.objects.all()
    if platform and slug and qs.filter(ats_platform__iexact=platform, slug__iexact=slug).exists():
        return True
    if board_url and qs.filter(url__iexact=board_url).exists():
        return True
    if domain and qs.filter(url__iregex=r"^https?://(www\.)?" + re.escape(domain) + r"(/|:|$)").exists():
        return True
    return bool(name) and (qs.filter(name__iexact=name).exists() or qs.filter(slug=slugify(name)[:100]).exists())


def queue_candidate(c: dict, origin: str) -> str:
    """Queue one candidate. Returns created | seen_again | exists_source | aggregator | invalid. No network."""
    from apps.scraper.models import SourceProposal
    from apps.scraper.pipeline.employer_resolver import is_aggregator_url
    from apps.scraper.source_proposal import SLUG_RULES, match_board
    from apps.jobs.company_resolution import normalize_name_key

    name = (c.get("name") or "").strip()[:200]
    careers = (c.get("careers_url") or "").strip()
    platform, slug = (c.get("platform") or "").strip().lower(), (c.get("slug") or "").strip()
    board_url = ""
    if careers:
        if urlsplit(careers).scheme not in ("http", "https") or is_aggregator_url(careers):
            return "aggregator" if careers else "invalid"
        hit = match_board(careers)
        if hit:
            platform, slug = hit[0], hit[1]
    if platform in SLUG_RULES and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", slug or ""):
        board_url = SLUG_RULES[platform][1].format(slug=slug)
    else:
        platform, slug = "", ""
    host = _host(board_url or careers)
    employer_host = "" if platform else host  # an ATS host is not the employer's own domain
    if platform:
        key = f"{platform}:{slug}".lower()
    elif employer_host:
        key = employer_host
    elif name:
        key = "name:" + (normalize_name_key(name) or name.lower())
    else:
        return "invalid"
    if not name:
        name = slug or employer_host
    if _source_exists(employer_host, platform, slug, board_url, name):
        return "exists_source"
    region, country = region_for(origin, host, c.get("location", ""))
    evidence = {k: c[k] for k in ("company_name", "postings", "titles", "locations") if c.get(k)}
    obj, created = SourceProposal.objects.get_or_create(dedupe_key=key[:300], defaults={
        "name": name, "domain": employer_host, "careers_url": careers if not platform else "",
        "platform": platform, "slug": slug, "board_url": board_url, "origin": origin, "region": region,
        "country": country, "evidence": evidence})
    if created:
        return "created"
    SourceProposal.objects.filter(pk=obj.pk).update(seen_count=F("seen_count") + 1)
    return "seen_again"


def _tally(outcomes: list[str]) -> dict:
    out = {"created": 0, "seen_again": 0, "exists_source": 0, "aggregator": 0, "invalid": 0}
    for o in outcomes:
        out[o] += 1
    return out


def queue_jobspy(rows: list[dict], origin: str) -> dict:
    """JobSpy rows -> one proposal per company. The aggregator job URLs and descriptions in `rows` are dropped."""
    grouped: "OrderedDict[str, dict]" = OrderedDict()
    for r in rows or []:
        name = str(r.get("company_name") or "").strip()
        if not name or name.lower() in ("nan", "none"):
            continue
        g = grouped.setdefault(name.lower(), {"name": name, "company_name": name, "postings": 0, "titles": [],
                                              "locations": [], "location": ""})
        g["postings"] += 1
        title, loc = str(r.get("title") or "").strip()[:120], str(r.get("location") or "").strip()[:120]
        if title and title not in g["titles"] and len(g["titles"]) < MAX_TITLES:
            g["titles"].append(title)
        if loc and loc not in g["locations"] and len(g["locations"]) < 3:
            g["locations"].append(loc)
        g["location"] = g["location"] or loc
    return _tally([queue_candidate(g, origin) for g in grouped.values()])


def queue_common_crawl(companies: list[dict]) -> dict:
    return _tally([queue_candidate({"name": c.get("name", ""), "platform": c.get("ats_platform", ""),
                                    "slug": c.get("slug", ""), "careers_url": ""}, "common_crawl")
                   for c in companies or []])


def run_discovery(jobspy: bool = True, common_crawl: bool = False) -> dict:
    """The scheduled run: needs the `scraper_discovery` switch. JobSpy always; Common Crawl only when asked."""
    if not enabled():
        return {"skipped": "feature_disabled"}
    out: dict = {}
    if jobspy:
        from apps.scraper.regional import scrape_region_egypt, scrape_region_gulf

        out["jobspy_egypt"] = queue_jobspy(scrape_region_egypt(), "jobspy_egypt")
        out["jobspy_gulf"] = queue_jobspy(scrape_region_gulf(), "jobspy_gulf")
    if common_crawl:
        from apps.scraper.discovery.common_crawl import common_crawl_discovery

        out["common_crawl"] = queue_common_crawl(common_crawl_discovery.discover_companies())
    return out
