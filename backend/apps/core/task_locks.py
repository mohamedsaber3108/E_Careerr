"""One run at a time for scheduled tasks (AUDIT 12.7 "scheduled-task overlap (two instances)").

    @shared_task
    @single_instance("verification.weekly", ttl=6 * 3600)
    def weekly_reverification(): ...

The lock is a cache key set with `cache.add` (atomic in Redis and in the test cache). A second run that
starts while the first still holds it returns `skip_value` at once and does nothing. The lock is dropped
when the run ends, even on an error, and it expires after `ttl` seconds, so a crashed worker cannot hold
it for ever. `key` (optional) builds a per-argument lock, for example one per source id.
"""
from __future__ import annotations

import functools
import logging
import uuid

from django.core.cache import cache

logger = logging.getLogger(__name__)
PREFIX = "tasklock:v1:"


def acquire(name: str, ttl: int) -> str | None:
    token = uuid.uuid4().hex
    return token if cache.add(PREFIX + name, token, ttl) else None


# Compare and delete in one step on the Redis server, so a lock that expired and was taken by another run
# between our read and our delete is never removed by us.
_RELEASE_LUA = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


def release(name: str, token: str) -> None:
    key = PREFIX + name
    client = getattr(cache, "client", None)  # django-redis
    if client is not None and hasattr(client, "get_client"):
        try:
            client.get_client(write=True).eval(_RELEASE_LUA, 1, cache.make_key(key), client.encode(token))
            return
        except Exception:
            logger.exception("task lock %s: atomic release failed, using get and delete", name)
    # shortcut: other cache backends (the test cache) have no compare-and-delete; the get/delete gap is
    # acceptable there because they are single-process. Production runs on Redis and takes the branch above.
    if cache.get(key) == token:
        cache.delete(key)


def single_instance(name: str, ttl: int = 3600, key=None, skip_value=None, retry_in: int | None = None):
    """Wrap a task so one run (per `key`) goes at a time.

    A scheduled task that finds the lock held is simply skipped: the next beat tries again. A one-off task
    (started by a person or by an event, with no next beat) must not be lost, so pass `retry_in` seconds: the
    task must then be `@shared_task(bind=True, max_retries=...)`, its first argument is the task, and a skipped
    run is queued again after `retry_in` seconds until the retries are used up (then it is logged and dropped).
    """
    def decorate(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            lock_name = name if key is None else f"{name}:{key(*args, **kwargs)}"
            token = acquire(lock_name, ttl)
            if token is None:
                logger.info("task %s skipped: another run holds the lock", lock_name)
                if retry_in is not None:
                    from celery.exceptions import MaxRetriesExceededError

                    try:
                        args[0].retry(countdown=retry_in)  # raises Retry to requeue
                    except MaxRetriesExceededError:
                        logger.warning("task %s dropped: lock still held after the last retry", lock_name)
                return skip_value
            try:
                return fn(*args, **kwargs)
            finally:
                release(lock_name, token)

        return wrapper

    return decorate


def claim_once(name: str, ttl: int) -> bool:
    """True for the first caller of `name` within `ttl` seconds. For work that must not repeat on a retry."""
    return bool(cache.add(PREFIX + "once:" + name, "1", ttl))


def unclaim(name: str) -> None:
    cache.delete(PREFIX + "once:" + name)


def extend_claim(name: str, ttl: int) -> None:
    """Keep a claim for `ttl` seconds more. Claim short before a send, extend once the send is confirmed."""
    cache.set(PREFIX + "once:" + name, "1", ttl)
