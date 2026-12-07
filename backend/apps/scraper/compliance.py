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


ROBOTS_RULES, ROBOTS_ALLOW_ALL, ROBOTS_UNREACHABLE = "rules", "allow_all", "unreachable"


def _fetch_robots(origin: str) -> tuple:
    """(state, text) for one origin. 2xx: the rules. 4xx: no robots.txt, nothing disallowed. Anything else
    (5xx, timeout, blocked address, error): unreachable, which RFC 9309 says to treat as a full disallow."""
    try:
        res = safe_fetch(origin + "/robots.txt", method="GET", timeout=ROBOTS_TIMEOUT,
                         allow_http=True, read_body=True, max_size=512 * 1024)
    except SSRFBlockedError as exc:
        logger.warning("robots check blocked for %s: %s", origin, exc.reason)
        return ROBOTS_UNREACHABLE, ""
    except Exception:  # noqa: BLE001
        logger.exception("robots check failed for %s", origin)
        return ROBOTS_UNREACHABLE, ""
    if res.status_code == 200:
        return ROBOTS_RULES, res.content.decode("utf-8", errors="replace")
    if 400 <= res.status_code < 500:
        return ROBOTS_ALLOW_ALL, ""
    return ROBOTS_UNREACHABLE, ""


def _rules_allow(text: str, parts) -> bool:
    rp = RobotFileParser()
    rp.parse(text.splitlines())
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return rp.can_fetch(_user_agent(), path)


def check_robots(source, save: bool = True):
    """Fetch robots.txt (SSRF-safe, timeout) and record whether the source's
    crawl path is allowed for the scraper user agent. Returns True/False/None
    (None = could not determine; treated as not allowed by the guard).
    Only the robots_* fields are written."""
    parts = urlsplit(source.url or "")
    allowed = None
    if parts.scheme and parts.netloc:
        state, text = _fetch_robots(f"{parts.scheme}://{parts.netloc}")
        if state == ROBOTS_ALLOW_ALL:
            allowed = True
        elif state == ROBOTS_RULES:
            allowed = _rules_allow(text, parts)
    source.robots_allowed = allowed
    source.robots_checked_at = timezone.now()
    if save and getattr(source, "pk", None):
        source.save(update_fields=["robots_allowed", "robots_checked_at"])
    return allowed


ROBOTS_CACHE_SECONDS = 3600
UNREACHABLE_CACHE_SECONDS = 300


def fetch_allowed(url: str) -> bool:
    """Gate for crawling one page: the host's robots.txt must allow the path, then the host is spaced by the
    politeness layer. A missing robots.txt (4xx) allows; an unreachable one (5xx, timeout) disallows, as RFC 9309
    says. robots.txt is cached per origin (an hour for an answer, five minutes for an unreachable result), so
    crawling many pages of one host requests it once."""
    from django.core.cache import cache

    from apps.scraper import politeness

    parts = urlsplit(url or "")
    if not (parts.scheme and parts.netloc):
        return False
    origin = f"{parts.scheme}://{parts.netloc}"
    key = "scraper:robots:v2:" + hashlib.sha256(origin.encode()).hexdigest()
    cached = cache.get(key)
    if cached is None:
        cached = _fetch_robots(origin)
        cache.set(key, cached, UNREACHABLE_CACHE_SECONDS if cached[0] == ROBOTS_UNREACHABLE else ROBOTS_CACHE_SECONDS)
    state, text = cached
    verdict = state == ROBOTS_ALLOW_ALL or (state == ROBOTS_RULES and _rules_allow(text, parts))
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
