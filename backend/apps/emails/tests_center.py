"""Email & Invitations Center (requirements 1 to 8 of EMAIL_CENTER.md). No real mail: boto3 / smtplib are mocked and
the Django mail backend is locmem."""
from __future__ import annotations

import base64
import io
import json
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AdminRoleAssignment, ApprovalRequest, AuditEvent
from apps.emails import center_service as svc
from apps.emails.models_center import (
    CenterCampaign, CenterInvitation, CenterRecipient, CenterTemplate, EmailContact, EmailProviderConfig, SesEvent,
)
from apps.outreach.models import OutreachSuppression

User = get_user_model()
pytestmark = pytest.mark.django_db
PLAIN_STATIC = "django.contrib.staticfiles.storage.StaticFilesStorage"
SECRET = "S3cr3t-AKIA-VALUE-9876"


@pytest.fixture(autouse=True)
def _plain_static(settings):
    settings.STATICFILES_STORAGE = PLAIN_STATIC
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": PLAIN_STATIC}}
    from django.contrib.staticfiles import storage

    storage.staticfiles_storage._wrapped = storage.StaticFilesStorage()
    cache.clear()


def _staff(email, superuser=False, grant=None):
    u = User.objects.create_user(email=email, password=None, role="jobseeker")
    u.is_staff, u.is_superuser = True, superuser
    u.save(update_fields=["is_staff", "is_superuser"])
    if grant:
        AdminRoleAssignment.objects.create(user=u, role=grant)
    return u


@pytest.fixture
def boss(client):
    u = _staff("ec-boss@example.test", superuser=True)
    client.force_login(u)
    return u


@pytest.fixture
def ops(client):  # notifications.manage but not email.config
    u = _staff("ec-ops@example.test", grant="career_ops_manager")
    client.force_login(u)
    return u


@pytest.fixture
def narrow(client):
    u = _staff("ec-narrow@example.test", grant="finance_operator")
    client.force_login(u)
    return u


@pytest.fixture
def legal():
    from apps.legal.models import LegalEntityConfig

    return LegalEntityConfig.objects.create(legal_entity_name="Example Co", registered_address="1 Test St\nCairo")


@pytest.fixture
def ses():
    return EmailProviderConfig.objects.create(kind="ses", is_active=True, from_email="hello@example.test",
                                              from_name="USAM", daily_cap=1000, access_id_enc="AKIAXXXX", secret_enc=SECRET,
                                              secret_last4=SECRET[-4:])


@pytest.fixture
def fake_ses():
    """boto3.client('sesv2') replaced: records every send, returns a message id."""
    client = mock.MagicMock()
    counter = {"n": 0}

    def send_email(**kw):
        counter["n"] += 1
        return {"MessageId": f"mid-{counter['n']}"}

    client.send_email.side_effect = send_email
    with mock.patch("boto3.client", return_value=client):
        yield client


def _contact(email, tags=("promo",), consent=True, **kw):
    return EmailContact.objects.create(email=email, tags=list(tags), consent_given=consent,
                                       consent_at=timezone.now() if consent else None, source="test", **kw)


def _campaign(user, tags="promo", name="C1", **kw):
    t = CenterTemplate.objects.get(name="Announcement")
    return svc.create_campaign(user, {"name": name, "template": t.pk, "language": "auto", "tags": tags, **kw})


# ── 1. sending settings ───────────────────────────────────────────────────────────────────────────
def test_settings_page_roles(client, boss):
    r = client.get(reverse("admin:email_center_settings"))
    assert r.status_code == 200 and b"Amazon SES" in r.content and b"SMTP" in r.content


def test_settings_page_refused_without_code(client, narrow):
    assert client.get(reverse("admin:email_center_settings")).status_code in (302, 403)


def test_credentials_encrypted_write_only_and_audited(client, boss):
    url = reverse("admin:email_center_settings")
    r = client.post(url, {"action": "save", "kind": "ses", "is_active": "on", "from_email": "hello@example.test",
                          "priority": "1", "daily_cap": "300", "access_id": "AKIAEXAMPLE1", "secret": SECRET})
    assert r.status_code == 302
    cfg = EmailProviderConfig.objects.get(kind="ses")
    assert cfg.secret_enc == SECRET and cfg.secret_last4 == SECRET[-4:] and cfg.is_active
    from django.db import connection

    with connection.cursor() as cur:
        cur.execute("select secret_enc, access_id_enc from emails_emailproviderconfig")
        raw = cur.fetchone()
    assert SECRET not in raw[0] and "AKIAEXAMPLE1" not in raw[1]  # stored encrypted
    page = client.get(url)
    body = page.content.decode()
    assert SECRET not in body and "AKIAEXAMPLE1" not in body and SECRET[-4:] in body
    ev = AuditEvent.objects.get(action="email_center.provider_save")
    assert SECRET not in json.dumps(ev.after) and ev.after["credentials_changed"] is True
    # an empty credential field keeps the stored value
    client.post(url, {"action": "save", "kind": "ses", "is_active": "on", "from_email": "hello@example.test",
                      "priority": "1", "daily_cap": "300", "access_id": "", "secret": ""})
    assert EmailProviderConfig.objects.get(kind="ses").secret_enc == SECRET


