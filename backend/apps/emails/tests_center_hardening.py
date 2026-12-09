"""Email Center review fixes (PR 157): no double sends, throttle retry, launch lock, webhook and unsubscribe safety,
invitation rules, GDPR import batches, one-query counters, Arabic labels. Reuses the fixtures of tests_center.py."""
from __future__ import annotations

import ssl
import time
from datetime import timedelta
from unittest import mock

import pytest
from botocore.exceptions import ClientError
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone, translation

from apps.core import task_locks
from apps.emails import center_service as svc
from apps.emails.models_center import (
    CenterCampaign, CenterInvitation, CenterRecipient, CenterTemplate, ContactImportBatch, EmailContact,
    EmailProviderConfig,
)
from apps.emails.tests_center import (  # noqa: F401 (fixtures are used by name)
    User, _campaign, _contact, _plain_static, _post, _sent_recipient, _sns, _staff, boss, fake_ses, legal, ops, ses,
    sns_key,
)
from apps.outreach.models import OutreachSuppression

pytestmark = pytest.mark.django_db


def _throttle():
    return ClientError({"Error": {"Code": "Throttling", "Message": "slow down"},
                        "ResponseMetadata": {"HTTPStatusCode": 400}}, "SendEmail")


def _launched(boss, n=3, **kw):
    for i in range(n):
        _contact(f"h{i}@example.test")
    c = _campaign(boss, **kw)
    svc.launch(c, boss, n)
    c.refresh_from_db()
    return c


# ── 1. no duplicate sends ──────────────────────────────────────────────────────────────────────────
def test_deliver_claims_the_recipient_so_a_second_worker_sends_nothing(legal, ses, fake_ses):
    t = CenterTemplate.objects.get(name="Welcome")
    rec = CenterRecipient.objects.create(email="one@example.test")
    other = CenterRecipient.objects.get(pk=rec.pk)  # a second worker loaded it while it was still pending
    assert svc.deliver(rec, t, language_mode="en", footer=svc.legal_footer(), marketing=False) == "sent"
    assert svc.deliver(other, t, language_mode="en", footer=svc.legal_footer(), marketing=False) == "sent"
    assert fake_ses.send_email.call_count == 1


def test_a_recipient_held_by_another_worker_is_not_touched(legal, ses, fake_ses):
    t = CenterTemplate.objects.get(name="Welcome")
    rec = CenterRecipient.objects.create(email="held@example.test", status="sending", claimed_at=timezone.now())
    assert svc.deliver(rec, t, language_mode="en", footer=svc.legal_footer(), marketing=False) == "sending"
    assert not fake_ses.send_email.called


def test_a_second_run_on_the_same_campaign_does_nothing(boss, legal, ses, fake_ses):
    c = _launched(boss)
    token = task_locks.acquire(f"emails.center_campaign:{c.pk}", 60)  # another run holds the campaign
    assert svc.send_batch(c) == 0 and not fake_ses.send_email.called
    task_locks.release(f"emails.center_campaign:{c.pk}", token)
    assert svc.send_batch(c) == 3  # the lock is released after a run too
    assert svc.send_batch(c) == 0 and fake_ses.send_email.call_count == 3


def test_batch_stops_at_its_time_budget(boss, legal, ses, fake_ses):
    c = _launched(boss)
    assert svc.send_batch(c, deadline=time.monotonic() - 1) == 0
    assert c.recipients.filter(status="pending").count() == 3 and not fake_ses.send_email.called


def test_celery_task_has_a_hard_time_limit():
    from apps.emails.tasks import dispatch_center_campaigns

    assert dispatch_center_campaigns.time_limit and dispatch_center_campaigns.time_limit <= 300


def test_throttled_send_stays_pending_and_is_retried_then_fails(boss, legal, ses, fake_ses):
    c = _launched(boss, 2)
    fake_ses.send_email.side_effect = _throttle()
    assert svc.dispatch_due()["sent"] == 0
    assert fake_ses.send_email.call_count == 1  # the batch stops at the first throttle
    assert c.recipients.filter(status="pending").count() == 2 and c.recipients.filter(status="failed").count() == 0
    fake_ses.send_email.side_effect = None
    fake_ses.send_email.return_value = {"MessageId": "ok-1"}
    assert svc.dispatch_due()["sent"] == 2  # next minute it goes through


def test_a_send_that_is_throttled_again_and_again_is_given_up(boss, legal, ses, fake_ses):
    c = _launched(boss, 1)
    CenterRecipient.objects.filter(campaign=c).update(attempts=svc.MAX_ATTEMPTS - 1)
    fake_ses.send_email.side_effect = _throttle()
    svc.send_batch(c)
    rec = c.recipients.get()
    assert rec.status == "failed" and rec.reason.startswith("send_failed")


