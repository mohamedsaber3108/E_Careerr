"""
Owner decision OD-01: user code must not run (no call to the outside runner)
for interview coding practice AND assessment coding questions, unless
CODE_EXECUTION_ENABLED is set. Network is blocked in these tests: any HTTP
call to a runner fails the test.
"""
from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core import code_execution


def _no_network(*a, **k):
    raise AssertionError("an outside code runner was called")


@pytest.fixture
def blocked_network():
    with patch("apps.core.code_execution.requests.post", side_effect=_no_network) as post, \
            patch("apps.core.code_execution.requests.get", side_effect=_no_network) as get:
        yield post, get


def _client(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    return c


def _user(email="coder@test.com"):
    from django.contrib.auth import get_user_model
    return get_user_model().objects.create_user(email=email, password="TestPass123!", role="jobseeker")


def test_off_by_default():
    assert code_execution.code_execution_enabled() is False


@override_settings(CODE_EXECUTION_ENABLED=False)
def test_runner_functions_refuse_without_network(blocked_network):
    post, get = blocked_network
    assert code_execution._execute_piston("print(1)", "python")["disabled"] is True
    assert code_execution._execute_judge0("print(1)", "python")["disabled"] is True
    graded = code_execution.execute_and_grade("print(1)", "python", [{"input": "", "expected": "1"}])
    assert graded["disabled"] is True
    assert not post.called and not get.called


@pytest.mark.django_db
@override_settings(CODE_EXECUTION_ENABLED=False)
def test_interview_run_endpoint_is_off(blocked_network):
    resp = _client(_user()).post(
        "/api/v1/interviews/coding-solution/", {"code": "print(1)", "language": "python"}, format="json"
    )
    assert resp.status_code == 503, resp.status_code
    assert resp.json()["errors"]["code"] == "code_execution_disabled"


@pytest.mark.django_db
@override_settings(CODE_EXECUTION_ENABLED=False)
def test_assessment_coding_question_not_run_and_not_counted_wrong(blocked_network):
    from apps.assessment.models import Assessment, AssessmentAttempt, AssessmentQuestion

    user = _user("taker@test.com")
    a = Assessment.objects.create(title="T", description="d", assessment_type="coding", passing_score=50, created_by=user)
    mc = AssessmentQuestion.objects.create(
        assessment=a, question_type="multiple_choice", title="q1", description="d",
        options=["a", "b"], correct_answer="a",
    )
    code_q = AssessmentQuestion.objects.create(
        assessment=a, question_type="coding", title="q2", description="d",
        test_cases=[{"input": "", "expected": "1"}], correct_answer="",
    )
    attempt = AssessmentAttempt.objects.create(user=user, assessment=a, attempt_number=1, status="in_progress")
    resp = _client(user).post(
        f"/api/v1/assessment/assessments/{attempt.id}/submit/",
        {"answers": {str(mc.id): "a", str(code_q.id): {"code": "print(1)", "language": "python"}}},
        format="json",
    )
    assert resp.status_code == 200, resp.content[:300]
    assert resp.json()["data"]["passed"] is None
    attempt.refresh_from_db()
    # Only the multiple-choice question is graded: 1 of 1 correct, but the
    # attempt cannot pass while a coding question waits for grading.
    assert attempt.score == 100
    assert attempt.passed is False
    assert attempt.status == "submitted"


@pytest.mark.django_db
@override_settings(CODE_EXECUTION_ENABLED=False)
def test_skipping_coding_questions_cannot_pass(blocked_network):
    """1 MC right + 2 coding (one answered with junk, one blank) must not pass."""
    from apps.assessment.models import Assessment, AssessmentAttempt, AssessmentQuestion

    user = _user("gamer@test.com")
    a = Assessment.objects.create(title="T", description="d", assessment_type="coding",
                                  passing_score=50, created_by=user)
    mc = AssessmentQuestion.objects.create(
        assessment=a, question_type="multiple_choice", title="q1", description="d",
        options=["a", "b"], correct_answer="a",
    )
    c1 = AssessmentQuestion.objects.create(assessment=a, question_type="coding", title="c1",
                                           description="d", test_cases=[], correct_answer="")
    AssessmentQuestion.objects.create(assessment=a, question_type="coding", title="c2",
                                      description="d", test_cases=[], correct_answer="")
    attempt = AssessmentAttempt.objects.create(user=user, assessment=a, attempt_number=1, status="in_progress")
    resp = _client(user).post(
        f"/api/v1/assessment/assessments/{attempt.id}/submit/",
        {"answers": {str(mc.id): "a", str(c1.id): "junk"}},
        format="json",
    )
    assert resp.status_code == 200
    attempt.refresh_from_db()
    assert attempt.passed is False
    assert attempt.status == "submitted"


@pytest.mark.django_db
def test_attempt_serializer_sends_null_passed_while_pending():
    from apps.assessment.models import Assessment, AssessmentAttempt
    from apps.assessment.serializers import AssessmentAttemptSerializer

    user = _user("ser@test.com")
    a = Assessment.objects.create(title="T", description="d", assessment_type="coding",
                                  passing_score=50, created_by=user)
    pending = AssessmentAttempt.objects.create(user=user, assessment=a, attempt_number=1,
                                               status="submitted", passed=False)
    graded = AssessmentAttempt.objects.create(user=user, assessment=a, attempt_number=2,
                                              status="graded", passed=False)
    assert AssessmentAttemptSerializer(pending).data["passed"] is None
    assert AssessmentAttemptSerializer(graded).data["passed"] is False
