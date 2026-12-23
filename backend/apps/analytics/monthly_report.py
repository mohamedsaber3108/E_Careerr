"""Monthly self-development report (FT-18): what a person did and learned last month, from Career data only.

Behind the `monthly_report` switch (OFF by default; per-user and per-company overrides apply because every check
passes the user). It reads only data this product already holds for the person:
  * the application board (`TrackerCard`): cards that moved into a stage during the month;
  * skills (`CareerUserSkill`): how many, how many were added in the month, how many are verified;
  * the talent score (`TalentScore`): the dimensions now, and the change since last month's report.
The talent score keeps no history of its own (it is rewritten each time), so the change comes from the report
saved the month before (`MonthlyReport.data`). A person's first report shows no change.

It does not use practice data (interviews, coding practice, assessments), which move to another product (FT-25),
and the practice dimension of the talent score is left out of the strongest and weakest picks. It never calls a
model: the next steps come from fixed rules. A report is one row per person and month and is built once.

The report covers the last full calendar month. Counts of skills and the score are the values when it was built.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from django.utils import timezone

from apps.analytics.models import MonthlyReport

logger = logging.getLogger(__name__)
FLAG = "monthly_report"
FEATURE = "monthly_report"
EMAIL_FLAG = "monthly_report_email"
ADDED_NAMES_SHOWN = 5
NEXT_STEPS_SHOWN = 3

# Talent score dimensions the report may name. The practice (interview) dimension is left out on purpose.
DIMENSIONS = ("skill_score", "experience_score", "education_score", "portfolio_score", "growth_score",
              "communication_score")
# A weak dimension -> the step that helps and the Career page for it. Fixed rules, no model.
STEP_FOR = {
    "skill_score": ("add_skills", "/app/skills"),
    "experience_score": ("fill_experience", "/app/profile"),
    "education_score": ("fill_education", "/app/profile"),
    "portfolio_score": ("add_portfolio", "/app/profile"),
    "growth_score": ("see_matches", "/app/recommendations"),
    "communication_score": ("polish_cv", "/app/resume"),
}


def enabled(user=None) -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, user=user, default=False)


def email_enabled(user=None) -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(EMAIL_FLAG, user=user, default=False)


def entitlement(user) -> tuple[bool, dict | None]:
    """(entitled, upgrade payload). The payload is the 402 body other gated features return, or None."""
    from apps.payments import entitlements

    try:
        entitlements.check_user(user, FEATURE)
        return True, None
    except entitlements.EntitlementDenied as denied:
        return False, denied.errors_payload
    except Exception:
        logger.exception("monthly_report entitlement lookup failed")
        return False, None


def period_for(today: date | None = None) -> tuple[date, date]:
    """(first day, last day) of the last full calendar month before `today`."""
    today = today or timezone.localdate()
    end = today.replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


def _previous(user, period_end: date):
    return MonthlyReport.objects.filter(user=user, period_end__lt=period_end).order_by("-period_end").first()


def _applications(user, start: date, end: date) -> dict:
    from apps.jobs.models import TrackerCard

    moved = TrackerCard.objects.filter(user=user, stage_changed_at__date__gte=start, stage_changed_at__date__lte=end)
    out = {stage: moved.filter(stage=stage).count() for stage in ("saved", "opened", "applied", "interview", "offer")}
    out["on_board"] = TrackerCard.objects.filter(user=user).exclude(stage="closed").count()
    return out


def _skills(user, start: date, end: date, previous: dict | None) -> dict:
    from apps.career.models import CareerUserSkill

    mine = CareerUserSkill.objects.filter(user=user)
    added = list(mine.filter(created_at__date__gte=start, created_at__date__lte=end)
                 .values_list("skill__name", flat=True)[:ADDED_NAMES_SHOWN])
    return {
        "total": mine.count(),
        "added": mine.filter(created_at__date__gte=start, created_at__date__lte=end).count(),
        "added_names": [n for n in added if n],
        "verified": mine.filter(verified=True).count(),
        "previous_total": (previous or {}).get("skills", {}).get("total"),
    }


def _score(user, previous: dict | None) -> dict | None:
    from apps.career.models import TalentScore

    ts = TalentScore.objects.filter(user=user).first()
    if ts is None:
        return None
    dims = {d: round(float(getattr(ts, d) or 0) * 100) for d in DIMENSIONS}
    if not any(dims.values()):
        return None  # never calculated: nothing honest to show
    overall = round(float(ts.overall_score or 0) * 100)
    before = ((previous or {}).get("score") or {}).get("overall")
    ranked = sorted(dims.items(), key=lambda kv: kv[1])
    return {
        "overall": overall,
        "previous": before,
        "change": None if before is None else overall - before,
        "dimensions": dims,
        "weakest": ranked[0][0],
        "strongest": ranked[-1][0],
    }


def _next_steps(apps: dict, skills: dict, score: dict | None) -> list[dict]:
    steps = []
    if not apps["applied"] and not apps["interview"] and not apps["offer"]:
        steps.append({"key": "start_applying", "link": "/app/jobs"})
    if score:
        key, link = STEP_FOR[score["weakest"]]
        steps.append({"key": key, "link": link})
    if not skills["added"] and not any(s["key"] == "add_skills" for s in steps):
        steps.append({"key": "add_skills", "link": "/app/skills"})
    return steps[:NEXT_STEPS_SHOWN]


def compute(user, start: date, end: date, previous: dict | None = None) -> dict:
    apps = _applications(user, start, end)
    skills = _skills(user, start, end, previous)
    score = _score(user, previous)
    return {
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "applications": apps,
        "skills": skills,
        "score": score,
        "next_steps": _next_steps(apps, skills, score),
        "has_activity": bool(apps["saved"] or apps["opened"] or apps["applied"] or apps["interview"]
                             or apps["offer"] or skills["added"]),
    }


def get_or_build(user, today: date | None = None) -> MonthlyReport | None:
    """The report for the last full month. Built once per person and month. None when the user has nothing to
    report yet (no skills and no board cards): an empty report would only say that."""
    start, end = period_for(today)
    existing = MonthlyReport.objects.filter(user=user, period_end=end).first()
    if existing:
        return existing
    previous = _previous(user, end)
    data = compute(user, start, end, previous.data if previous else None)
    if not data["has_activity"] and not data["skills"]["total"] and not data["applications"]["on_board"]:
        return None
    report, _ = MonthlyReport.objects.get_or_create(
        user=user, period_end=end, defaults={"period_start": start, "data": data})
    return report


# Words for the email (Arabic, English). The web card has its own copy in the i18n files.
STEP_TEXT = {
    "start_applying": ("ابدأ بالتقديم على وظيفة واحدة هذا الشهر.", "Apply to one job this month."),
    "add_skills": ("أضف مهارة جديدة إلى ملفك.", "Add a new skill to your profile."),
    "fill_experience": ("أكمل قسم الخبرة في ملفك.", "Complete the experience section of your profile."),
    "fill_education": ("أكمل قسم التعليم في ملفك.", "Complete the education section of your profile."),
    "add_portfolio": ("أضف عملاً إلى معرض أعمالك.", "Add a piece of work to your portfolio."),
    "see_matches": ("افتح الوظائف المقترحة لك.", "Open the jobs matched to you."),
    "polish_cv": ("حسّن سيرتك الذاتية.", "Polish your CV."),
}
DIMENSION_TEXT = {
    "skill_score": ("المهارات", "Skills"), "experience_score": ("الخبرة", "Experience"),
    "education_score": ("التعليم", "Education"), "portfolio_score": ("الأعمال", "Portfolio"),
    "growth_score": ("النمو", "Growth"), "communication_score": ("التواصل", "Communication"),
}


def compute_unsaved(user, today: date | None = None) -> dict:
    """The report as it would be built now, never saved. Used by the staff test send, which must show a real
    message even for an account with nothing to report."""
    start, end = period_for(today)
    previous = _previous(user, end)
    return compute(user, start, end, previous.data if previous else None)


def email_context(user, data: dict) -> dict:
    """Flat variables for the monthly email, built from a report's data."""
    from apps.emails.tasks import _site

    score = data.get("score")
    return {
        "user_name": user.get_full_name() or user.email.split("@")[0],
        "platform_url": _site(),
        "period_start": data["period"]["start"],
        "period_end": data["period"]["end"],
        "applications": data["applications"],
        "skills": data["skills"],
        "score": score,
        "score_change_abs": abs(score["change"]) if score and score.get("change") is not None else None,
        "weakest_ar": DIMENSION_TEXT[score["weakest"]][0] if score else "",
        "weakest_en": DIMENSION_TEXT[score["weakest"]][1] if score else "",
        "strongest_ar": DIMENSION_TEXT[score["strongest"]][0] if score else "",
        "strongest_en": DIMENSION_TEXT[score["strongest"]][1] if score else "",
        "steps": [{"ar": STEP_TEXT[s["key"]][0], "en": STEP_TEXT[s["key"]][1], "link": s["link"]}
                  for s in data["next_steps"]],
    }


def present(report: MonthlyReport) -> dict:
    return {"period_start": report.period_start.isoformat(), "period_end": report.period_end.isoformat(),
            **{k: v for k, v in report.data.items() if k != "period"}}
