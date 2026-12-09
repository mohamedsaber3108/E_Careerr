"""Privacy lifecycle (AUDIT 12.14): erasure and export cover the same registry, and only the requester's data."""
import datetime
import json
import os
from datetime import timedelta

import pytest
from django.apps import apps
from django.conf import settings as dj_settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import models
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import gdpr_data
from apps.accounts.models_gdpr import AccountDeletionRequest, DataExportRequest
from apps.accounts.tasks_gdpr import execute_due_account_deletions

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    yield


def _job():
    from apps.jobs.models import Company, Job

    company, _ = Company.objects.get_or_create(name="Acme", defaults={"slug": "acme"})
    job, _ = Job.objects.get_or_create(
        slug="gdpr-job",
        defaults=dict(company=company, title="Engineer", location="Cairo", location_type="onsite", industry="technology",
                      experience_level="mid", description="d", posted_at=datetime.date.today(),
                      direct_apply_url="https://acme.example/jobs/1", apply_url_verified=True,
                      quality_state="direct_verified"),
    )
    return job


def _file(name, tag):
    return ContentFile(f"CV of {tag}".encode(), name=name)


def _contact_message(email, text):
    """A message sent through the public contact form from this address (no user link, only the sender hash)."""
    from apps.core.contact import CONTACT_REF_PREFIX, sender_hash
    from apps.core.models import AdminNotification

    key = sender_hash(email)
    return AdminNotification.objects.create(
        category="users", severity="info", title="Contact form: General inquiry",
        body=f"Topic: General inquiry\nName: X\nEmail: {email}\n\n{text}\n",
        dedupe_key=f"contact:{key}:{text[:12]}", entity_ref=f"{CONTACT_REF_PREFIX}{key}", last_seen=timezone.now(),
    )


def seed(user, tag):
    """Personal data in every place the user's own data lives. `tag` is a unique marker string."""
    from apps.career.models import CareerProfile, CoverLetter, CareerGoal
    from apps.emails.models import EmailLog
    from apps.employers.models import JobApplication
    from apps.events.models import EventLog
    from apps.jobs.models import ApplyClick, TrackerCard
    from apps.notifications.models import UserNotification
    from apps.payments import services
    from apps.payments.models import Package
    from apps.rashid.models import RashidConversation, RashidMemory, RashidMessage, RashidStoryBank
    from apps.resume.models import Resume
    from apps.users.models import Alert, Notification, SavedJob, UserProfile

    job = _job()
    user.first_name, user.last_name = f"First{tag}", f"Last{tag}"
    user.avatar.save(f"avatar-{tag}.png", _file("a.png", tag), save=True)
    UserProfile.objects.create(user=user, cv_file=_file(f"profile-cv-{tag}.pdf", tag), current_role=f"Role {tag}")
    CareerProfile.objects.create(user=user, cv_file=_file(f"career-cv-{tag}.pdf", tag),
                                 cv_parsed_data={"name": tag}, current_company=f"Company {tag}")
    CareerGoal.objects.create(user=user, title=f"Goal {tag}", goal_type="role")
    CoverLetter.objects.create(user=user, job=job, content=f"Dear hiring manager, I am {tag}")
    JobApplication.objects.create(user=user, job=job, cv_snapshot=_file(f"snap-{tag}.pdf", tag),
                                  custom_form_responses={"why": f"because {tag}"})
    conv = RashidConversation.objects.create(user=user, title=f"Chat {tag}")
    RashidMessage.objects.create(conversation=conv, role="user", content=f"my secret {tag}")
    RashidMemory.objects.create(user=user, kind="goal", text=f"remember {tag}")
    RashidStoryBank.objects.create(user=user, situation=f"situation {tag}", task="t", action="a", result="r")
    EventLog.objects.create(user=user, event_type="job_view", category="jobs", ip_address="203.0.113.7" if "VICTIM" in tag else "198.51.100.9",
                            user_agent=f"UA {tag}", session_id=f"sess-{tag}", data={"who": tag})
    Notification.objects.create(user=user, title=f"Hello {tag}", body=f"body {tag}", type="system")
    UserNotification.objects.create(user=user, notification_type="system", title=f"Note {tag}", message=f"msg {tag}")
    SavedJob.objects.create(user=user, job=job)
    Alert.objects.create(user=user, keyword=f"kw {tag}")
    ApplyClick.objects.create(user=user, job=job)
    TrackerCard.objects.create(user=user, job=job, stage="opened", notes=f"note {tag}")
    UserNotification.objects.create(user=user, notification_type="application_update", title=f"Reminder {tag}",
                                    message=f"msg {tag}", related_type="tracker_card", related_id="1")
    EmailLog.objects.create(user=user, recipient=user.email, subject=f"Subject {tag}")
    Resume.objects.create(user=user, title=f"Resume {tag}", personal_info={"name": tag}, summary=f"summary {tag}")
    _contact_message(user.email, f"please call me, {tag}")
    pkg, _ = Package.objects.get_or_create(slug="gdpr-pkg", defaults=dict(name="P", price_amount=100, currency="EGP",
                                                                         audience="individual"))
    services.create_order(user=user, package=pkg)


