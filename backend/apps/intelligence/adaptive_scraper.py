"""
Adaptive Scraping Service using Scrapling.

Enhances the existing ATS scraper infrastructure with adaptive selectors (they survive page redesigns).
Scrapling is used only to PARSE a page. Every network request goes through `apps.core.safe_fetch`:
the connection is pinned to a validated address, every redirect hop is re-validated, and the request carries
the honest E-CareerBot User-Agent. robots.txt is checked and the host is spaced by the politeness layer first.
There is no browser mode and no bot-detection bypass here; JS-heavy pages are the job of the isolated runners.

Does NOT replace existing ATS scrapers: supplements them for unknown/custom career pages.
"""
from __future__ import annotations

import structlog
from dataclasses import dataclass
from urllib.parse import urljoin

logger = structlog.get_logger()


@dataclass
class ScrapedJob:
    """A job extracted from a career page."""
    title: str
    company: str
    location: str = ""
    description: str = ""
    apply_url: str = ""
    employment_type: str = ""
    experience_level: str = ""
    posted_date: str = ""
    department: str = ""
    salary: str = ""
    source_url: str = ""
    extraction_method: str = ""

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "description": self.description,
            "apply_url": self.apply_url,
            "employment_type": self.employment_type,
            "experience_level": self.experience_level,
            "posted_date": self.posted_date,
            "department": self.department,
            "salary": self.salary,
            "source_url": self.source_url,
            "extraction_method": self.extraction_method,
        }


class AdaptiveScraperService:
    """Adaptive scraping for career pages: safe_fetch to download, Scrapling (when installed) to parse."""

    def __init__(self):
        self._scrapling_available = None

    @property
    def is_available(self) -> bool:
        if self._scrapling_available is None:
            try:
                import scrapling  # noqa: F401
                self._scrapling_available = True
            except ImportError:
                self._scrapling_available = False
                logger.warning("scrapling_not_installed")
        return self._scrapling_available

    def scrape_career_page(self, url: str, company_name: str = "") -> list[ScrapedJob]:
        """Scrape a career page for job listings."""
        try:
            html, page_url = self._download(url)
        except Exception as e:
            logger.error("adaptive_scrape_failed", url=url, error=str(e))
            return []
        if not html:
            return []
        if self.is_available:
            try:
                return self._extract_jobs(self._parse(html, page_url), page_url, company_name, "scrapling_http")
            except Exception as e:
                logger.error("adaptive_parse_failed", url=url, error=str(e))
        return self._fallback_parse(html, page_url, company_name)

    @staticmethod
    def _download(url: str) -> tuple[str, str]:
        """The only network call in this module. robots.txt and per-host spacing first, then safe_fetch
        (validated pinned address, every redirect hop re-validated, honest User-Agent)."""
        from apps.core.safe_fetch import safe_fetch
        from apps.scraper import politeness
        from apps.scraper.compliance import fetch_allowed

        if not fetch_allowed(url):
            raise ValueError("robots.txt does not allow this url")
        politeness.wait_for_url_host(url)
        result = safe_fetch(url, method="GET", timeout=30, allow_http=True, read_body=True)
        if result.status_code != 200:
            logger.warning("scrape_non_200", url=url, status=result.status_code)
            return "", url
        return result.content.decode("utf-8", errors="replace"), result.final_url or url

    @staticmethod
    def _parse(html: str, url: str):
        """A Scrapling document built from HTML we already hold. Makes no request."""
        try:
            from scrapling import Selector
        except ImportError:  # Scrapling before 0.3 called it Adaptor
            from scrapling import Adaptor as Selector
        return Selector(html, url=url)

    def _extract_jobs(self, response, url: str, company_name: str, method: str) -> list[ScrapedJob]:
        """Extract job listings from a parsed page."""
        jobs = []

        job_elements = (
            response.css('[data-testid*="job"]') or
            response.css('.job-listing, .job-card, .position-card') or
            response.css('article[class*="job"], div[class*="opening"]') or
            response.css('a[href*="/jobs/"], a[href*="/careers/"], a[href*="/positions/"]')
        )

        if not job_elements:
            job_elements = response.css('li[class*="job"], tr[class*="job"]')

        for elem in job_elements:
            try:
                title = (
                    elem.css_first('h2, h3, h4, [class*="title"]') or
                    elem.css_first('a')
                )
                title_text = title.text.strip() if title else ""

                if not title_text or len(title_text) < 3:
                    continue

                location_elem = elem.css_first('[class*="location"], [class*="place"]')
                location = location_elem.text.strip() if location_elem else ""

                link_elem = elem.css_first('a[href]')
                apply_url = ""
                if link_elem:
                    href = link_elem.attrib.get("href", "")
                    if href.startswith("/"):
                        apply_url = urljoin(url, href)
                    elif href.startswith("http"):
                        apply_url = href

                dept_elem = elem.css_first('[class*="department"], [class*="team"]')
                department = dept_elem.text.strip() if dept_elem else ""

                jobs.append(ScrapedJob(
                    title=title_text,
                    company=company_name,
                    location=location,
                    apply_url=apply_url,
                    department=department,
                    source_url=url,
                    extraction_method=method,
                ))

            except Exception as e:
                logger.debug("job_extraction_error", error=str(e))
                continue

        logger.info("jobs_extracted", url=url, count=len(jobs), method=method)
        return jobs

    @staticmethod
    def _fallback_parse(html: str, url: str, company_name: str) -> list[ScrapedJob]:
        """BeautifulSoup parse of already-downloaded HTML, used when Scrapling is not installed."""
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "html.parser")
            jobs = []

            for link in soup.find_all("a", href=True):
                href = link.get("href", "")
                text = link.get_text(strip=True)
                if any(kw in href.lower() for kw in ["/jobs/", "/careers/", "/positions/", "/openings/"]):
                    if text and len(text) > 5 and len(text) < 200:
                        jobs.append(ScrapedJob(
                            title=text,
                            company=company_name,
                            apply_url=urljoin(url, href),
                            source_url=url,
                            extraction_method="beautifulsoup_fallback",
                        ))

            return jobs[:50]

        except Exception as e:
            logger.error("fallback_scrape_failed", url=url, error=str(e))
            return []


_service: AdaptiveScraperService | None = None


def get_adaptive_scraper() -> AdaptiveScraperService:
    global _service
    if _service is None:
        _service = AdaptiveScraperService()
    return _service
