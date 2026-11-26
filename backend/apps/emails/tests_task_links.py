"""
F9: links in task emails are absolute, use FRONTEND_URL, and point to real
frontend routes (/jobs/:slug, /app/employer/dashboard).
"""
import inspect

from django.test import override_settings

from apps.emails import tasks


@override_settings(FRONTEND_URL="https://jobs.usamif.com/")
def test_site_is_frontend_url_without_trailing_slash():
    assert tasks._site() == "https://jobs.usamif.com"


def test_no_hardcoded_or_dead_links_left():
    src = inspect.getsource(tasks)
    assert "https://usam.com" not in src
    assert 'f"/jobs/{job.id}/"' not in src
    assert '"/employer/jobs/' not in src
    assert '{_site()}/jobs/{job.slug}' in src
    assert '{_site()}/app/employer/dashboard' in src