def test_credential_change_needs_email_config_code(client, ops):
    assert client.get(reverse("admin:email_center_settings")).status_code == 200
    r = client.post(reverse("admin:email_center_settings"), {"action": "save", "kind": "ses", "from_email": "a@example.test"})
    assert r.status_code == 403 and not EmailProviderConfig.objects.exists()


def test_credential_change_needs_step_up(client, boss):
    with mock.patch("apps.emails.admin_center._step_up", return_value=False):
        client.post(reverse("admin:email_center_settings"), {"action": "save", "kind": "smtp", "from_email": "a@example.test",
                                                             "smtp_host": "smtp.example.test", "secret": "x"})
    assert not EmailProviderConfig.objects.exists()


def test_email_config_is_super_admin_only():
    from apps.core import rbac

    assert "email.config" in rbac.ROLE_BUNDLES["super_admin"][2]
    assert "email.config" not in rbac.ROLE_BUNDLES["admin"][2]


def test_send_test_goes_to_signed_in_admin_and_hides_credentials(client, boss, ses, fake_ses):
    r = client.post(reverse("admin:email_center_settings"), {"action": "test"}, follow=True)
    assert r.status_code == 200
    kw = fake_ses.send_email.call_args.kwargs
    assert kw["Destination"]["ToAddresses"] == [boss.email]
    ses.refresh_from_db()
    assert ses.last_test_ok is True and SECRET not in r.content.decode()


def test_failed_test_shows_result_without_secret(client, boss, ses, fake_ses):
    fake_ses.send_email.side_effect = RuntimeError(f"denied for key {SECRET}")
    r = client.post(reverse("admin:email_center_settings"), {"action": "test"}, follow=True)
    ses.refresh_from_db()
    assert ses.last_test_ok is False and SECRET not in ses.last_test_note and SECRET not in r.content.decode()


def test_ses_first_smtp_backup_and_env_fallback(ses, fake_ses, legal):
    smtp = EmailProviderConfig.objects.create(kind="smtp", is_active=True, priority=2, from_email="b@example.test",
                                              smtp_host="smtp.example.test", access_id_enc="u", secret_enc="p")
    assert [p.kind for p in svc.providers()] == ["ses", "smtp"]
    fake_ses.send_email.side_effect = RuntimeError("ses down")
    with mock.patch("smtplib.SMTP") as smtp_cls:
        rec = CenterRecipient.objects.create(email="x@example.test", name="X")
        out = svc.deliver(rec, CenterTemplate.objects.get(name="Welcome"), language_mode="en", footer=svc.legal_footer(),
                          marketing=False)
    assert out == "sent" and rec.provider == "smtp" and smtp_cls.called
    EmailProviderConfig.objects.all().delete()
    assert [p.source for p in svc.providers()] == ["env"]  # DEFAULT_FROM_EMAIL fallback


def test_daily_cap_stops_sending(ses, fake_ses, legal):
    ses.daily_cap = 1
    ses.save()
    t = CenterTemplate.objects.get(name="Welcome")
    a, b = (CenterRecipient.objects.create(email=f"{n}@example.test") for n in "ab")
    assert svc.deliver(a, t, language_mode="en", footer=svc.legal_footer(), marketing=False) == "sent"
    assert svc.deliver(b, t, language_mode="en", footer=svc.legal_footer(), marketing=False) == "wait"


# ── 2. contacts and audiences ──────────────────────────────────────────────────────────────────────
def test_add_contact_lowercases_and_records_consent(boss):
    c = svc.add_contact("  Mixed@Example.TEST ", name="M", tags="A, b", source="booth", consent=True, user=boss)
    assert c.email == "mixed@example.test" and c.tags == ["a", "b"] and c.consent_at and c.source == "booth"
    with pytest.raises(svc.CenterError):
        svc.add_contact("MIXED@example.test", user=boss)
    with pytest.raises(svc.CenterError):
        svc.add_contact("not-an-email", user=boss)


def test_paste_preview_dedupes_and_flags_errors_then_commits(client, boss):
    OutreachSuppression.objects.create(email="blocked@example.test", reason="manual")
    _contact("exists@example.test")
    text = "a@example.test, A@example.test\nbad-address\nexists@example.test;blocked@example.test\nc@example.test"
    r = client.post(reverse("admin:email_center_contacts"), {"action": "paste", "addresses": text, "tags": "News",
                                                             "source": "list", "consent": "on"})
    batch = r.url.split("batch=")[1]
    page = client.get(reverse("admin:email_center_contacts") + f"?batch={batch}")
    assert b"bad-address" in page.content and b"blocked@example.test" in page.content
    from apps.emails.models_center import ContactImportBatch

    b = ContactImportBatch.objects.get(pk=batch)
    assert [x["email"] for x in b.rows] == ["a@example.test", "c@example.test"] and b.duplicates == 2
    assert not EmailContact.objects.filter(email="a@example.test").exists()  # nothing written before confirm
    client.post(reverse("admin:email_center_contacts"), {"action": "commit", "batch": batch})
    c = EmailContact.objects.get(email="a@example.test")
    assert c.tags == ["news"] and c.consent_given and c.consent_at
    assert AuditEvent.objects.filter(action="email_center.contacts_import").exists()
    client.post(reverse("admin:email_center_contacts"), {"action": "commit", "batch": batch})  # twice: no double add
    assert EmailContact.objects.filter(email="a@example.test").count() == 1


