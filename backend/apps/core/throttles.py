"""Throttle classes shared across apps."""
import logging
import uuid

from rest_framework.throttling import AnonRateThrottle

logger = logging.getLogger(__name__)

FAIL_CLOSED_WAIT_SECONDS = 30


class FailClosedAnonRateThrottle(AnonRateThrottle):
    """
    Anonymous throttle for sign-in style endpoints (login, register, password reset, MFA verify).

    CACHES uses IGNORE_EXCEPTIONS, so with Redis down the normal throttles quietly stop counting (fail open) and
    pages keep working. A brute-force target must not do that: this class probes the cache first and, when the
    probe fails, refuses the request with 429 and Retry-After 30 instead of running without a counter.
    """

    cache_down = False

    def _cache_works(self) -> bool:
        key = f"throttle-probe:{uuid.uuid4().hex[:12]}"
        try:
            self.cache.set(key, "1", 5)
            ok = self.cache.get(key) == "1"
            if ok:
                self.cache.delete(key)
            return ok
        except Exception:
            return False

    def allow_request(self, request, view):
        self.cache_down = not self._cache_works()
        if self.cache_down:
            logger.error("auth_throttle_cache_unreachable: refusing the request (fail closed)")
            return False
        return super().allow_request(request, view)

    def wait(self):
        if self.cache_down:
            return FAIL_CLOSED_WAIT_SECONDS
        return super().wait()
