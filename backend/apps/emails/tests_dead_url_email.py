"""
F10: the dead-URL e-mail goes to the employer users of the job's company,
only for employer-posted jobs; the URL check sends it when it expires a job.
UX b18: one bilingual mail (Arabic first, RTL), clear action, no repeat.
"""
import datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model

from apps.emails import tasks
from apps.employers.models import EmployerProfile
from apps.jobs.models import Company, Job, Source

User = get_user_model()


@pytest.fixture
def company():
    return Company.objects.create(name="Acme", slug="acme-dead-url", industry="technology", is_active=True)


def _job(company, source_type):
    source = Source.objects.create(name=f"S {source_type}", slug=f"s-{source_type}", url="https://s.example.com")
    return Job.objects.create(
        title="Python dev", slug=f"python-dev-{source_type}", company=company, source=source,
        location="Cairo", location_type="onsite", industry="technology", experience_level="mid",
        description="d", source_url="https://acme.example.com/jobs/1", posted_at=datetime.date.today(),
        status="active", source_type=source_type,
    )


def _employer(company, email, active=True, verified=True):
    user = User.objects.create_user(email=email, password=None, role="employer")
    user.is_active = active
    user.save()
    EmployerProfile.objects.create(user=user, company=company, job_title="Recruiter", is_verified=verified)
    return user


@pytest.mark.django_db
def test_sends_to_each_active_verified_employer_of_the_company(company):
    a = _employer(company, "a@acme.example.com")
    _employer(company, "off@acme.example.com", active=False)
    _employer(company, "unverified@acme.example.com", verified=False)
    other = Company.objects.create(name="Beta", slug="beta-dead-url", industry="technology", is_active=True)
    _employer(other, "b@beta.example.com")
    job = _job(company, "employer_posted")
    with patch.object(tasks.email_service, "send_email", return_value=(True, None)) as send:
        sent = tasks.send_dead_url_notification(job.id, "https://acme.example.com/apply")
    assert sent == 1
    assert [c.kwargs["user"] for c in send.call_args_list] == [a]
    assert send.call_args.kwargs["to_email"] == "a@acme.example.com"
    assert send.call_args.kwargs["template_type"] == "employer_url_dead"


@pytest.mark.django_db
def test_mail_is_bilingual_rtl_with_one_clear_action(company):
    _employer(company, "a4@acme.example.com")
    job = _job(company, "employer_posted")
    with patch.object(tasks.email_service, "send_email", return_value=(True, None)) as send:
        tasks.send_dead_url_notification(job.id, "https://acme.example.com/apply")
    kw = send.call_args.kwargs
    assert "رابط التقديم لا يعمل" in kw["subject"] and "Apply link not working" in kw["subject"]
    assert "Python dev" in kw["subject"]
    html = kw["html_content"]
    assert 'dir="rtl" lang="ar"' in html
    assert '<bdi class="url" dir="ltr">https://acme.example.com/apply</bdi>' in html
    assert "<bdi>Python dev</bdi>" in html
    assert "min-height: 44px" in html and "font-size: 16px" in html
    assert html.index("رابط التقديم لا يعمل") < html.index("Apply link not working")
    assert html.count('class="cta"') == 2  # one per language part
    assert "/app/employer/dashboard" in html
    assert "تعديل" in html and '"Edit"' in html
    text = kw["text_content"]
    assert "https://acme.example.com/apply" in text and "Apply link not working" in text


@pytest.mark.django_db
def test_scraped_job_sends_nothing(company):
    _employer(company, "a2@acme.example.com")
    job = _job(company, "scraped")
    with patch.object(tasks.email_service, "send_email") as send:
        assert tasks.send_dead_url_notification(job.id, "https://x") == 0
    send.assert_not_called()


@pytest.mark.django_db
def test_missing_job_sends_nothing():
    with patch.object(tasks.email_service, "send_email") as send:
        assert tasks.send_dead_url_notification(999999, "https://x") == 0
    send.assert_not_called()


@pytest.mark.django_db
def test_url_check_queues_the_email_only_for_employer_posted(company):
    from apps.scraper import tasks as scraper_tasks

    posted = _job(company, "employer_posted")
    scraped = _job(company, "scraped")
    dead = SimpleNamespace(status="expired", url_accessible=False)
    with patch("apps.verification.engine.VerificationEngine.verify_job", return_value=dead), \
            patch.object(tasks.send_dead_url_notification, "delay") as delay:
        scraper_tasks.verify_apply_urls()
    delay.assert_called_once_with(posted.id, posted.direct_apply_url or posted.source_url)
    posted.refresh_from_db()
    scraped.refresh_from_db()
    assert posted.is_expired and scraped.is_expired


@pytest.mark.django_db
def test_no_repeat_mail_once_the_job_is_expired(company):
    from apps.scraper import tasks as scraper_tasks

    _job(company, "employer_posted")
    dead = SimpleNamespace(status="expired", url_accessible=False)
    with patch("apps.verification.engine.VerificationEngine.verify_job", return_value=dead), \
            patch.object(tasks.send_dead_url_notification, "delay") as delay:
        scraper_tasks.verify_apply_urls()
        scraper_tasks.verify_apply_urls()
    assert delay.call_count == 1


@pytest.mark.django_db
def test_expired_for_other_reason_sends_no_dead_url_email(company):
    from apps.scraper import tasks as scraper_tasks

    posted = _job(company, "employer_posted")
    expired_alive = SimpleNamespace(status="expired", url_accessible=True)
    with patch("apps.verification.engine.VerificationEngine.verify_job", return_value=expired_alive), \
            patch.object(tasks.send_dead_url_notification, "delay") as delay:
        scraper_tasks.verify_apply_urls()
    delay.assert_not_called()
    posted.refresh_from_db()
    assert posted.is_expired


@pytest.mark.django_db
def test_queue_error_still_saves_the_expired_job(company):
    from apps.scraper import tasks as scraper_tasks

    posted = _job(company, "employer_posted")
    dead = SimpleNamespace(status="expired", url_accessible=False)
    with patch("apps.verification.engine.VerificationEngine.verify_job", return_value=dead), \
            patch.object(tasks.send_dead_url_notification, "delay", side_effect=RuntimeError("broker down")):
        scraper_tasks.verify_apply_urls()
    posted.refresh_from_db()
    assert posted.is_expired


@pytest.mark.django_db
def test_send_error_for_one_user_does_not_stop_the_others(company):
    _employer(company, "a3@acme.example.com")
    _employer(company, "b3@acme.example.com")
    job = _job(company, "employer_posted")
    with patch.object(tasks.email_service, "send_email",
                      side_effect=[RuntimeError("smtp"), (True, None)]) as send:
        assert tasks.send_dead_url_notification(job.id, "https://x") == 1
    assert send.call_count == 2