def _make(email, tag):
    u = User.objects.create_user(email=email, password="pw12345x")
    seed(u, tag)
    return u


@pytest.fixture
def pair():
    victim = _make("victim-zq41@example.test", "ZQVICTIM41")
    bystander = _make("bystander-zq42@example.test", "ZQBYSTANDER42")
    return victim, bystander


def _delete_through_endpoint(user):
    c = APIClient()
    c.force_authenticate(user)
    assert c.delete("/api/v1/auth/account/deletion-request/", {"reason": "bye ZQVICTIM41"}, format="json").status_code == 202
    AccountDeletionRequest.objects.filter(user=user).update(scheduled_for=timezone.now() - timedelta(minutes=1))
    execute_due_account_deletions()  # Celery runs eagerly in tests: this runs process_account_deletion


def _user_fk_models():
    user_model = User
    for m in apps.get_models():
        for f in m._meta.concrete_fields:
            if f.is_relation and f.related_model is user_model:
                yield m, f


# ------------------------------------------------------------------ (1) erasure


def test_account_deletion_removes_or_anonymises_every_personal_item(pair):
    victim, bystander = pair
    from apps.career.models import CareerProfile
    from apps.employers.models import JobApplication
    from apps.users.models import UserProfile

    paths = [victim.avatar.path, UserProfile.objects.get(user=victim).cv_file.path,
             CareerProfile.objects.get(user=victim).cv_file.path, JobApplication.objects.get(user=victim).cv_snapshot.path]
    assert victim.avatar and all(os.path.exists(p) for p in paths)
    bystander_counts = {c.key: gdpr_data._rows(c, apps.get_model(c.model), bystander).count() for c in gdpr_data.CATEGORIES}

    _delete_through_endpoint(victim)

    req = AccountDeletionRequest.objects.get(user=victim)
    assert req.status == "completed", req.error_message
    assert req.reason == "" and req.ip_address is None
    victim.refresh_from_db()
    assert victim.email == f"deleted_{victim.id}@anonymized.local"
    assert victim.first_name == "" and victim.last_name == "" and not victim.avatar
    assert victim.is_active is False and not victim.has_usable_password()
    assert not any(os.path.exists(p) for p in paths), "uploaded files must be removed from storage"

    # every registered category: deleted rows are gone, kept/anonymised rows hold nothing personal
    for cat in gdpr_data.CATEGORIES:
        model = apps.get_model(cat.model)
        qs = gdpr_data._rows(cat, model, victim)
        if cat.action == gdpr_data.DELETE:
            assert qs.count() == 0, cat.key
    # the user link on the analytics log is cleared, not just the payload
    from apps.events.models import EventLog

    assert EventLog.objects.filter(user=victim).count() == 0
    ev = EventLog.objects.get(session_id="") if EventLog.objects.filter(session_id="").exists() else None
    assert ev is not None and ev.ip_address is None and ev.user_agent == "" and ev.data == {}
    # finance rows stay, pointing at the anonymised user
    from apps.payments.models import Order

    assert Order.objects.filter(user=victim).count() == 1
    # the application row stays (counts) but the candidate's document and answers are gone
    assert JobApplication.objects.get(user=victim).custom_form_responses == {}

    # nothing personal remains anywhere: scan every text/JSON column of every model for the markers
    needles = ("ZQVICTIM41", "victim-zq41", "203.0.113.7")
    leaks = []
    for model in apps.get_models():
        for row in model._default_manager.all().iterator():
            for f in model._meta.concrete_fields:
                if isinstance(f, (models.CharField, models.TextField, models.JSONField, models.GenericIPAddressField,
                                  models.EmailField)):
                    try:
                        value = str(getattr(row, f.name))
                    except Exception:
                        continue
                    if any(n in value for n in needles):
                        leaks.append(f"{model._meta.label}.{f.name}")
    assert not leaks, sorted(set(leaks))

    # the other user is untouched
    for cat in gdpr_data.CATEGORIES:
        now = gdpr_data._rows(cat, apps.get_model(cat.model), bystander).count()
        assert now == bystander_counts[cat.key], cat.key
    bystander.refresh_from_db()
    assert bystander.is_active and bystander.email == "bystander-zq42@example.test"


