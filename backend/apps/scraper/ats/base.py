"""Base class for all ATS scrapers."""
import functools
import re
from typing import List, Dict, Optional
from abc import ABC, abstractmethod

# A tenant slug goes into a URL host or path. Anything that could change the host (slash, @, #, ?, space,
# backslash) is refused, so a Source row can never point a connector at another server.
_SLUG_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,100}$")


class BaseATSScraper(ABC):
    """
    Base class for all ATS API scrapers.
    Each ATS scraper must implement fetch_jobs().
    """
    
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        inner = cls.__dict__.get("fetch_jobs")
        if inner is None or getattr(inner, "_slug_guarded", False):
            return

        @functools.wraps(inner)
        def guarded(self, *a, **kw):
            if not getattr(self, "slug_valid", True):
                return []  # a slug that could change the target host never reaches the network
            return inner(self, *a, **kw)

        guarded._slug_guarded = True
        cls.fetch_jobs = guarded

    def __init__(self, company_slug: str):
        self.company_slug = company_slug
        self.slug_valid = bool(_SLUG_OK.match(company_slug or ""))
    
    @abstractmethod
    def fetch_jobs(self) -> List[Dict]:
        """
        Fetch jobs from ATS API.
        Must return list of normalized job dicts.
        """
        pass
    
    def normalize_job(self, raw_job: Dict) -> Dict:
        """
        Normalize raw ATS data to our standard format.
        Override in subclass if needed.
        """
        return {
            'title': raw_job.get('title', ''),
            'company_slug': self.company_slug,
            'direct_apply_url': raw_job.get('apply_url', ''),
            'description': raw_job.get('description', ''),
            'location': raw_job.get('location', ''),
            'employment_type': raw_job.get('employment_type'),
            'experience_level': raw_job.get('experience_level'),
            'remote_type': raw_job.get('remote_type'),
            'salary_min': raw_job.get('salary_min'),
            'salary_max': raw_job.get('salary_max'),
            # Never invent a currency the source didn't actually supply —
            # None (unconfirmed) is correct when the connector gave nothing.
            'salary_currency': raw_job.get('salary_currency'),
            'ats_platform': self.get_platform_name(),
            'ats_job_id': str(raw_job.get('id', '')),
            'raw_data': raw_job,
            'posted_at': raw_job.get('posted_at'),
            'scraped_at': raw_job.get('posted_at'),
        }
    
    @abstractmethod
    def get_platform_name(self) -> str:
        """Return ATS platform name (e.g., 'greenhouse')"""
        pass