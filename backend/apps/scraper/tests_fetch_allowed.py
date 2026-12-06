"""compliance.fetch_allowed: robots gate plus per-host spacing for page crawls."""
from unittest import mock

import pytest
from django.core.cache import cache

from apps.scraper import compliance

pytestmark = pytest.mark.django_db
URL = "https://acme.example.com/careers"


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()


def test_disallow_blocks_and_does_not_wait_on_the_host():
    with mock.patch.object(compliance, "check_robots", return_value=False), \
         mock.patch("apps.scraper.politeness.wait_for_url_host") as wait:
        assert compliance.fetch_allowed(URL) is False
    wait.assert_not_called()


def test_allow_and_unknown_pass_and_wait_for_the_host():
    for verdict in (True, None):
        cache.clear()
        with mock.patch.object(compliance, "check_robots", return_value=verdict), \
             mock.patch("apps.scraper.politeness.wait_for_url_host") as wait:
            assert compliance.fetch_allowed(URL) is True
        wait.assert_called_once_with(URL)


def test_verdict_is_cached_per_url():
    with mock.patch.object(compliance, "check_robots", return_value=False) as robots:
        assert compliance.fetch_allowed(URL) is False
        assert compliance.fetch_allowed(URL) is False
        assert compliance.fetch_allowed(URL + "?x=1") is False
    assert robots.call_count == 2


def test_resolver_page_fetch_respects_robots():
    from apps.scraper.pipeline import employer_resolver as er

    with mock.patch.object(compliance, "check_robots", return_value=False), \
         mock.patch("apps.core.safe_fetch.safe_fetch") as sf:
        assert er._default_fetch("https://www.example.org/jobs/1") == ""
    sf.assert_not_called()
