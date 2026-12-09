"""SHC-17: one event schema (product, usam_id, dedupe_key, consent purpose) and the 17 minimum events."""
import pytest
from django.contrib.auth import get_user_model

from apps.analytics import event_coverage
from apps.events.emitter import emit_sync
from apps.events.models import EventLog
from apps.legal.consent_purposes import ANALYTICS, CONSENT_PURPOSES

User = get_user_model()
pytestmark = pytest.mark.django_db


@pytest.fixture
def user():
    return User.objects.create_user(email="schema@example.test", password=None)


def test_product_defaults_to_career_and_usam_id_comes_from_the_user(user):
    emit_sync(event_type="job_saved", category="job", user=user, consent_purpose=ANALYTICS)
    row = EventLog.objects.get()
    assert row.product == "career"
    assert row.usam_id == user.uuid
    assert row.consent_purpose == ANALYTICS and ANALYTICS in CONSENT_PURPOSES
    assert row.dedupe_key is None


def test_no_user_leaves_usam_id_null():
    emit_sync(event_type="job_viewed", category="job")
    assert EventLog.objects.get().usam_id is None


def test_same_dedupe_key_writes_one_row_per_product(user):
    for _ in range(3):
        emit_sync(event_type="payment_succeeded", category="payment", user=user, dedupe_key="order:1")
    assert EventLog.objects.filter(dedupe_key="order:1").count() == 1
    emit_sync(event_type="payment_succeeded", category="payment", user=user, product="learn", dedupe_key="order:1")
    assert EventLog.objects.filter(dedupe_key="order:1").count() == 2


def test_rows_without_a_dedupe_key_are_never_dropped(user):
    emit_sync(event_type="job_saved", category="job", user=user)
    emit_sync(event_type="job_saved", category="job", user=user)
    assert EventLog.objects.count() == 2


def test_erasure_registry_blanks_the_new_identifying_columns():
    from apps.accounts.gdpr_data import CATEGORIES

    cat = next(c for c in CATEGORIES if c.key == "event_log")
    assert cat.blank["usam_id"] is None and cat.blank["dedupe_key"] is None


def test_erasure_blanks_events_that_target_the_user_even_when_written_by_someone_else(user):
    from apps.accounts.gdpr_data import _erase_event_targets

    other = User.objects.create_user(email="other@example.test", password=None)
    anon = EventLog.objects.create(event_type="first_login", category="user", target_type="user",
                                   target_id=str(user.pk), ip_address="203.0.113.7", user_agent="UA-erased",
                                   session_id="sess-erased")
    EventLog.objects.create(event_type="profile_completed", category="user", user=other, ip_address="198.51.100.9",
                            target_type="User", target_id=str(user.pk))
    EventLog.objects.create(event_type="first_login", category="user", target_type="user", target_id=str(other.pk))
    EventLog.objects.create(event_type="job_saved", category="job", target_type="job", target_id=str(user.pk))
    from apps.career.models import CareerProfile

    profile = CareerProfile.objects.create(user=user)
    EventLog.objects.create(event_type="user.profile_updated", category="user", target_type="user",
                            target_id=str(profile.uuid), data={"email": "schema@example.test"})
    assert _erase_event_targets(user) == 3
    assert not EventLog.objects.filter(target_id=str(profile.uuid)).exists()
    assert not EventLog.objects.filter(data__email="schema@example.test").exists()
    anon.refresh_from_db()
    assert (anon.ip_address, anon.user_agent, anon.session_id) == (None, "", "")
    # a row written by another signed-in account keeps that account's own context
    assert EventLog.objects.filter(user=other, ip_address="198.51.100.9").exists()
    assert not EventLog.objects.filter(target_type__iexact="user", target_id=str(user.pk)).exists()
    assert EventLog.objects.filter(target_type="user", target_id=str(other.pk)).count() == 1
    assert EventLog.objects.filter(target_type="job", target_id=str(user.pk)).count() == 1  # a job id, not the user


def test_coverage_lists_17_distinct_events_and_money_is_server_side():
    names = [row[1] for row in event_coverage.COVERAGE]
    assert len(names) == 17 and len(set(names)) == 17
    origin = {row[1]: row[2] for row in event_coverage.COVERAGE}
    for money in event_coverage.SERVER_ONLY_MONEY:
        assert origin[money] == "server"
