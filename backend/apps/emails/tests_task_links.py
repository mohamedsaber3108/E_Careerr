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
    assert '{_site()}/app/jobs/{job.slug}' in src
    assert '{_site()}/app/employer/dashboard' in src


def test_weekly_digest_template_links_are_real_routes():
    from django.template.loader import render_to_string

    html = render_to_string("weekly_career_digest.html", {
        "user_name": "Sara",
        "matching_jobs": [{"slug": "python-dev", "id": 7, "title": "Python dev", "company": "X"}],
        "progress": {},
        "skill_tip": "tip",
        "platform_url": "https://jobs.usamif.com",
        "show_practice": True,
    })
    assert 'href="https://jobs.usamif.com/app/jobs/python-dev"' in html
    assert 'href="https://jobs.usamif.com/app/interviews"' in html
    assert 'href="https://jobs.usamif.com/app/notification-preferences"' in html
    assert "/settings/notifications/" not in html
    assert "/interviews/start/" not in html