def test_a_failed_category_leaves_the_account_and_the_request_retryable(pair, monkeypatch):
    victim, _ = pair
    real = gdpr_data._erase_category

    def boom(cat, user):
        if cat.key == "cover_letters":
            raise RuntimeError("disk error")
        return real(cat, user)

    monkeypatch.setattr(gdpr_data, "_erase_category", boom)
    _delete_through_endpoint(victim)
    req = AccountDeletionRequest.objects.get(user=victim)
    assert req.status == "failed" and "cover_letters" in req.error_message
    victim.refresh_from_db()
    assert victim.is_active and victim.email == "victim-zq41@example.test"  # untouched: can be re-run
    monkeypatch.setattr(gdpr_data, "_erase_category", real)
    gdpr_data.erase_user_data(victim)
    victim.refresh_from_db()
    assert victim.email.endswith("@anonymized.local")


def test_erasure_is_idempotent(pair):
    victim, _ = pair
    gdpr_data.erase_user_data(victim)
    gdpr_data.erase_user_data(victim)


def test_legal_hold_blocks_deletion(pair):
    from apps.legal.models import LegalHold

    victim, _ = pair
    LegalHold.objects.create(user=victim, reason="litigation")
    c = APIClient()
    c.force_authenticate(victim)
    c.delete("/api/v1/auth/account/deletion-request/")
    AccountDeletionRequest.objects.filter(user=victim).update(scheduled_for=timezone.now() - timedelta(minutes=1))
    execute_due_account_deletions()
    victim.refresh_from_db()
    assert victim.is_active and victim.email == "victim-zq41@example.test"


def test_erase_user_data_itself_refuses_a_held_user_and_works_after_release(pair):
    from apps.legal.models import LegalHold

    victim, _ = pair
    hold = LegalHold.objects.create(user=victim, reason="litigation")
    for kwargs in ({}, {"anonymise_user": False}):  # the task path and the GDPRService path
        with pytest.raises(gdpr_data.LegalHoldError):
            gdpr_data.erase_user_data(victim, **kwargs)
    victim.refresh_from_db()
    assert victim.email == "victim-zq41@example.test"
    hold.released_at = timezone.now()
    hold.save()
    gdpr_data.erase_user_data(victim)  # released: allowed


def test_gdpr_service_delete_user_data_touches_nothing_for_a_held_user(pair):
    from apps.core.gdpr_service import GDPRService
    from apps.legal.models import LegalHold

    victim, _ = pair
    LegalHold.objects.create(user=victim, reason="litigation")
    out = GDPRService(victim).delete_user_data()
    assert out["errors"] and out["deleted_categories"] == {}
    victim.refresh_from_db()
    assert victim.is_active and victim.email == "victim-zq41@example.test"


# ------------------------------------------------------------------ (2) export


def _export(user):
    c = APIClient()
    c.force_authenticate(user)
    r = c.post("/api/v1/auth/data-export/")
    assert r.status_code == 202, r.content
    req = DataExportRequest.objects.get(user=user)
    assert req.status == "completed", req.error_message  # eager task
    with default_storage.open(req.file_path) as fh:
        return req, json.loads(fh.read().decode("utf-8"))


def test_export_has_every_registry_category_and_only_the_requesters_data(pair):
    victim, bystander = pair
    _, data = _export(victim)
    assert set(data["categories"]) == {c.key for c in gdpr_data.CATEGORIES} | {"contact_messages"}
    assert len(data["categories"]["contact_messages"]) == 1 and "ZQVICTIM41" in data["categories"]["contact_messages"][0]["text"]
    assert data["account"]["email"] == "victim-zq41@example.test"
    text = json.dumps(data)
    assert "ZQVICTIM41" in text
    assert "ZQBYSTANDER42" not in text and "bystander-zq42" not in text
    cats = data["categories"]
    for key in ("user_profile", "career_profile", "cover_letters", "job_applications", "rashid_conversations",
                "rashid_memory", "event_log", "notifications", "user_notifications", "saved_jobs", "job_alerts",
                "apply_clicks", "resumes", "orders", "email_log"):
        assert cats[key], f"{key} missing from the export"
    assert cats["rashid_conversations"][0]["messages"][0]["content"].endswith("ZQVICTIM41")
    # secrets and other people's identities are never exported
    assert "password" not in json.dumps(data["account"])