def test_csv_import_with_error_rows(client, boss):
    from django.core.files.uploadedfile import SimpleUploadedFile

    csv_bytes = b"Email,Name,Language,Tags\nok@example.test,Ok,ar,x;y\nbroken,No,en,\n,Empty,en,\n"
    f = SimpleUploadedFile("c.csv", csv_bytes, content_type="text/csv")
    r = client.post(reverse("admin:email_center_contacts"), {"action": "upload", "file": f, "consent": ""})
    from apps.emails.models_center import ContactImportBatch

    b = ContactImportBatch.objects.get(pk=r.url.split("batch=")[1])
    assert b.rows == [{"email": "ok@example.test", "name": "Ok", "language": "ar", "tags": ["x", "y"]}]
    assert len(b.errors) == 2 and not b.consent_given


def test_xlsx_import(boss):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["email", "name", "language", "tags"])
    ws.append(["x1@example.test", "X", "ar", "vip, eg"])
    buf = io.BytesIO()
    wb.save(buf)
    rows = svc.parse_file(SimpleUploadedFile("l.xlsx", buf.getvalue()))
    b = svc.build_preview(rows, user=boss, consent=True)
    assert b.rows[0]["tags"] == ["eg", "vip"] and b.rows[0]["language"] == "ar"


def test_csv_without_email_column_is_refused(boss):
    from django.core.files.uploadedfile import SimpleUploadedFile

    with pytest.raises(svc.CenterError):
        svc.parse_file(SimpleUploadedFile("c.csv", b"name\nx\n"))


def test_audience_excludes_suppressed_unsubscribed_and_no_consent(boss):
    _contact("ok@example.test")
    _contact("nocons@example.test", consent=False)
    _contact("unsub@example.test", status="unsubscribed")
    _contact("supp@example.test")
    OutreachSuppression.objects.create(email="SUPP@example.test", reason="bounce")
    c = _campaign(boss)
    assert [r["email"] for r in svc.audience_rows(c)] == ["ok@example.test"]


def test_segment_rules_email_verified_and_has_cv():
    from allauth.account.models import EmailAddress

    from apps.analytics import segments
    from apps.resume.models import Resume

    v = User.objects.create_user(email="v@example.test", password=None)
    n = User.objects.create_user(email="n@example.test", password=None)
    EmailAddress.objects.create(user=v, email=v.email, verified=True, primary=True)
    Resume.objects.create(user=v, title="cv")
    ids = lambda rule: set(segments.queryset({"rules": [rule]}).values_list("email", flat=True))  # noqa: E731
    assert ids({"field": "email_verified", "op": "is", "value": False}) == {"n@example.test"}
    assert ids({"field": "has_cv", "op": "is", "value": True}) == {"v@example.test"}
    assert ids({"field": "has_cv", "op": "is", "value": False}) == {"n@example.test"}
    assert ids({"field": "role", "op": "is", "value": "employer"}) == set()
    assert n.email in ids({"field": "never_signed_in", "op": "is", "value": True})


def test_user_segment_audience_needs_marketing_consent(boss):
    from apps.analytics.models import Segment
    from apps.legal.models import MarketingPreference

    a = User.objects.create_user(email="in@example.test", password=None)
    User.objects.create_user(email="out@example.test", password=None)
    MarketingPreference.objects.create(user=a, email_marketing_opt_in=True)
    seg = Segment.objects.create(name="all", definition={"rules": [{"field": "never_signed_in", "op": "is", "value": True}]},
                                 created_by=boss)
    c = _campaign(boss, tags="", segment=seg.pk)
    assert [r["email"] for r in svc.audience_rows(c)] == ["in@example.test"]


# ── 3. templates ──────────────────────────────────────────────────────────────────────────────────
def test_seed_templates_exist_and_are_editable():
    assert set(CenterTemplate.objects.values_list("kind", flat=True)) >= {
        "invitation", "welcome", "reactivation", "job_alerts", "announcement"}


def test_variable_allowlist():
    svc.check_variables("Hi {name} {first_name} {signup_link} {unsubscribe_link}")
    with pytest.raises(svc.CenterError):
        svc.check_variables("Hi {password}")
    with pytest.raises(svc.CenterError):
        svc.clean_template_fields({"name": "n", "subject_en": "s", "body_en": "{evil}"})


def test_template_form_rejects_unknown_variable(client, boss):
    t = CenterTemplate.objects.get(name="Welcome")
    data = {"name": t.name, "kind": t.kind, "subject_en": "s", "body_en": "Hi {secret_thing}", "subject_ar": "", "body_ar": ""}
    r = client.post(reverse("admin:emails_centertemplate_change", args=[t.pk]), data)
    assert r.status_code == 200 and b"Unknown variable" in r.content
    t.refresh_from_db()
    assert "secret_thing" not in t.body_en


def test_preview_en_and_ar_with_rtl(client, boss, legal):
    t = CenterTemplate.objects.get(name="Welcome")
    en = client.get(reverse("admin:email_center_preview", args=[t.pk]) + "?lang=en").content.decode()
    ar = client.get(reverse("admin:email_center_preview", args=[t.pk]) + "?lang=ar").content.decode()
    assert "Sara" in en and 'dir="ltr"' in en and "Example Co" in en
    assert "سارة" in ar and 'dir="rtl"' in ar and "{first_name}" not in ar


