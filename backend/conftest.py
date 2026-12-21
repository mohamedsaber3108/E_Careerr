"""
Root-level conftest.py — makes fixtures from tests/conftest.py available
to all test paths (both apps/ and tests/).
Also disables DRF throttling during tests.
"""
import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
django.setup()

import pytest  # noqa: E402
from tests.conftest import *  # noqa: F401,F403,E402


@pytest.fixture(autouse=True)
def _clear_feature_flag_cache():
    """The DB rolls back after each test but the cache does not: a flag switched off in one test
    must not stay off in the next (apps/core/flags.py caches reads for 30 s)."""
    from django.core.cache import cache

    cache.clear()
    yield


def _is_transactional(item) -> bool:
    """True when the test empties the database afterwards (Django flushes after transactional tests)."""
    from django.test import TestCase, TransactionTestCase

    marker = item.get_closest_marker("django_db")
    if marker is not None and marker.kwargs.get("transaction"):
        return True
    if {"transactional_db", "live_server", "django_db_serialized_rollback"} & set(getattr(item, "fixturenames", ())):
        return True
    cls = getattr(item, "cls", None)
    return bool(cls and issubclass(cls, TransactionTestCase) and not issubclass(cls, TestCase))


def pytest_addoption(parser):
    group = parser.getgroup("shards")
    group.addoption("--num-shards", type=int, default=1, help="split the suite into N shards (CI matrix)")
    group.addoption("--shard-id", type=int, default=0, help="which shard to run, 0 to N-1")


# A flushing test is slow (it rebuilds tables); weigh it heavier when balancing shards.
_SERIAL_WEIGHT = 150  # migration_safety: ~35 s per test in CI
# One file runs on one xdist worker, so a huge parametrized file (route permissions, ~4,700 fast
# cases) counts as at most this much; its shard still gets other files for its other workers.
_FILE_WEIGHT_CAP = 600


def _keep_only_this_shard(config, items):
    """Deterministic split by file: every shard computes the same plan and keeps its own files.

    Files are placed largest first onto the lightest shard, so shards finish at about the same time.
    Whole files stay together, so --dist loadfile and module fixtures behave as before.
    """
    num = config.getoption("--num-shards")
    if num <= 1:
        return
    shard = config.getoption("--shard-id")
    weights = {}
    for item in items:
        path = item.nodeid.split("::", 1)[0]
        weights[path] = weights.get(path, 0) + (_SERIAL_WEIGHT if _is_transactional(item) else 1)
    weights = {p: min(w, _FILE_WEIGHT_CAP) for p, w in weights.items()}
    load = [0] * num
    owner = {}
    for path in sorted(weights, key=lambda p: (-weights[p], p)):
        target = min(range(num), key=lambda i: (load[i], i))
        owner[path] = target
        load[target] += weights[path]
    keep, drop = [], []
    for item in items:
        (keep if owner[item.nodeid.split("::", 1)[0]] == shard else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """Mark tests that flush the database as serial_db.

    A transactional test ends with a flush, which also removes rows that data migrations seeded
    (feature flags, Rashid rules, blocked domains). A serial run puts these tests last, but
    pytest-xdist workers do not keep that order, so later tests on the same worker lost the seeds.
    CI runs `-m "not serial_db"` in parallel first, then `-m serial_db` on its own.
    """
    _keep_only_this_shard(config, items)
    for item in items:
        if _is_transactional(item):
            item.add_marker(pytest.mark.serial_db)
