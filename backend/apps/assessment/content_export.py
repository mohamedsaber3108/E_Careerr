"""Career practice content, as plain data, for the Education product (FT-25 step 3).

`build_export()` reads assessments and their questions and nothing else: no user, no attempt, no result, no badge, no
e-mail. It writes nothing to the database. The shape is versioned (`SCHEMA`) so the receiving side can refuse a file it
does not understand. Used by `manage.py export_practice_content`.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .models import Assessment

SCHEMA = "career-practice-content/v1"


def _question(q) -> dict:
    return {
        "id": str(q.pk),
        "order": q.order,
        "type": q.question_type,  # coding, multiple_choice, single_choice, essay
        "title": q.title,
        "description": q.description,
        "options": q.options if isinstance(q.options, list) else [],
        "correct_answer": q.correct_answer,
        "starter_code": q.starter_code,
        "test_cases": q.test_cases if isinstance(q.test_cases, list) else [],
        "points": q.points,
    }


def build_export(include_drafts: bool = False) -> dict:
    """Active assessments (and drafts when asked) with their questions in order."""
    statuses = ["active", "draft"] if include_drafts else ["active"]
    items = []
    for a in Assessment.objects.filter(status__in=statuses).order_by("created_at", "pk").prefetch_related("skills", "questions"):
        items.append({
            "id": str(a.pk),
            "title": a.title,
            "description": a.description,
            "assessment_type": a.assessment_type,
            "difficulty": a.difficulty,
            "status": a.status,
            "passing_score": a.passing_score,
            "skills": sorted(s.name for s in a.skills.all()),
            "questions": [_question(q) for q in sorted(a.questions.all(), key=lambda q: (q.order, str(q.pk)))],
        })
    return {
        "schema": SCHEMA,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source": "E-Career (jobs.usamif.com)",
        "assessments": items,
    }
