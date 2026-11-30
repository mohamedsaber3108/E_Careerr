"""
Tracked email click redirect must not be an open redirect (CAR-024, plan C-18).
"""
import uuid

import pytest
from django.test import override_settings

from apps.emails.views import TrackClickView

V = TrackClickView()


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.usamif.com/jobs/1",
        "https://www.jobs.usamif.com/",
        "https://JOBS.usamif.com/x",
    ],
)
def test_own_hosts_are_allowed(url):
    assert V._is_safe_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://localhost:@evil.example/",
        "https://127.0.0.1:@evil.example/",
        "https://jobs.usamif.com@evil.example/",
        "https://user:pw@jobs.usamif.com/",
        "https://evil.example/https://jobs.usamif.com/",
        "https://jobs.usamif.com.evil.example/",
        "http://jobs.usamif.com/",
        "javascript:alert(1)",
        "//evil.example",
        "",
    ],
)
def test_tricky_urls_are_refused(url):
    assert not V._is_safe_url(url)


@override_settings(DEBUG=False)
def test_localhost_refused_in_production():
    assert not V._is_safe_url("https://localhost:5173/x")


@override_settings(DEBUG=True)
def test_localhost_allowed_while_developing():
    assert V._is_safe_url("https://localhost:5173/x")


@pytest.mark.django_db
@override_settings(DEBUG=False)
def test_click_view_sends_unsafe_target_home(client):
    resp = client.get(f"/emails/click/{uuid.uuid4()}/", {"url": "https://localhost:@evil.example/"})
    assert resp.status_code == 302
    assert resp["Location"] == "/"
