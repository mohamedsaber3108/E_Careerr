"""Count the items of a batch request against the request limits, not just the request.

DRF counts one hit per request. An endpoint that takes a list (client events, ids, rows) would let a caller do
`limit x batch size` actions a minute. After the view has validated its batch, it calls `charge_extra(request, view, n)`
with the number of items beyond the first; every rate limit the view uses is charged `n` more hits under the same cache
key as the per-request hit, so per-user and per-address keys stay the same.

Returns None when the batch fits, or the seconds to wait when it does not (the caller answers 429 with Retry-After).
"""
from __future__ import annotations

from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle


def charge_extra(request, view, units: int) -> float | None:
    if units <= 0:
        return None
    wait_for = None
    for throttle in view.get_throttles():
        if not isinstance(throttle, SimpleRateThrottle):
            continue
        if isinstance(throttle, ScopedRateThrottle):
            throttle.scope = getattr(view, throttle.scope_attr, None)
            if not throttle.scope:
                continue
            throttle.rate = throttle.get_rate()
            throttle.num_requests, throttle.duration = throttle.parse_rate(throttle.rate)
        if not getattr(throttle, "rate", None):
            continue  # no limit configured for this scope
        key = throttle.get_cache_key(request, view)
        if key is None:
            continue
        now = throttle.timer()
        history = [t for t in throttle.cache.get(key, []) if t > now - throttle.duration]
        history.extend([now] * units)
        history = history[-(throttle.num_requests + units):]
        throttle.cache.set(key, history, throttle.duration)
        if len(history) > throttle.num_requests:
            over = max(history[0] + throttle.duration - now, 1.0)
            wait_for = over if wait_for is None else max(wait_for, over)
    return wait_for
