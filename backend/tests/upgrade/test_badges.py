"""Patch 02: a badge comes only from a passed attempt."""
from unittest import mock

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_nobody_gives_themselves_a_badge(django_user_model):
    client = APIClient()
    client.force_authenticate(django_user_model.objects.create_user(email="bd@example.test", password=None, role="jobseeker"))
    assert client.post("/api/v1/assessment/badges/create/", {"skill_name": "Python", "score": 100}, format="json").status_code == 403


def _client(django_user_model, email="bd@example.test"):
    client = APIClient()
    user = django_user_model.objects.create_user(email=email, password=None, role="jobseeker")
    client.force_authenticate(user)
    return client, user


def _assessment(user, **questions):
    from apps.assessment.models import Assessment, AssessmentQuestion

    a = Assessment.objects.create(created_by=user, title="T", assessment_type="multiple_choice", passing_score=50)
    made = {k: AssessmentQuestion.objects.create(assessment=a, question_type=k, title=k, correct_answer=v, order=i)
            for i, (k, v) in enumerate(questions.items())}
    return a, made


@pytest.mark.django_db
def test_the_api_never_sends_answers(django_user_model):
    client, user = _client(django_user_model)
    _assessment(user, single_choice="b", essay="")
    raw = client.get("/api/v1/assessment/assessments/").content.decode()
    assert "single_choice" in raw and "correct_answer" not in raw and "test_cases" not in raw


@pytest.mark.django_db
def test_single_choice_is_graded_essay_waits_and_there_is_one_submission(django_user_model):
    from apps.assessment.models import AssessmentAttempt

    client, user = _client(django_user_model)
    a, q = _assessment(user, single_choice="b", essay="")
    attempt = AssessmentAttempt.objects.create(user=user, assessment=a, attempt_number=1, status="in_progress")
    url = f"/api/v1/assessment/assessments/{attempt.id}/submit/"
    answers = {str(q["single_choice"].id): "b", str(q["essay"].id): "my text"}
    with mock.patch("apps.intelligence.career_ai.career_ai_service.generate_assessment_feedback", return_value={}):
        data = client.post(url, {"answers": answers}, format="json").json()["data"]
        assert (data["score"], data["passed"], data["waiting_for_person"]) == (100, None, 1)
        assert client.post(url, {"answers": answers}, format="json").status_code == 409


@pytest.mark.django_db
def test_hide_unearned_badges_counts_first_and_keeps_the_earned_one(django_user_model, capsys):
    from apps.assessment.models import AssessmentAttempt, SkillBadge
    from apps.skills.models import Skill

    client, user = _client(django_user_model)
    earned, made_up = (Skill.objects.create(name=n, esco_uri=f"test:{n}") for n in ("Upgradeone", "Upgradetwo"))
    a, _ = _assessment(user)
    a.skills.add(earned)
    AssessmentAttempt.objects.create(user=user, assessment=a, attempt_number=1, status="graded", passed=True)
    for skill in (earned, made_up):
        SkillBadge.objects.create(user=user, skill=skill, score=100)
    call_command("hide_unearned_badges")
    assert "would hide: 1" in capsys.readouterr().out and not SkillBadge.objects.exclude(hidden_at=None).exists()
    call_command("hide_unearned_badges", "--write")
    shown = client.get("/api/v1/assessment/badges/").json()["data"]
    assert [b["skill_name"] for b in shown] == ["Upgradeone"] and SkillBadge.objects.count() == 2