def test_export_file_is_removed_when_the_account_is_erased(pair):
    victim, _ = pair
    req, _ = _export(victim)
    assert default_storage.exists(req.file_path)
    path = req.file_path
    gdpr_data.erase_user_data(victim)
    assert not default_storage.exists(path)
    assert not DataExportRequest.objects.filter(user=victim).exists()


# ------------------------------------------------------------------ registry completeness


def test_every_user_linked_model_is_registered_or_explained():
    registered = {c.model for c in gdpr_data.CATEGORIES}
    skip_apps = {"admin", "auth", "contenttypes", "sessions", "django_celery_beat", "token_blacklist", "authtoken"}
    missing = sorted(
        {m._meta.label for m, _ in _user_fk_models()
         if m._meta.app_label not in skip_apps and m._meta.label not in registered
         and m._meta.label not in gdpr_data.NOT_PERSONAL}
    )
    assert not missing, f"Add these to gdpr_data.CATEGORIES (or NOT_PERSONAL with a reason): {missing}"


def test_registry_models_and_fk_fields_exist():
    for cat in gdpr_data.CATEGORIES:
        model = apps.get_model(cat.model)
        names = {f.name for f in model._meta.get_fields()}
        assert set(cat.fk) <= names, cat.key
        assert set(cat.blank) <= names, cat.key
        assert cat.action in (gdpr_data.DELETE, gdpr_data.ANONYMISE, gdpr_data.KEEP)


# ------------------------------------------------------------------ contact messages follow the account e-mail


def test_erasure_removes_the_contact_messages_sent_from_the_account_email(pair):
    from apps.core.models import AdminNotification

    victim, bystander = pair
    _contact_message(victim.email, "second message ZQVICTIM41")
    _contact_message("someone-else@example.test", "unrelated ZQOTHER")
    assert AdminNotification.objects.filter(entity_ref__startswith="contact:").count() == 4

    _delete_through_endpoint(victim)

    left = list(AdminNotification.objects.filter(entity_ref__startswith="contact:").values_list("body", flat=True))
    assert not any("ZQVICTIM41" in b or "victim-zq41" in b for b in left)
    assert any("ZQBYSTANDER42" in b for b in left) and any("ZQOTHER" in b for b in left)
    assert len(left) == 2


def test_erasure_by_email_works_through_the_privacy_request_path_too(pair):
    from apps.core.models import AdminNotification

    victim, _ = pair
    gdpr_data.erase_user_data(victim)  # what both the deletion task and the privacy request flow call
    assert not AdminNotification.objects.filter(body__contains="ZQVICTIM41").exists()


def test_erasing_twice_after_the_email_was_anonymised_does_not_touch_other_messages(pair):
    from apps.core.models import AdminNotification

    victim, bystander = pair
    gdpr_data.erase_user_data(victim)
    before = AdminNotification.objects.filter(entity_ref__startswith="contact:").count()
    gdpr_data.erase_user_data(victim)
    assert AdminNotification.objects.filter(entity_ref__startswith="contact:").count() == before


# ------------------------------------------------------------------ Email Center rows follow the account e-mail


def test_erasure_removes_email_center_rows_by_address_and_keeps_the_suppression_row(pair):
    from apps.emails.models_center import CenterInvitation, CenterRecipient, EmailContact
    from apps.outreach.models import OutreachSuppression

    victim, bystander = pair
    EmailContact.objects.create(email=victim.email, name="V", consent_given=True)
    EmailContact.objects.create(email=bystander.email, name="B", consent_given=True)
    # stored in another case and with no user link: still matched by address
    rec = CenterRecipient.objects.create(email=victim.email.upper(), name="Victim Name")
    other = CenterRecipient.objects.create(email=bystander.email, name="Bystander")
    inv = CenterInvitation.objects.create(email=victim.email, name="V", token="tok-zq41",
                                          expires_at=timezone.now() + timedelta(days=3))
    OutreachSuppression.objects.create(email=victim.email, reason="unsubscribe")

    gdpr_data.erase_user_data(victim)

    assert not EmailContact.objects.filter(email__iexact="victim-zq41@example.test").exists()
    assert EmailContact.objects.filter(email=bystander.email).exists()
    rec.refresh_from_db()
    inv.refresh_from_db()
    other.refresh_from_db()
    assert rec.email == "removed@anonymized.local" and rec.name == ""
    assert inv.email == "removed@anonymized.local" and inv.name == ""
    assert other.email == bystander.email and other.name == "Bystander"
    # the suppression row stays so the address is never mailed again
    assert OutreachSuppression.objects.filter(email__iexact="victim-zq41@example.test").exists()
    gdpr_data.erase_user_data(victim)  # idempotent
