"""The weekly career digest can send (template row), reads in Arabic and English, and has a one-message test send."""
from io import StringIO
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.template import Context, Template

from apps.career.models import CareerProfile
from apps.emails.models import EmailTemplate
from apps.legal.models import MarketingPreference
from apps.outreach.models import OutreachSuppression

User = get_user_model()
pytestmark = pytest.mark.django_db
TYPE = "weekly_career_digest"


def _staff(email="owner-digest@example.test", opted_in=True):
    u = User.objects.create_user(email=email, password="pw-12345-Ok", role="admin", is_staff=True)
    CareerProfile.objects.create(user=u)
    if opted_in:
        MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    return u


def _run(email):
    out = StringIO()
    call_command("send_test_career_digest", "--to", email, stdout=out)
    return out.getvalue()


def test_the_migration_seeds_one_active_template_of_the_right_type():
    rows = EmailTemplate.objects.filter(template_type=TYPE)
    assert rows.count() == 1 and rows.get().is_active is True
    assert TYPE in dict(EmailTemplate.TEMPLATE_TYPES)


def test_the_seeded_template_renders_arabic_and_english_with_the_persons_data():
    row = EmailTemplate.objects.get(template_type=TYPE)
    ctx = {
        "user_name": "Sara", "platform_url": "https://jobs.usamif.com", "skill_tip": "Practise.",
        "progress": {"applications_this_week": 2, "interviews_completed": 1, "profile_completeness": 80},
        "matching_jobs": [{"slug": "python-dev", "id": 7, "title": "Python dev", "company": "Acme",
                           "location": "Cairo", "match_score": 91}],
    }
    html = Template(row.html_body).render(Context(ctx))
    assert 'dir="rtl"' in html and "ملخصك المهني الأسبوعي" in html and "Your Weekly Career Digest" in html
    assert html.count("Python dev") == 2 and html.count("Acme") == 2  # once in each language
    assert html.count('href="https://jobs.usamif.com/app/jobs/python-dev"') == 2
    assert "عرض الوظيفة" in html and "View Job" in html
    assert Template(row.subject).render(Context(ctx)).startswith("ملخصك")


def test_a_staff_account_gets_exactly_one_test_message_and_the_ai_model_is_not_called():
    staff = _staff()
    with mock.patch("apps.emails.service.email_service.send_email", return_value=(True, "trk-1")) as send, \
            mock.patch("apps.intelligence.career_ai.career_ai_service.invoke_model") as ai:
        out = _run(staff.email)
    assert "Sent one test digest" in out and "trk-1" in out
    assert send.call_count == 1
    kw = send.call_args.kwargs
    assert kw["to_email"] == staff.email and kw["template_type"] == TYPE and kw["user"] == staff
    assert "ملخصك المهني" in kw["html_content"] and "Your Weekly Career Digest" in kw["html_content"]
    ai.assert_not_called()


def test_a_job_seeker_or_an_unknown_address_is_refused_and_nothing_is_sent():
    seeker = User.objects.create_user(email="seeker-digest@example.test", password="pw-12345-Ok", role="jobseeker")
    MarketingPreference.objects.create(user=seeker, email_marketing_opt_in=True)
    with mock.patch("apps.emails.service.EmailService.send_email") as send:
        with pytest.raises(CommandError, match="staff or admin"):
            _run(seeker.email)
        with pytest.raises(CommandError, match="No account"):
            _run("nobody@example.test")
    send.assert_not_called()


def test_the_normal_sending_rules_still_block_the_test_and_consent_is_never_changed():
    staff = _staff(opted_in=False)
    with mock.patch("apps.emails.service.EmailService.send_email") as send:
        with pytest.raises(CommandError, match="no_marketing_consent"):
            _run(staff.email)
    send.assert_not_called()
    assert not MarketingPreference.objects.filter(user=staff).exists()  # nothing was opted in for the person

    OutreachSuppression.objects.create(email=staff.email, reason="unsubscribed")
    MarketingPreference.objects.create(user=staff, email_marketing_opt_in=True)
    with mock.patch("apps.emails.service.EmailService.send_email") as send:
        with pytest.raises(CommandError, match="suppressed"):
            _run(staff.email)
    send.assert_not_called()


def test_the_command_refuses_when_there_is_no_active_template():
    staff = _staff()
    EmailTemplate.objects.filter(template_type=TYPE).update(is_active=False)
    with mock.patch("apps.emails.service.EmailService.send_email") as send:
        with pytest.raises(CommandError, match="no active email template"):
            _run(staff.email)
    send.assert_not_called()


def test_the_weekly_task_still_sends_nothing_while_the_switch_is_off():
    from apps.emails.tasks import send_weekly_career_digest

    _staff()
    with mock.patch("apps.emails.service.EmailService.send_email") as send:
        assert send_weekly_career_digest() == 0
    send.assert_not_called()
