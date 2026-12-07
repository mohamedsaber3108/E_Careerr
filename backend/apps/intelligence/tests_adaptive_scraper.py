"""The adaptive scraper downloads only through safe_fetch (every redirect hop validated, honest UA)."""
from unittest import mock

from apps.core.safe_fetch import SafeFetchResult, SSRFBlockedError
from apps.intelligence import adaptive_scraper as mod

PAGE = "https://acme.example.com/careers"
HTML = '<a href="/jobs/1">Senior Data Engineer</a><a href="/about">About us</a>'


def _res(status=200, final=PAGE):
    return SafeFetchResult(url=PAGE, final_url=final, status_code=status, headers={}, content=HTML.encode())


def _scraper(scrapling=False):
    s = mod.AdaptiveScraperService()
    s._scrapling_available = scrapling
    return s


def test_download_goes_through_safe_fetch_after_robots_and_politeness():
    with mock.patch("apps.scraper.compliance.fetch_allowed", return_value=True), \
         mock.patch("apps.scraper.politeness.wait_for_url_host") as wait, \
         mock.patch("apps.core.safe_fetch.safe_fetch", return_value=_res()) as fetch:
        jobs = _scraper().scrape_career_page(PAGE, "Acme")
    wait.assert_called_once_with(PAGE)
    assert fetch.call_args.args[0] == PAGE and fetch.call_args.kwargs["method"] == "GET"
    assert [j.title for j in jobs] == ["Senior Data Engineer"]
    assert jobs[0].apply_url == "https://acme.example.com/jobs/1"


def test_blocked_redirect_target_gives_no_jobs():
    with mock.patch("apps.scraper.compliance.fetch_allowed", return_value=True), \
         mock.patch("apps.scraper.politeness.wait_for_url_host"), \
         mock.patch("apps.core.safe_fetch.safe_fetch", side_effect=SSRFBlockedError(PAGE, "private address")):
        assert _scraper().scrape_career_page(PAGE) == []


def test_robots_disallow_stops_before_any_request():
    with mock.patch("apps.scraper.compliance.fetch_allowed", return_value=False), \
         mock.patch("apps.core.safe_fetch.safe_fetch") as fetch:
        assert _scraper().scrape_career_page(PAGE) == []
    fetch.assert_not_called()


def test_no_stealth_or_browser_fetcher_in_the_module():
    import inspect

    src = inspect.getsource(mod)
    code = "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("#"))
    assert "StealthyFetcher(" not in code and "Fetcher(" not in code and "use_browser" not in code
