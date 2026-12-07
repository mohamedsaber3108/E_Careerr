"""Spec 07 task 3: interview practice (text and voice sessions, voice credits) and coding practice."""
import pytest

from apps.payments.tests.gating_support import exhaust, refused, seed_catalogue, switch, used

pytestmark = pytest.mark.django_db

START = "/api/v1/interviews/start/"
CODING = "/api/v1/interviews/coding-problem/"
BODY = {"interview_type": "behavioral", "target_role": "Engineer", "difficulty": "easy"}


@pytest.fixture
def world(user):
    seed_catalogue()
    return user


def _start(client, mode):
    return client.post(START, {**BODY, "mode": mode}, format="json")


def test_off_by_default_refuses_nothing_even_when_the_allowance_is_used_up(auth_client, world):
    """Off: nothing is blocked. Units are counted while the request works and given back when it fails."""
    before = {key: exhaust(world, key) for key in ("interview_practice_text", "voice_interviews", "coding_practice")}
    assert not refused(_start(auth_client, "text"))
    assert not refused(_start(auth_client, "voice"))
    assert not refused(auth_client.post(CODING, {}, format="json"))
    for key, value in before.items():
        assert used(world, key) >= value  # never below what was there; a successful start adds one


def test_text_session_uses_the_text_allowance(auth_client, world, monkeypatch):
    # Voice runs as a voice session only when a provider is ready; otherwise it is counted as text (P08).
    monkeypatch.setattr("apps.interviews.views.voice_ready", lambda user: True)
    switch(True)
    exhaust(world, "interview_practice_text")
    r = _start(auth_client, "text")
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "interview_practice_text"
    assert not refused(_start(auth_client, "voice"))  # voice has its own allowance
    assert used(world, "voice_interviews") == 1


def test_voice_session_uses_the_voice_allowance(auth_client, world, monkeypatch):
    monkeypatch.setattr("apps.interviews.views.voice_ready", lambda user: True)
    switch(True)
    exhaust(world, "voice_interviews")
    r = _start(auth_client, "voice")
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "voice_interviews"


def test_voice_answer_costs_ai_credits(auth_client, world):
    switch(True)
    exhaust(world, "ai_credits")
    r = auth_client.post("/api/v1/interviews/1/voice-answer/", {}, format="multipart")
    assert r.status_code == 402 and r.json()["errors"]["feature"] == "ai_credits"


def test_coding_practice_is_limited_and_counted(auth_client, world):
    switch(True)
    auth_client.post(CODING, {}, format="json")
    assert used(world, "coding_practice") == 1
    exhaust(world, "coding_practice")
    assert auth_client.post(CODING, {}, format="json").status_code == 402


def test_voice_without_a_ready_provider_is_counted_as_a_text_session(auth_client, world, monkeypatch):
    monkeypatch.setattr("apps.interviews.views.voice_ready", lambda user: False)
    switch(True)
    exhaust(world, "voice_interviews")  # the voice allowance is gone, but this session runs as text
    assert not refused(_start(auth_client, "voice"))
    assert used(world, "interview_practice_text") == 1