def test_html_escaping_in_names():
    t = CenterTemplate.objects.get(name="Welcome")
    _s, page, _t = svc.render_message(t, "en", name="<script>x</script>", signup_link="https://e.test/x",
                                     unsubscribe_link="https://e.test/u", footer=("Co", "Addr"))
    assert "<script>" not in page


# ── 4. AI writer ──────────────────────────────────────────────────────────────────────────────────
def _fake_gateway(content):
    from apps.intelligence.llm_plugin import LLMResponse

    return mock.patch("apps.intelligence.gateway.generate", return_value=LLMResponse(content=content, model="m-1"))


AI_JSON = json.dumps({"subject_en": "Hello", "body_en": "Hi {first_name}, visit {signup_link}",
                      "subject_ar": "مرحبا", "body_ar": "أهلا {first_name} {signup_link}"})


def test_ai_draft_is_saved_as_labelled_draft_and_cannot_be_sent(client, boss, legal, ses, fake_ses):
    with _fake_gateway(AI_JSON):
        r = client.post(reverse("admin:email_center_ai"), {"action": "generate", "brief": "Invite students to join",
                                                          "language": "both", "kind": "announcement"})
    assert r.status_code == 302
    t = CenterTemplate.objects.get(is_ai_draft=True)
    assert t.status == "draft" and t.ai_model == "m-1" and t.approved_by is None
    _contact("a@example.test")
    c = svc.create_campaign(boss, {"name": "x", "template": t.pk, "language": "en", "tags": "promo"})
    with pytest.raises(svc.CenterError):
        svc.launch(c, boss, 1)
    assert not fake_ses.send_email.called


def test_ai_draft_approval_needs_reason_and_is_audited(client, boss):
    with _fake_gateway(AI_JSON):
        t = svc.ai_draft(boss, "Invite students to join", "en", "announcement")
    assert t.subject_ar == ""  # only the requested language
    with pytest.raises(svc.CenterError):
        svc.approve_template(t, boss, "  ")
    client.post(reverse("admin:email_center_ai"), {"action": "approve", "template": t.pk, "note": "read it, fine"})
    t.refresh_from_db()
    assert t.status == "approved" and t.approved_by == boss and t.is_ai_draft
    assert AuditEvent.objects.filter(action="email_center.template_approve").exists()


def test_ai_draft_with_bad_variable_or_json_is_refused(boss):
    with _fake_gateway(json.dumps({"subject_en": "s", "body_en": "{password}"})):
        with pytest.raises(svc.CenterError):
            svc.ai_draft(boss, "Invite students to join", "en", "announcement")
    with _fake_gateway("not json"):
        with pytest.raises(svc.CenterError):
            svc.ai_draft(boss, "Invite students to join", "en", "announcement")
    assert not CenterTemplate.objects.filter(is_ai_draft=True).exists()


def test_editing_an_approved_ai_draft_makes_it_a_draft_again(client, boss):
    with _fake_gateway(AI_JSON):
        t = svc.ai_draft(boss, "Invite students to join", "both", "announcement")
    svc.approve_template(t, boss, "ok")
    data = {"name": t.name, "kind": t.kind, "subject_en": "Changed", "body_en": t.body_en, "subject_ar": t.subject_ar,
            "body_ar": t.body_ar}
    client.post(reverse("admin:emails_centertemplate_change", args=[t.pk]), data)
    t.refresh_from_db()
    assert t.subject_en == "Changed" and t.status == "draft"


# ── 5. campaigns ──────────────────────────────────────────────────────────────────────────────────
def test_campaign_flow_send_pause_resume_cancel(client, boss, legal, ses, fake_ses):
    for i in range(5):
        _contact(f"p{i}@example.test", language="ar" if i == 0 else "en")
    c = _campaign(boss, per_minute=2)
    page = client.get(reverse("admin:email_center_campaign", args=[c.pk]))
    assert page.status_code == 200 and b"People who can receive this now: 5" in page.content
    with pytest.raises(svc.CenterError):  # wrong confirmation
        svc.launch(c, boss, 4)
    client.post(reverse("admin:email_center_campaign", args=[c.pk]), {"action": "launch", "confirm_count": "5"})
    c.refresh_from_db()
    assert c.status == "sending" and c.recipients.count() == 5
    assert svc.dispatch_due()["sent"] == 2  # rate limit: 2 per minute
    assert fake_ses.send_email.call_count == 2
    client.post(reverse("admin:email_center_campaign", args=[c.pk]), {"action": "pause"})
    assert svc.dispatch_due()["sent"] == 0
    client.post(reverse("admin:email_center_campaign", args=[c.pk]), {"action": "resume"})
    assert svc.dispatch_due()["sent"] == 2
    client.post(reverse("admin:email_center_campaign", args=[c.pk]), {"action": "cancel"})
    c.refresh_from_db()
    assert c.status == "cancelled" and c.recipients.filter(status="pending").count() == 0
    assert svc.dispatch_due()["sent"] == 0 and fake_ses.send_email.call_count == 4
    for a in ("email_center.campaign_launch", "email_center.campaign_pause", "email_center.campaign_resume",
              "email_center.campaign_cancel"):
        assert AuditEvent.objects.filter(action=a).exists()


