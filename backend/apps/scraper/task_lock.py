"""A small single-instance lock for beat tasks, built on `cache.add` (atomic in Redis and locmem).

Local stand-in for `apps.core.task_locks.single_instance` (lives on the P10 branch). At integration, replace the
import in `job_quality.py` with that helper and delete this file. The lock expires by itself after `ttl` seconds,
so a crashed worker cannot block the task forever.
"""
from __future__ import annotations

import contextlib
import uuid

from django.core.cache import cache


@contextlib.contextmanager
def single_instance(name: str, ttl: int = 3600):
    """Yield True when this caller holds the lock, False when another run holds it."""
    key = f"task-lock:v1:{name}"
    token = uuid.uuid4().hex
    got = cache.add(key, token, ttl)
    try:
        yield bool(got)
    finally:
        if got and cache.get(key) == token:
            cache.delete(key)
