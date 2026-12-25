"""FT-25 step 3: the practice content export holds questions only, and writes nothing to the database."""
import json

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.assessment.content_export import SCHEMA, build_export
from apps.assessment.models import Assessment, AssessmentAttempt, AssessmentQuestion

pytestmark = pytest.mark.django_db
User = get_user_model()


def _assessment(owner, title="Python basics", status="active", kind="multiple_choice"):
    return Assessment.objects.create(
        created_by=owner, assessment_type=kind, title=title, description="d", status=status, passing_score=70)


def _question(a, order, qtype="single_choice", **kw):
    data = dict(assessment=a, question_type=qtype, title=f"Q{order}", description="text", order=order,
                options=["a", "b", "c"], correct_answer="b", points=10)
    data.update(kw)
    return AssessmentQuestion.objects.create(**data)


def test_export_lists_active_assessments_with_questions_in_order():
    owner = User.objects.create_user(email="owner@example.test", password=None, role="admin")
    a = _assessment(owner)
    _question(a, 2)
    _question(a, 1)
    _assessment(owner, "Hidden draft", status="draft")
    data = build_export()
    assert data["schema"] == SCHEMA
    assert [x["title"] for x in data["assessments"]] == ["Python basics"]
    assert [q["order"] for q in data["assessments"][0]["questions"]] == [1, 2]
    assert data["assessments"][0]["questions"][0]["correct_answer"] == "b"


def test_drafts_come_only_when_asked():
    owner = User.objects.create_user(email="o2@example.test", password=None, role="admin")
    _assessment(owner, "Draft one", status="draft")
    assert build_export()["assessments"] == []
    assert [x["title"] for x in build_export(include_drafts=True)["assessments"]] == ["Draft one"]


def test_the_file_holds_no_user_data():
    owner = User.objects.create_user(email="secret-owner@example.test", password=None, role="admin")
    taker = User.objects.create_user(email="taker@example.test", password=None, role="candidate")
    a = _assessment(owner)
    _question(a, 1)
    AssessmentAttempt.objects.create(user=taker, assessment=a, attempt_number=1, status="submitted", score=88)
    text = json.dumps(build_export())
    for forbidden in ("secret-owner@example.test", "taker@example.test", "created_by", "attempt", "user"):
        assert forbidden not in text


def test_the_command_writes_the_file_and_never_overwrites(tmp_path):
    owner = User.objects.create_user(email="o3@example.test", password=None, role="admin")
    _question(_assessment(owner), 1)
    out = tmp_path / "content.json"
    call_command("export_practice_content", "--out", str(out))
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == SCHEMA and len(data["assessments"][0]["questions"]) == 1
    with pytest.raises(CommandError):
        call_command("export_practice_content", "--out", str(out))


def test_the_export_changes_nothing_in_the_database(tmp_path):
    owner = User.objects.create_user(email="o4@example.test", password=None, role="admin")
    _question(_assessment(owner), 1)
    before = (Assessment.objects.count(), AssessmentQuestion.objects.count(), AssessmentAttempt.objects.count())
    call_command("export_practice_content", "--out", str(tmp_path / "x.json"), "--include-drafts")
    after = (Assessment.objects.count(), AssessmentQuestion.objects.count(), AssessmentAttempt.objects.count())
    assert before == after