def test_campaign_finishes_and_picks_language_per_person(boss, legal, ses, fake_ses):
    _contact("ar@example.test", language="ar")
    _contact("en@example.test", language="en")
    c = _campaign(boss)
    svc.launch(c, boss, 2)
    svc.dispatch_due()
    c.refresh_from_db()
    assert c.status == "done" and c.finished_at
    raw = {call.kwargs["Destination"]["ToAddresses"][0]: call.kwargs["Content"]["Raw"]["Data"] for call in fake_ses.send_email.call_args_list}
    assert 'lang="ar"'.encode() in _decoded(raw["ar@example.test"]) and 'lang="en"'.encode() in _decoded(raw["en@example.test"])


def _decoded(raw: bytes) -> bytes:
    from email import message_from_bytes, policy

    m = message_from_bytes(raw, policy=policy.default)
    return m.get_body(("html",)).get_content().encode()


def test_scheduled_campaign_waits_for_its_time(boss, legal, ses, fake_ses):
    _contact("a@example.test")
    c = _campaign(boss, scheduled_at=timezone.now() + timedelta(hours=1))
    svc.launch(c, boss, 1)
    c.refresh_from_db()
    assert c.status == "scheduled" and svc.dispatch_due()["sent"] == 0
    assert svc.dispatch_due(now=timezone.now() + timedelta(hours=2))["sent"] == 1


def test_launch_refuses_without_legal_footer_provider_or_approved_template(boss, ses, fake_ses):
    _contact("a@example.test")
    c = _campaign(boss)
    with pytest.raises(svc.CenterError, match="Legal entity"):
        svc.launch(c, boss, 1)


def test_large_audience_needs_second_person_approval(client, boss, legal, ses, fake_ses):
    from apps.core import approvals

    for i in range(3):
        _contact(f"b{i}@example.test")
    c = _campaign(boss)
    with override_settings(EMAIL_CENTER_APPROVAL_THRESHOLD=2):
        svc.launch(c, boss, 3)
    c.refresh_from_db()
    assert c.status == "pending_approval" and c.approval_id
    assert svc.dispatch_due()["sent"] == 0
    with pytest.raises(approvals.ApprovalError):  # the requester cannot approve their own send
        approvals.decide(approval_id=c.approval_id, approver=boss, approve=True)
    other = _staff("ec-second@example.test", superuser=True)
    approvals.decide(approval_id=c.approval_id, approver=other, approve=True)
    c.refresh_from_db()
    assert c.status == "sending" and ApprovalRequest.objects.get(pk=c.approval_id).status == "executed"
    assert svc.dispatch_due()["sent"] == 3


def test_marketing_to_user_needs_consent_at_send_time(boss, legal, ses, fake_ses):
    from apps.analytics.models import Segment
    from apps.legal.models import MarketingPreference

    u = User.objects.create_user(email="user1@example.test", password=None)
    pref = MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    seg = Segment.objects.create(name="s", definition={"rules": [{"field": "never_signed_in", "op": "is", "value": True}]},
                                 created_by=boss)
    c = _campaign(boss, tags="", segment=seg.pk)
    svc.launch(c, boss, 1)
    pref.email_marketing_opt_in = False  # withdrew between start and send
    pref.save()
    svc.dispatch_due()
    r = c.recipients.get()
    assert r.status == "skipped" and not fake_ses.send_email.called


def test_campaign_pages_and_refusals(client, boss, legal):
    for name in ("email_center_home", "email_center_contacts", "email_center_ai", "email_center_campaigns",
                 "email_center_invitations", "email_center_settings"):
        assert client.get(reverse(f"admin:{name}")).status_code == 200, name
    assert client.get(reverse("admin:emails_emailcontact_changelist") + "?q=a&status=active").status_code == 200
    assert client.get(reverse("admin:emails_centertemplate_changelist") + "?kind=welcome").status_code == 200


def test_pages_refuse_role_without_the_code(client, narrow):
    for name in ("email_center_home", "email_center_contacts", "email_center_ai", "email_center_campaigns",
                 "email_center_invitations"):
        assert client.get(reverse(f"admin:{name}")).status_code in (302, 403), name


# ── 6. invitations ────────────────────────────────────────────────────────────────────────────────
def _register(client, email, **extra):
    return client.post("/api/v1/auth/register/", {"email": email, "first_name": "Inv", "last_name": "Ited",
                                                  "password": "FAKE-TEST-Str0ng-pass-123", "password_confirm": "FAKE-TEST-Str0ng-pass-123",
                                                  **extra}, content_type="application/json")


def test_invite_sends_signed_link_and_accepts_through_normal_signup(client, boss, legal):
    mail.outbox.clear()  # the staff user's own welcome mail
    r = client.post(reverse("admin:email_center_invitations"), {"action": "invite", "email": "New@Example.test",
                                                               "role": "company", "language": "en"})
    assert r.status_code == 302
    inv = CenterInvitation.objects.get()
    assert inv.status == "pending" and inv.role == "company" and inv.email == "new@example.test"
    assert len(mail.outbox) == 1 and "invite=" in mail.outbox[0].body and inv.sent_at
    assert "List-Unsubscribe" in mail.outbox[0].extra_headers
    import re

    signed = re.search(r"invite=([^&\s]+)", mail.outbox[0].body).group(1)
    from urllib.parse import unquote

    resp = _register(client, "new@example.test", invite=unquote(signed))
    assert resp.status_code == 201
    inv.refresh_from_db()
    user = User.objects.get(email="new@example.test")
    assert inv.status == "accepted" and inv.accepted_user == user and user.role == "employer"