def test_a_hard_provider_error_is_failed_not_retried(boss, legal, ses, fake_ses):
    c = _launched(boss, 1)
    fake_ses.send_email.side_effect = ClientError({"Error": {"Code": "MessageRejected", "Message": "no"},
                                                   "ResponseMetadata": {"HTTPStatusCode": 400}}, "SendEmail")
    svc.dispatch_due()
    assert c.recipients.get().status == "failed"


def test_interrupted_claim_is_failed_never_sent_again(boss, legal, ses, fake_ses):
    c = _launched(boss, 1)
    CenterRecipient.objects.filter(campaign=c).update(status="sending", claimed_at=timezone.now() - timedelta(hours=1))
    svc.send_batch(c)
    assert c.recipients.get().status == "failed" and not fake_ses.send_email.called


def test_daily_cap_counts_mail_that_is_in_flight(legal, ses, fake_ses):
    ses.daily_cap = 1
    ses.save()
    CenterRecipient.objects.create(email="fly@example.test", status="sending", provider="ses", claimed_at=timezone.now())
    t = CenterTemplate.objects.get(name="Welcome")
    rec = CenterRecipient.objects.create(email="late@example.test")
    assert svc.deliver(rec, t, language_mode="en", footer=svc.legal_footer(), marketing=False) == "wait"
    rec.refresh_from_db()
    assert rec.status == "pending" and not fake_ses.send_email.called


# ── 2. launch ──────────────────────────────────────────────────────────────────────────────────────
def test_second_launch_is_refused_and_makes_no_duplicate_rows(boss, legal, ses, fake_ses):
    c = _launched(boss, 2)
    with pytest.raises(svc.CenterError):
        svc.launch(c, boss, 2)
    assert c.recipients.count() == 2


def test_recipient_is_unique_per_campaign_and_launch_skips_existing_rows(boss, legal, ses, fake_ses):
    c = _campaign(boss)
    _contact("x1@example.test")
    _contact("x2@example.test")
    CenterRecipient.objects.create(campaign=c, email="x1@example.test")
    with pytest.raises(IntegrityError), transaction.atomic():
        CenterRecipient.objects.create(campaign=c, email="x1@example.test")
    svc.launch(c, boss, 2)
    assert sorted(c.recipients.values_list("email", flat=True)) == ["x1@example.test", "x2@example.test"]


# ── 3. template state ──────────────────────────────────────────────────────────────────────────────
def test_running_campaign_pauses_when_its_template_is_no_longer_approved(boss, legal, ses, fake_ses):
    c = _launched(boss)
    CenterTemplate.objects.filter(pk=c.template_id).update(status="draft")
    assert svc.dispatch_due()["sent"] == 0 and not fake_ses.send_email.called
    c.refresh_from_db()
    assert c.status == "paused" and c.note


def test_editing_any_approved_template_makes_it_a_draft_again(client, boss):
    t = CenterTemplate.objects.get(name="Welcome")
    assert t.status == "approved" and not t.is_ai_draft
    data = {"name": t.name, "kind": t.kind, "subject_en": "Changed subject", "body_en": t.body_en,
            "subject_ar": t.subject_ar, "body_ar": t.body_ar}
    client.post(reverse("admin:emails_centertemplate_change", args=[t.pk]), data)
    t.refresh_from_db()
    assert t.subject_en == "Changed subject" and t.status == "draft"


def test_template_may_have_one_language_only():
    t = CenterTemplate(name="only-en", kind="welcome", subject_en="Hi", body_en="Hello")
    t.full_clean()  # subject_ar and body_ar are blank=True


# ── 4. SES webhook ─────────────────────────────────────────────────────────────────────────────────
def test_webhook_is_refused_while_the_topic_setting_is_empty(client, sns_key, settings):
    settings.SES_SNS_TOPIC_ARN = ""
    rec = _sent_recipient("e@example.test")
    body = {"eventType": "Delivery", "mail": {"messageId": "mid-1"}}
    assert _post(client, _sns(sns_key, body)).status_code == 403
    rec.refresh_from_db()
    assert rec.delivered_at is None


