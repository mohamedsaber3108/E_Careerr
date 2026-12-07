"""Spec 08: the interview start and completion events are emitted by the server (the shared conftest stubs the AI)."""
import pytest
from django.urls import reverse

from apps.events.models import EventLog
from apps.interviews.models import InterviewQuestion, InterviewSession

pytestmark = pytest.mark.django_db


def test_start_and_complete_emit_one_event_each_with_enums_only(auth_client, user):
    r = auth_client.post(reverse("interviews:interview-sessions-start"), {
        "interview_type": "technical", "target_role": "Very Private Role", "difficulty": "hard", "mode": "text"},
        format="json")
    assert r.status_code == 201, r.content
    started = EventLog.objects.get(event_type="interview_session_started", user=user)
    assert started.data == {"interview_type": "technical", "difficulty": "hard"}
    assert "Private" not in repr(started.data)
    session = InterviewSession.objects.get(user=user)
    InterviewQuestion.objects.filter(session=session).update(answer_text="my answer")
    r = auth_client.post(reverse("interviews:interview-sessions-complete", kwargs={"pk": session.pk}))
    assert r.status_code == 200, r.content
    done = EventLog.objects.get(event_type="interview_session_completed", user=user)
    assert done.data == {"interview_type": "technical", "score_band": "high"}
    assert EventLog.objects.filter(event_type="interview_session_started").count() == 1