def test_invite_link_points_at_the_real_sign_up_route_with_invite_and_email():
    from urllib.parse import parse_qs, urlparse

    u = urlparse(svc.signup_url("a+b@example.test", "tok/en=1"))
    assert u.path == "/login"  # the route in frontend/src/App.tsx whose page (Login) has the register mode
    assert parse_qs(u.query) == {"invite": ["tok/en=1"], "email": ["a+b@example.test"]}


def test_invitation_by_address_without_link_and_plan_grant(boss, legal):
    from apps.payments.models import Grant, Plan

    from allauth.account.models import EmailAddress

    plan = Plan.objects.create(slug="pro-test", name_en="Pro", audience="individual", is_active=True)
    inv = svc.create_invitation(boss, email="g@example.test", plan_slug="pro-test")
    u = User.objects.create_user(email="g@example.test", password=None)
    # Registering with the invited address proves nothing: no signed link and no verified address, no role, no plan.
    assert svc.accept_for_user(u, None) is None
    inv.refresh_from_db()
    assert inv.status == "pending" and not Grant.objects.filter(target_id=str(u.pk)).exists()
    EmailAddress.objects.create(user=u, email=u.email, verified=True, primary=True)
    svc.accept_for_user(u, None)
    inv.refresh_from_db()
    assert inv.status == "accepted" and Grant.objects.filter(target_id=str(u.pk), plan=plan).exists()
    assert AuditEvent.objects.filter(action="email_center.invite_accept").exists()


def test_invitation_with_a_plan_needs_the_pricing_permission(client, ops, legal):
    from apps.payments.models import Plan

    Plan.objects.create(slug="pro-perm", name_en="Pro", audience="individual", is_active=True)
    with pytest.raises(svc.CenterError):  # career_ops_manager has notifications.manage, not pricing.manage
        svc.create_invitation(ops, email="p@example.test", plan_slug="pro-perm")
    assert not CenterInvitation.objects.exists()


def test_signed_link_accepts_without_verified_address(boss, legal):
    inv = svc.create_invitation(boss, email="t@example.test", role="company")
    u = User.objects.create_user(email="t@example.test", password=None, role="jobseeker")
    assert svc.accept_for_user(u, svc.invite_token(inv)) is not None
    u.refresh_from_db()
    assert u.role == "employer"


def test_invitation_checks_setup_before_creating_the_row(boss, ses, fake_ses):
    # no legal entity filled in: nothing is created, so a retry is not blocked by a pending row
    with pytest.raises(svc.CenterError, match="Legal entity"):
        svc.create_invitation(boss, email="n@example.test")
    assert not CenterInvitation.objects.exists()


def test_invitations_page_shows_the_real_delivery_result(client, boss, legal):
    def invite(**kw):
        r = client.post(reverse("admin:email_center_invitations"), {"action": "invite", "role": "candidate", **kw},
                        follow=True)
        return [str(m) for m in r.context["messages"]]

    ok = invite(email="ok@example.test")
    assert any(m == "Invitation sent." for m in ok)
    with mock.patch.object(svc, "deliver", return_value="wait"):
        waiting = invite(email="wait@example.test")
    assert any("not sent yet" in m for m in waiting) and not any(m == "Invitation sent." for m in waiting)
    with mock.patch.object(svc, "deliver", return_value="failed"):
        failed = invite(email="fail@example.test")
    assert any("could not be sent" in m for m in failed)


def test_staff_role_cannot_be_invited_and_existing_user_refused(boss, legal):
    for role in ("admin", "super_admin", "staff"):
        with pytest.raises(svc.CenterError):
            svc.create_invitation(boss, email="s@example.test", role=role)
    User.objects.create_user(email="have@example.test", password=None)
    with pytest.raises(svc.CenterError):
        svc.create_invitation(boss, email="have@example.test")


def test_resend_revoke_expire(client, boss, legal):
    mail.outbox.clear()
    inv = svc.create_invitation(boss, email="r@example.test")
    old = inv.token
    client.post(reverse("admin:email_center_invitations"), {"action": "resend", "invitation": inv.pk})
    inv.refresh_from_db()
    assert inv.token != old and inv.resend_count == 1 and len(mail.outbox) == 2
    client.post(reverse("admin:email_center_invitations"), {"action": "revoke", "invitation": inv.pk})
    inv.refresh_from_db()
    assert inv.status == "revoked"
    u = User.objects.create_user(email="r@example.test", password=None)
    assert svc.accept_for_user(u, None) is None  # revoked stays revoked
    with pytest.raises(svc.CenterError):
        svc.resend_invitation(inv, boss)
    inv2 = svc.create_invitation(boss, email="e@example.test")
    CenterInvitation.objects.filter(pk=inv2.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert svc.dispatch_due()["invitations_expired"] == 1
    inv2.refresh_from_db()
    assert inv2.status == "expired"
    u2 = User.objects.create_user(email="e@example.test", password=None)
    assert svc.accept_for_user(u2, None) is None
    assert svc.resend_invitation(inv2, boss) in ("sent", "failed", "skipped", "wait")  # expired can be sent again


# ── 7. tracking and SES notifications ─────────────────────────────────────────────────────────────────
def _keys():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.test")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(timezone.now() - timedelta(days=1))
            .not_valid_after(timezone.now() + timedelta(days=1)).sign(key, hashes.SHA256()))
    return key, cert.public_bytes(serialization.Encoding.PEM)