def test_bounce_for_a_message_we_did_not_send_suppresses_nobody(client, sns_key):
    body = {"eventType": "Bounce", "mail": {"messageId": "not-ours"},
            "bounce": {"bounceType": "Permanent", "bouncedRecipients": [{"emailAddress": "victim@example.test"}]}}
    assert _post(client, _sns(sns_key, body)).status_code == 200
    assert not OutreachSuppression.objects.exists()
    body = {"eventType": "Complaint", "mail": {"messageId": "not-ours"},
            "complaint": {"complainedRecipients": [{"emailAddress": "victim@example.test"}]}}
    _post(client, _sns(sns_key, body, mid="sns-2"))
    assert not OutreachSuppression.objects.exists()


def test_bounce_only_suppresses_the_address_we_sent_to(client, sns_key):
    _sent_recipient("real@example.test")
    body = {"eventType": "Bounce", "mail": {"messageId": "mid-1"},
            "bounce": {"bounceType": "Permanent", "bouncedRecipients": [
                {"emailAddress": "real@example.test"}, {"emailAddress": "other@example.test"}]}}
    _post(client, _sns(sns_key, body))
    assert list(OutreachSuppression.objects.values_list("email", flat=True)) == ["real@example.test"]


def test_certificate_fetch_does_not_follow_redirects_and_failures_are_cached():
    from apps.emails import ses_webhook

    url = "https://sns.us-east-1.amazonaws.com/cert.pem"
    redirect = mock.Mock(status_code=302, content=b"")
    with mock.patch("requests.get", return_value=redirect) as get:
        with pytest.raises(RuntimeError):
            ses_webhook._fetch_cert(url)
        assert get.call_args.kwargs["allow_redirects"] is False
        with pytest.raises(RuntimeError):  # the failure is remembered: no second outbound call
            ses_webhook._fetch_cert(url)
        assert get.call_count == 1


# ── 5, 6. invitations ──────────────────────────────────────────────────────────────────────────────
def test_plan_grant_is_refused_when_the_inviter_lost_the_pricing_permission(boss, legal):
    from apps.payments.models import Grant, Plan

    from allauth.account.models import EmailAddress

    Plan.objects.create(slug="pro-lost", name_en="Pro", audience="individual", is_active=True)
    inv = svc.create_invitation(boss, email="lost@example.test", plan_slug="pro-lost")
    boss.is_superuser = False
    boss.save(update_fields=["is_superuser"])
    u = User.objects.create_user(email="lost@example.test", password=None)
    EmailAddress.objects.create(user=u, email=u.email, verified=True, primary=True)
    svc.accept_for_user(u, svc.invite_token(inv))
    assert not Grant.objects.filter(target_id=str(u.pk)).exists()


# ── 8. GDPR and retention ──────────────────────────────────────────────────────────────────────────
def test_erasing_an_address_blanks_it_in_import_batches():
    from apps.accounts import gdpr_data

    batch = ContactImportBatch.objects.create(
        rows=[{"email": "gone@example.test", "name": "Gone", "language": "en", "tags": []},
              {"email": "stay@example.test", "name": "Stay", "language": "en", "tags": []}],
        errors=[{"line": 3, "value": "Gone@Example.test ", "reason": "x"}, {"line": 4, "value": "other", "reason": "y"}])
    out = gdpr_data._erase_email_center("GONE@example.test")
    batch.refresh_from_db()
    assert out["email_center_import_batches_by_email"] == 1
    assert [r["email"] for r in batch.rows] == ["stay@example.test"]
    assert batch.errors[0]["value"] == "" and batch.errors[1]["value"] == "other"


def test_import_batches_are_registered_as_personal_data():
    from apps.accounts import gdpr_data

    assert "emails.ContactImportBatch" not in gdpr_data.NOT_PERSONAL
    assert any(c.model == "emails.ContactImportBatch" for c in gdpr_data.CATEGORIES)


def test_old_import_batches_are_purged_after_30_days():
    old = ContactImportBatch.objects.create(rows=[{"email": "o@example.test"}], status="committed")
    new = ContactImportBatch.objects.create(rows=[{"email": "n@example.test"}], status="previewed")
    ContactImportBatch.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=31))
    assert svc.purge_import_batches() == 1
    assert list(ContactImportBatch.objects.values_list("pk", flat=True)) == [new.pk]
    from apps.emails.tasks import purge_import_batches

    assert purge_import_batches() == 0


