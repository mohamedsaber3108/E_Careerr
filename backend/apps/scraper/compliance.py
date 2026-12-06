"""Source compliance gate (03-scraping task 4).

A source may only be (re)activated when it has a compliance note and a
passing robots.txt check. Enforced only when settings.SCRAPER_REQUIRE_COMPLIANCE
is True (default False, so current behaviour is unchanged). Sources that are
already active are never deactivated by this module.
"""
import hashlib
import logging
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from django.conf import settings
from django.utils import timezone

from apps.core.safe_fetch import SSRFBlockedError, safe_fetch

logger = logging.getLogger(__name__)

ERROR_CODE = "source_not_compliant"
ROBOTS_TIMEOUT = 10


class SourceNotCompliant(Exception):
    code = ERROR_CODE

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)

    def as_dict(self) -> dict:
        return {"code": self.code, "reason": self.reason}


def compliance_required() -> bool:
    return bool(getattr(settings, "SCRAPER_REQUIRE_COMPLIANCE", False))


def _user_agent() -> str:
    from apps.scraper.politeness import _user_agent as ua
    return ua()


def check_robots(source, save: bool = True):
    """Fetch robots.txt (SSRF-safe, timeout) and record whether the source's
    crawl path is allowed for the scraper user agent. Returns True/False/None
    (None = could not determine; treated as not allowed by the guard).
    Only the robots_* fields are written."""
    parts = urlsplit(source.url or "")
    allowed = None
    if parts.scheme and parts.netloc:
        robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
        try:
            res = safe_fetch(
                robots_url, method="GET", timeout=ROBOTS_TIMEOUT,
                allow_http=True, read_body=True, max_size=512 * 1024,
            )
            if res.status_code == 200:
                rp = RobotFileParser()
                rp.parse(res.content.decode("utf-8", errors="replace").splitlines())
                path = parts.path or "/"
                if parts.query:
                    path += "?" + parts.query
                allowed = rp.can_fetch(_user_agent(), path)
            elif 400 <= res.status_code < 500:
                allowed = True  # no robots.txt published: nothing disallowed
        except SSRFBlockedError as exc:
            logger.warning("robots check blocked for %s: %s", source.url, exc.reason)
        except Exception:  # noqa: BLE001 - result stays None
            logger.exception("robots check failed for %s", source.url)
    source.robots_allowed = allowed
    source.robots_checked_at = timezone.now()
    if save and getattr(source, "pk", None):
        source.save(update_fields=["robots_allowed", "robots_checked_at"])
    return allowed


ROBOTS_CACHE_SECONDS = 3600


def fetch_allowed(url: str) -> bool:
    """Gate for crawling one page: robots.txt must not disallow it (explicit disallow is False; an unreachable
    or missing robots.txt is not a disallow), then the host is spaced by the politeness layer.
    The robots answer is cached per URL for an hour so repeat fetches do not re-request robots.txt."""
    from django.core.cache import cache

    from apps.scraper import politeness

    key = "scraper:robots:v1:" + hashlib.sha256((url or "").encode()).hexdigest()
    verdict = cache.get(key)
    if verdict is None:
        class _Probe:  # check_robots only needs .url and writable robots fields
            pass
        probe = _Probe()
        probe.url = url
        verdict = check_robots(probe, save=False) is not False
        cache.set(key, verdict, ROBOTS_CACHE_SECONDS)
    if verdict:
        politeness.wait_for_url_host(url)
    return verdict


def assert_can_activate(source) -> None:
    """The single activation guard. Raises SourceNotCompliant when the flag is
    on and the source lacks a compliance note or a passing robots check."""
    if not compliance_required():
        return
    if not (source.compliance_note or "").strip():
        raise SourceNotCompliant("compliance_note is empty")
    if source.robots_allowed is not True:
        raise SourceNotCompliant("robots.txt check has not passed (robots_allowed is not true)")
