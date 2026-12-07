"""Public contact form: validation, throttle, honeypot, mail, staff notification, audit."""
import pytest
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core import contact
from apps.core.models import AdminNotification, AuditEvent

URL = "/api/v1/core/contact/"
GOOD = {"name": "Mona Said", "email": "mona@example.test", "topic": "quote",
        "message": "We would like a quote for 20 job posts.", "locale": "en"}

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh():
    cache.clear()
    mail.outbox.clear()


def post(data=None, **extra):
    return APIClient().post(URL, data if data is not None else GOOD, format="json", **extra)


def test_a_valid_message_is_mailed_to_support_with_reply_to_and_kept_for_staff():
    r = post()
    assert r.status_code == 202 and r.json()["data"]["received"] is True
    assert len(mail.outbox) == 1
    m = mail.outbox[0]
    assert m.to == [contact.support_recipient()] and m.reply_to == ["mona@example.test"]
    assert "Request a quote" in m.subject and "20 job posts" in m.body
    note = AdminNotification.objects.get(category="users")
    assert "20 job posts" in note.body and note.status != "resolved"


def test_the_audit_row_has_the_topic_and_a_hash_not_the_message():
    post()
    ev = AuditEvent.objects.get(action="contact.message")
    assert ev.after["topic"] == "quote" and ev.after["mailed"] is True
    assert "20 job posts" not in str(ev.after) and "mona@example.test" not in f"{ev.target}{ev.after}"


@pytest.mark.parametrize("field,value", [
    ("name", "A"), ("name", "x" * 101), ("name", "Line\nBreak"), ("email", "not-an-email"), ("email", ""),
    ("topic", "hacking"), ("message", "short"), ("message", "m" * 3001), ("locale", "fr"),
])
def test_invalid_fields_are_refused_and_nothing_is_sent(field, value):
    r = post({**GOOD, field: value})
    assert r.status_code == 400 and field in r.json()["errors"]
    assert not mail.outbox and not AdminNotification.objects.exists()


def test_missing_fields_are_refused():
    assert post({"name": "Mona"}).status_code == 400


def test_header_injection_in_the_name_cannot_reach_the_mail_headers():
    r = post({**GOOD, "name": "Mona\r\nBcc: attacker@example.test"})
    assert r.status_code == 400 and not mail.outbox


def test_the_honeypot_looks_successful_but_sends_nothing():
    r = post({**GOOD, "website": "http://spam.example"})
    assert r.status_code == 200 and not mail.outbox and not AdminNotification.objects.exists()


def test_it_is_throttled_per_client():
    codes = [post({**GOOD, "email": f"p{i}@example.test"}).status_code for i in range(7)]
    assert codes[:5] == [202] * 5 and codes[5:] == [429, 429]


def test_a_spoofed_forwarded_for_header_does_not_get_a_new_bucket(settings):
    # production sets NUM_PROXIES = 1: only the address the one proxy appended counts.
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    codes = [post({**GOOD, "email": f"s{i}@example.test"},
                  HTTP_X_FORWARDED_FOR=f"10.9.9.{i}, 203.0.113.7").status_code for i in range(7)]
    assert codes[:5] == [202] * 5 and codes[5:] == [429, 429]


def test_one_sender_address_is_throttled_across_many_ips():
    codes = [post(HTTP_X_FORWARDED_FOR=f"198.51.100.{i}", REMOTE_ADDR=f"198.51.100.{i}").status_code for i in range(5)]
    assert codes[:3] == [202] * 3 and codes[3:] == [429, 429]
    # the sender is matched case-insensitively
    assert post({**GOOD, "email": "MONA@example.test"}, REMOTE_ADDR="198.51.100.99").status_code == 429
    assert post({**GOOD, "email": "other@example.test"}, REMOTE_ADDR="198.51.100.99").status_code == 202


def test_a_mail_failure_still_reaches_staff(monkeypatch):
    def boom(self, fail_silently=False):
        raise OSError("smtp down")

    monkeypatch.setattr("django.core.mail.EmailMessage.send", boom)
    r = post()
    assert r.status_code == 202
    assert AdminNotification.objects.filter(category="users").exists()
    assert AuditEvent.objects.get(action="contact.message").after["mailed"] is False


def test_both_paths_failing_is_a_503(monkeypatch):
    monkeypatch.setattr("django.core.mail.EmailMessage.send", lambda self, fail_silently=False: (_ for _ in ()).throw(OSError("x")))
    monkeypatch.setattr(contact, "raise_notification", lambda **kw: None)
    r = post()
    assert r.status_code == 503 and "email us" in r.json()["message"]


def test_no_login_is_needed_and_get_is_not_allowed():
    assert APIClient().get(URL).status_code == 405