# ── 9. SMTP ────────────────────────────────────────────────────────────────────────────────────────
def test_smtp_starttls_verifies_the_certificate(legal):
    cfg = EmailProviderConfig.objects.create(kind="smtp", is_active=True, from_email="b@example.test", smtp_host="h",
                                             access_id_enc="u", secret_enc="p")
    prov = svc.Provider("smtp", "b@example.test", "", "", 10, cfg)
    msg = svc.build_mime(prov, "to@example.test", "s", "<p>x</p>", "x", {})
    with mock.patch("smtplib.SMTP") as smtp_cls:
        svc.transmit(prov, msg)
    ctx = smtp_cls.return_value.__enter__.return_value.starttls.call_args.kwargs["context"]
    assert isinstance(ctx, ssl.SSLContext) and ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


# ── 7. unsubscribe ─────────────────────────────────────────────────────────────────────────────────
def test_unsubscribe_token_does_not_expire(client, boss, legal):
    rec = CenterRecipient.objects.create(email="old@example.test")
    token = svc.unsubscribe_token(rec)
    with mock.patch("django.core.signing.time.time", return_value=time.time() + 10 * 365 * 86400):
        assert svc.recipient_from_unsub_token(token) == rec


# ── 10. queries ────────────────────────────────────────────────────────────────────────────────────
def test_campaign_list_counters_come_from_one_query(boss, legal, django_assert_num_queries):
    for i in range(4):
        c = CenterCampaign.objects.create(name=f"N{i}", template=CenterTemplate.objects.get(name="Welcome"),
                                          created_by=boss, audience_size=2)
        CenterRecipient.objects.create(campaign=c, email="a@example.test", status="sent", sent_at=timezone.now(),
                                       opened_at=timezone.now())
        CenterRecipient.objects.create(campaign=c, email="b@example.test", status="pending")
    qs = CenterCampaign.objects.order_by("-pk")
    with django_assert_num_queries(1):
        rows = svc.campaigns_with_stats(qs, 50)
    assert len(rows) == 4
    for c, st in rows:
        assert st == svc.stats(c) and st["sent"] == 1 and st["pending"] == 1 and st["opened_rate"] == 100.0


def test_user_audience_uses_the_same_rule_as_can_send_marketing_and_reports_a_cut(boss, monkeypatch):
    from apps.analytics.models import Segment
    from apps.legal.models import MarketingPreference
    from apps.legal.services import can_send_marketing

    users = [User.objects.create_user(email=f"seg{i}@example.test", password=None) for i in range(4)]
    MarketingPreference.objects.create(user=users[0], email_marketing_opt_in=True)
    MarketingPreference.objects.create(user=users[1], email_marketing_opt_in=True)
    MarketingPreference.objects.create(user=users[2], email_marketing_opt_in=True, unsubscribed_at=timezone.now())
    MarketingPreference.objects.create(user=users[3], email_marketing_opt_in=False)
    seg = Segment.objects.create(name="s", definition={"rules": [{"field": "never_signed_in", "op": "is", "value": True}]},
                                 created_by=boss)
    c = _campaign(boss, tags="", segment=seg.pk)
    rows, cut = svc.audience(c)
    got = {r["email"] for r in rows if r["email"].startswith("seg")}
    assert got == {u.email for u in users if can_send_marketing(u, "email")} and not cut
    monkeypatch.setattr(svc, "MAX_AUDIENCE", 1)
    rows, cut = svc.audience(c)
    assert cut and len(rows) == 1


# ── 12. Arabic ─────────────────────────────────────────────────────────────────────────────────────
def _has_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in str(text))


def test_choice_labels_are_translated():
    from apps.emails import models_center as mc

    groups = [mc.LANGUAGES, mc.EmailContact.STATUSES, mc.ContactImportBatch.STATUSES, mc.CenterTemplate.KINDS,
              mc.CenterTemplate.STATUSES, mc.CenterCampaign.STATUSES, mc.CenterCampaign.LANG_CHOICES,
              mc.CenterRecipient.STATUSES, mc.CenterInvitation.STATUSES, mc.CenterInvitation.ROLES]
    with translation.override("ar"):
        untranslated = [str(label) for g in groups for _k, label in g if not _has_arabic(label)]
    assert not untranslated, untranslated


def test_arabic_pages_have_no_english_option_labels(client, boss, legal):
    for name in ("email_center_ai", "email_center_contacts", "email_center_invitations"):
        body = client.get(reverse(f"admin:{name}"), HTTP_ACCEPT_LANGUAGE="ar").content.decode()
        assert ">English</option>" not in body and ">Candidate</option>" not in body, name


def test_health_status_words_are_translated():
    from apps.core import admin_pages_ops as ops_pages

    with translation.override("ar"):
        words = [str(ops_pages._status_word(s)) for s in ("healthy", "warning", "error", "not_configured")]
    assert all(_has_arabic(w) for w in words)
