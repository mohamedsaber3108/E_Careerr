import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core.models import AuditEvent
from apps.events.models import EventLog

pytestmark = pytest.mark.django_db
SECRETS = ["sara@example.test", "Sara Ali", "my number is 0100 555 1234", "cv-sara.pdf", "private note", "x@y.test"]


@pytest.fixture
def rows():
    mk = lambda t, d: EventLog.objects.create(event_type=t, category="user", data=d)  # noqa: E731
    return {
        "reg": mk("user_registered", {"email": "sara@example.test", "source": "register_view"}),
        "cand": mk("employer_candidate_viewed", {"candidate_name": "Sara Ali", "candidate_email": "sara@example.test",
                                                  "job_title": "Dev"}),
        "invite": mk("employer_team_invited", {"email": "x@y.test", "role": "admin", "registered": False}),
        "msg": mk("ai_message_sent", {"message": "my number is 0100 555 1234"}),
        "cv": mk("cv_uploaded", {"filename": "cv-sara.pdf", "size": 123}),
        "verify": mk("employer_verification_requested", {"company": "Acme", "note": "private note"}),
        "nested": mk("feature_used", {"meta": {"phone": "1", "ok": 2}}),
        "clean": mk("job_viewed", {"source": "job_detail"}),
        "new_msg": mk("ai_message_sent", {"chars": 12, "channel": "ws"}),
    }


def run(*args):
    out = io.StringIO()
    call_command("scrub_event_pii", *args, stdout=out)
    return out.getvalue()


def snapshot():
    return {r.pk: r.data for r in EventLog.objects.all()}


def test_dry_run_is_the_default_changes_nothing_and_prints_no_values(rows):
    before = snapshot()
    text = run()
    assert snapshot() == before
    assert "DRY RUN" in text and "user_registered: 1 rows" in text and "Total rows to change: 7" in text
    assert "ai_message_sent: 1 rows" in text and "replaced by its length" in text
    assert "job_viewed" not in text
    for secret in SECRETS:
        assert secret not in text
    assert AuditEvent.objects.filter(action="events.scrub_pii").count() == 0


def test_apply_needs_a_limit_and_a_backup_confirmation(rows):
    with pytest.raises(CommandError):
        run("--apply", "--confirm-backup")
    with pytest.raises(CommandError):
        run("--apply", "--limit", "10")
    assert snapshot()[rows["reg"].pk]["email"] == "sara@example.test"


def test_apply_drops_only_identifying_keys_and_keeps_the_rest(rows):
    run("--apply", "--limit", "100", "--confirm-backup")
    data = {k: EventLog.objects.get(pk=r.pk).data for k, r in rows.items()}
    assert data["reg"] == {"source": "register_view"}
    assert data["cand"] == {"job_title": "Dev"}
    assert data["invite"] == {"role": "admin", "registered": False}
    assert data["msg"] == {"chars": 26}  # the text becomes its length
    assert data["cv"] == {"size": 123}
    assert data["verify"] == {"company": "Acme"}
    assert data["nested"] == {"meta": {"ok": 2}}
    assert data["clean"] == {"source": "job_detail"} and data["new_msg"] == {"chars": 12, "channel": "ws"}
    blob = repr(list(EventLog.objects.values_list("data", flat=True)))
    for secret in SECRETS:
        assert secret not in blob


def test_apply_is_idempotent_and_a_second_run_finds_nothing(rows):
    run("--apply", "--limit", "100", "--confirm-backup")
    after = snapshot()
    text = run("--apply", "--limit", "100", "--confirm-backup")
    assert snapshot() == after and "Scrubbed 0 rows" in text
    assert "No EventLog row holds identifying keys." in run()


def test_limit_caps_one_run_and_the_next_run_continues(rows):
    text = run("--apply", "--limit", "2", "--batch", "1", "--confirm-backup")
    assert "Scrubbed 2 rows" in text
    left = run()
    assert "Total rows to change: 5" in left
    run("--apply", "--limit", "100", "--confirm-backup")
    assert "No EventLog row holds identifying keys." in run()


def test_nested_keys_in_dicts_and_lists_are_found_and_scrubbed_and_label_names_survive():
    deep = EventLog.objects.create(event_type="feature_used", category="user", data={
        "a": {"b": {"email": "deep@example.test"}}, "people": [{"first_name": "Sara", "role": "x"}, 5, "ok"]})
    skill = EventLog.objects.create(event_type="skill_added", category="user", data={"name": "Python", "level": 2})
    person = EventLog.objects.create(event_type="user_registered", category="user", data={"name": "Sara Ali"})
    text = run()
    assert "feature_used: 1 rows" in text and "user_registered: 1 rows" in text and "skill_added" not in text
    run("--apply", "--limit", "10", "--confirm-backup")
    assert EventLog.objects.get(pk=deep.pk).data == {"a": {"b": {}}, "people": [{"role": "x"}, 5, "ok"]}
    assert EventLog.objects.get(pk=skill.pk).data == {"name": "Python", "level": 2}
    assert EventLog.objects.get(pk=person.pk).data == {}


def test_emitter_keeps_name_only_for_label_events_and_scrubs_lists():
    from apps.events.emitter import scrub_event_data

    assert scrub_event_data({"name": "Python"}, "skill_added") == {"name": "Python"}
    assert scrub_event_data({"name": "Sara"}, "user_registered") == {}
    assert scrub_event_data({"name": "x"}) == {}
    assert scrub_event_data({"rows": [{"email": "a@b.test", "n": 1}]}, "job_viewed") == {"rows": [{"n": 1}]}


def test_apply_with_nothing_to_change_writes_no_audit_row():
    EventLog.objects.create(event_type="job_viewed", category="job", data={"source": "x"})
    assert "Scrubbed 0 rows" in run("--apply", "--limit", "10", "--confirm-backup")
    assert AuditEvent.objects.filter(action="events.scrub_pii").count() == 0


def test_each_apply_run_writes_one_audit_row_without_values(rows):
    run("--apply", "--limit", "100", "--confirm-backup")
    a = AuditEvent.objects.get(action="events.scrub_pii")
    assert a.after["rows"] == 7 and a.after["limit"] == 100 and a.after["by_type"]["user_registered"] == 1
    for secret in SECRETS:
        assert secret not in repr(a.after)