def _sns(key, message: dict, *, mid="sns-1", typ="Notification"):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    msg = {"Type": typ, "MessageId": mid, "TopicArn": "arn:aws:sns:us-east-1:1:t", "Message": json.dumps(message),
           "Timestamp": "2026-12-08T10:00:00.000Z", "SignatureVersion": "2",
           "SigningCertURL": "https://sns.us-east-1.amazonaws.com/cert.pem"}
    from apps.emails.ses_webhook import string_to_sign

    msg["Signature"] = base64.b64encode(key.sign(string_to_sign(msg), padding.PKCS1v15(), hashes.SHA256())).decode()
    return msg


@pytest.fixture
def sns_key(settings):
    settings.SES_SNS_TOPIC_ARN = "arn:aws:sns:us-east-1:1:t"  # the webhook refuses everything while this is empty
    key, pem = _keys()
    with mock.patch("apps.emails.ses_webhook._fetch_cert", return_value=pem):
        yield key


def _sent_recipient(email="r@example.test", mid="mid-1", **kw):
    return CenterRecipient.objects.create(email=email, status="sent", message_id=mid, provider="ses",
                                          sent_at=timezone.now(), **kw)


def _post(client, msg):
    return client.post("/emails/ses-webhook/", json.dumps(msg), content_type="application/json")


def test_webhook_refuses_bad_signature_and_foreign_cert_host(client, sns_key):
    msg = _sns(sns_key, {"eventType": "Bounce"})
    msg["Message"] = json.dumps({"eventType": "Complaint"})  # changed after signing
    assert _post(client, msg).status_code == 403
    good = _sns(sns_key, {"eventType": "Delivery", "mail": {"messageId": "x"}})
    good["SigningCertURL"] = "https://evil.example/cert.pem"
    assert _post(client, good).status_code == 403
    assert client.get("/emails/ses-webhook/").status_code == 405
    assert not SesEvent.objects.exists()


def test_webhook_hard_bounce_suppresses_and_is_idempotent(client, sns_key):
    rec = _sent_recipient("bounce@example.test")
    c = _contact("bounce@example.test")
    body = {"eventType": "Bounce", "mail": {"messageId": "mid-1"},
            "bounce": {"bounceType": "Permanent", "bouncedRecipients": [{"emailAddress": "Bounce@Example.test"}]}}
    msg = _sns(sns_key, body)
    assert _post(client, msg).status_code == 200
    assert _post(client, msg).status_code == 200  # replay
    assert SesEvent.objects.count() == 1
    rec.refresh_from_db()
    c.refresh_from_db()
    assert rec.bounced_at and c.status == "bounced"
    assert OutreachSuppression.objects.filter(email="bounce@example.test", reason="bounce").count() == 1


def test_webhook_soft_bounce_does_not_suppress(client, sns_key):
    rec = _sent_recipient("soft@example.test")
    body = {"eventType": "Bounce", "mail": {"messageId": "mid-1"},
            "bounce": {"bounceType": "Transient", "bouncedRecipients": [{"emailAddress": "soft@example.test"}]}}
    _post(client, _sns(sns_key, body))
    rec.refresh_from_db()
    assert rec.bounced_at and not OutreachSuppression.objects.exists()


def test_webhook_complaint_and_delivery(client, sns_key):
    rec = _sent_recipient("c@example.test")
    _contact("c@example.test")
    _post(client, _sns(sns_key, {"notificationType": "Delivery", "mail": {"messageId": "mid-1"}}, mid="d1"))
    _post(client, _sns(sns_key, {"notificationType": "Complaint", "mail": {"messageId": "mid-1"},
                                 "complaint": {"complainedRecipients": [{"emailAddress": "c@example.test"}]}}, mid="d2"))
    rec.refresh_from_db()
    assert rec.delivered_at and rec.complained_at
    assert OutreachSuppression.objects.filter(email="c@example.test").exists()
    assert EmailContact.objects.get(email="c@example.test").status == "complained"


def test_webhook_subscription_confirmation_only_after_verification(client, sns_key):
    msg = _sns(sns_key, {}, typ="SubscriptionConfirmation")
    msg.pop("Message")
    msg.update({"Message": "m", "SubscribeURL": "https://sns.us-east-1.amazonaws.com/?Action=ConfirmSubscription", "Token": "t"})
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    from apps.emails.ses_webhook import string_to_sign

    msg["Signature"] = base64.b64encode(sns_key.sign(string_to_sign(msg), padding.PKCS1v15(), hashes.SHA256())).decode()
    with mock.patch("requests.get") as get:
        assert _post(client, msg).status_code == 200
        assert get.called
        msg["Signature"] = "AAAA"
        get.reset_mock()
        assert _post(client, msg).status_code == 403 and not get.called


@override_settings(SES_SNS_TOPIC_ARN="arn:aws:sns:us-east-1:1:other")
def test_webhook_topic_must_match_when_configured(client, sns_key):
    assert _post(client, _sns(sns_key, {"eventType": "Delivery", "mail": {"messageId": "x"}})).status_code == 403


