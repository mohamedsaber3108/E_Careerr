"""compliance.fetch_allowed: robots gate plus per-host spacing for page crawls."""
from unittest import mock

import pytest
from django.core.cache import cache

from apps.scraper import compliance

pytestmark = pytest.mark.django_db
URL = "https://acme.example.com/careers"
ORIGIN = "https://acme.example.com"
DISALLOW = ("rules", "User-agent: *\nDisallow: /careers\n")
ALLOW = ("rules", "User-agent: *\nDisallow: /private\n")


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()


def _robots(answer):
    return mock.patch.object(compliance, "_fetch_robots", return_value=answer)


def test_disallow_blocks_and_does_not_wait_on_the_host():
    with _robots(DISALLOW), mock.patch("apps.scraper.politeness.wait_for_url_host") as wait:
        assert compliance.fetch_allowed(URL) is False
    wait.assert_not_called()


def test_allow_and_missing_robots_pass_and_wait_for_the_host():
    for answer in (ALLOW, ("allow_all", "")):
        cache.clear()
        with _robots(answer), mock.patch("apps.scraper.politeness.wait_for_url_host") as wait:
            assert compliance.fetch_allowed(URL) is True
        wait.assert_called_once_with(URL)


def test_unreachable_robots_fails_closed_and_is_cached_briefly():
    with _robots(("unreachable", "")) as fetch, mock.patch("apps.scraper.politeness.wait_for_url_host") as wait:
        assert compliance.fetch_allowed(URL) is False
        assert compliance.fetch_allowed(URL) is False
    assert fetch.call_count == 1
    wait.assert_not_called()


def test_robots_is_requested_once_per_origin_not_once_per_url():
    with _robots(ALLOW) as fetch, mock.patch("apps.scraper.politeness.wait_for_url_host"):
        assert compliance.fetch_allowed(URL) is True
        assert compliance.fetch_allowed(ORIGIN + "/careers/job-2") is True
        assert compliance.fetch_allowed(ORIGIN + "/private/x") is False  # rules apply per path
    fetch.assert_called_once_with(ORIGIN)


def test_fetch_robots_maps_status_codes():
    def res(code, body=b""):
        return mock.Mock(status_code=code, content=body)

    for code, state in ((200, "rules"), (404, "allow_all"), (403, "allow_all"), (500, "unreachable"),
                        (503, "unreachable")):
        with mock.patch.object(compliance, "safe_fetch", return_value=res(code, b"User-agent: *")):
            assert compliance._fetch_robots(ORIGIN)[0] == state
    with mock.patch.object(compliance, "safe_fetch", side_effect=TimeoutError()):
        assert compliance._fetch_robots(ORIGIN)[0] == "unreachable"
    with mock.patch.object(compliance, "safe_fetch",
                           side_effect=compliance.SSRFBlockedError(ORIGIN, "private")):
        assert compliance._fetch_robots(ORIGIN)[0] == "unreachable"


def test_resolver_page_fetch_respects_robots():
    from apps.scraper.pipeline import employer_resolver as er

    with _robots(("rules", "User-agent: *\nDisallow: /\n")), \
         mock.patch("apps.core.safe_fetch.safe_fetch") as sf:
        assert er._default_fetch("https://www.example.org/jobs/1") == ""
    sf.assert_not_called()
