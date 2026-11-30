"""
Email links must use the real site address, not localhost (CAR-023).
"""
from unittest.mock import patch

from django.test import override_settings

from apps.emails.service import EmailService, site_links


@override_settings(FRONTEND_URL="https://jobs.usamif.com", EMAIL_TRACKING_DOMAIN="")
def test_links_use_frontend_url():
    links = site_links()
    assert links["site_url"] == "https://jobs.usamif.com"
    assert links["unsubscribe_url"] == "https://jobs.usamif.com/app/notification-preferences"
    assert EmailService().tracking_domain == "https://jobs.usamif.com"


@override_settings(FRONTEND_URL="https://jobs.usamif.com/", EMAIL_TRACKING_DOMAIN="https://api.example.test")
def test_tracking_domain_can_be_set_and_trailing_slash_is_handled():
    assert EmailService().tracking_domain == "https://api.example.test"
    assert site_links()["site_url"] == "https://jobs.usamif.com"


@override_settings(FRONTEND_URL="https://jobs.usamif.com")
def test_no_localhost_in_links():
    assert "localhost" not in " ".join(site_links().values())


@override_settings(DEBUG=False, FRONTEND_URL="http://localhost:5173")
def test_local_frontend_url_in_production_logs_an_error():
    with patch("apps.emails.service.logger") as log:
        site_links()
    assert log.error.called


@override_settings(DEBUG=False, FRONTEND_URL="https://jobs.usamif.com")
def test_public_frontend_url_logs_nothing():
    with patch("apps.emails.service.logger") as log:
        site_links()
    assert not log.error.called