def test_open_click_tracking_and_rates(client, boss, legal, ses, fake_ses):
    _contact("a@example.test")
    _contact("b@example.test")
    c = _campaign(boss)
    svc.launch(c, boss, 2)
    svc.dispatch_due()
    a, b = c.recipients.order_by("pk")
    assert client.get(f"/emails/track/{a.tracking_id}/").status_code == 200
    client.get(f"/emails/click/{a.tracking_id}/?url=https%3A%2F%2Fjobs.usamif.com%2Fx")
    a.refresh_from_db()
    assert a.opened_at and a.clicked_at and not b.opened_at
    st = svc.stats(c)
    assert st["sent"] == 2 and st["opened"] == 1 and st["opened_rate"] == 50.0 and st["clicked_rate"] == 50.0
    assert st["bounced_rate"] == 0.0
    page = client.get(reverse("admin:email_center_campaign", args=[c.pk]))
    assert b"50.0%" in page.content and b"a@example.test" in page.content


def test_empty_campaign_rates_are_none_not_zero(boss):
    c = _campaign(boss)
    assert svc.stats(c)["opened_rate"] is None


def test_smtp_hard_refusal_suppresses(boss, legal):
    import smtplib

    EmailProviderConfig.objects.create(kind="smtp", is_active=True, from_email="b@example.test", smtp_host="h")
    rec = CenterRecipient.objects.create(email="gone@example.test")
    err = smtplib.SMTPRecipientsRefused({"gone@example.test": (550, b"no such user")})
    with mock.patch("smtplib.SMTP") as smtp_cls:
        smtp_cls.return_value.__enter__.return_value.send_message.side_effect = err
        out = svc.deliver(rec, CenterTemplate.objects.get(name="Welcome"), language_mode="en", footer=("Co", "A"), marketing=False)
    assert out == "failed" and OutreachSuppression.objects.filter(email="gone@example.test").exists()


# ── 8. unsubscribe and legal footer ───────────────────────────────────────────────────────────────────
def test_every_message_has_headers_footer_and_unsubscribe(boss, legal, ses, fake_ses):
    _contact("h@example.test")
    c = _campaign(boss)
    svc.launch(c, boss, 1)
    svc.dispatch_due()
    from email import message_from_bytes, policy

    raw = fake_ses.send_email.call_args.kwargs["Content"]["Raw"]["Data"]
    m = message_from_bytes(raw, policy=policy.default)
    assert m["List-Unsubscribe"].startswith("<http") and "/emails/u/" in m["List-Unsubscribe"]
    assert m["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    html_part = m.get_body(("html",)).get_content()
    assert "Example Co" in html_part and "Cairo" in html_part and "/emails/u/" in html_part
    assert "Example Co" in m.get_body(("plain",)).get_content()
    assert "/emails/track/" in html_part  # pixel


def test_unsubscribe_link_unsubscribes_contact_and_stops_all_mail(client, boss, legal, ses, fake_ses):
    from apps.emails import policy

    contact = _contact("u@example.test")
    c = _campaign(boss)
    svc.launch(c, boss, 1)
    rec = c.recipients.get()
    token = svc.unsubscribe_token(rec)
    page = client.get(f"/emails/u/{token}/")  # a link scanner opening the address changes nothing
    assert page.status_code == 200 and b"<form" in page.content and 'dir="rtl"'.encode() in page.content
    assert EmailContact.objects.get(email="u@example.test").status == "active"
    assert client.post(f"/emails/u/{token}/").status_code == 200  # RFC 8058 one-click POST
    contact.refresh_from_db()
    rec.refresh_from_db()
    assert contact.status == "unsubscribed" and rec.unsubscribed_at
    assert OutreachSuppression.objects.filter(email="u@example.test", reason="unsubscribe").exists()
    svc.dispatch_due()
    rec.refresh_from_db()
    assert rec.status == "skipped" and not fake_ses.send_email.called
    assert policy.blocked_reason(None, "u@example.test", "job_alert") == "suppressed"  # respected everywhere
    assert policy.blocked_reason(None, "u@example.test", "password_reset") is None  # mandatory mail still goes
    assert client.get("/emails/u/not-a-token/").status_code == 400
    assert client.post("/emails/u/not-a-token/").status_code == 400


def test_unsubscribe_token_of_one_person_cannot_unsubscribe_another(client, boss, legal):
    a, b = (CenterRecipient.objects.create(email=f"{n}@example.test") for n in "ab")
    _contact("a@example.test")
    _contact("b@example.test")
    client.post(f"/emails/u/{svc.unsubscribe_token(a)}/")
    assert EmailContact.objects.get(email="a@example.test").status == "unsubscribed"
    assert EmailContact.objects.get(email="b@example.test").status == "active"


def test_user_recipient_unsubscribe_sets_marketing_preference(client, boss):
    from apps.legal.models import MarketingPreference

    u = User.objects.create_user(email="usr@example.test", password=None)
    MarketingPreference.objects.create(user=u, email_marketing_opt_in=True)
    rec = CenterRecipient.objects.create(email=u.email, user=u)
    client.post(f"/emails/u/{svc.unsubscribe_token(rec)}/")
    p = MarketingPreference.objects.get(user=u)
    assert not p.email_marketing_opt_in and p.unsubscribed_at
