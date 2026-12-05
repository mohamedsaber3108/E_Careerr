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
