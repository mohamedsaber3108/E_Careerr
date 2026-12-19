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


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """Mark tests that flush the database as serial_db.

    A transactional test ends with a flush, which also removes rows that data migrations seeded
    (feature flags, Rashid rules, blocked domains). A serial run puts these tests last, but
    pytest-xdist workers do not keep that order, so later tests on the same worker lost the seeds.
    CI runs `-m "not serial_db"` in parallel first, then `-m serial_db` on its own.
    """
    for item in items:
        if _is_transactional(item):
            item.add_marker(pytest.mark.serial_db)
