"""
Spec 04 task 3: candidate administration (view per user, drop-off flags, one support action).

GET  /admin-api/candidates/drop-offs/?flag=no_cv_3d|no_apply_14d|inactive_30d&page=   candidates.view
GET  /admin-api/candidates/<user_id>/                                                  candidates.view
POST /admin-api/candidates/<user_id>/nudge/  {kind: no_cv|no_apply|inactive, reason}   candidates.manage

Everything is behind the global switch `candidate_admin` (read with default OFF: a missing row means off).
Candidate means a job seeker. Employer and staff accounts answer 404 here, so company and candidate
administration never mix. Flags are computed from live data, nothing is stored:
  no_cv_3d      joined 3+ days ago and has no CV file and no resume
  no_apply_14d  joined 14+ days ago and has no application
  inactive_30d  last sign-in (or sign-up when never signed in) is 30+ days ago
The nudge writes one in-app notification (fixed text, English and Arabic) and an audit row in the same
transaction, at most one per kind per 7 days.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from apps.core import flags, rbac
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

logger = logging.getLogger(__name__)
User = get_user_model()

FLAG_KEY = "candidate_admin"
CANDIDATE_ROLES = ("jobseeker", "user")
PAGE_SIZE = 25
NUDGE_COOLDOWN = timedelta(days=7)

_DROP_FLAGS = ("no_cv_3d", "no_apply_14d", "inactive_30d")

# kind -> (title en, title ar, body en, body ar)
NUDGES = {
    "no_cv": (
        "Add your CV to get better matches", "أضف سيرتك الذاتية للحصول على وظائف أنسب",
        "Upload your CV and we will match you with jobs that fit your skills.",
        "ارفع سيرتك الذاتية وسنقترح عليك وظائف تناسب مهاراتك.",
    ),
    "no_apply": (
        "Ready to apply?", "هل أنت جاهز للتقديم؟",
        "Browse jobs picked for you and apply from the employer's own page.",
        "تصفّح الوظائف المختارة لك وقدّم من صفحة جهة العمل مباشرة.",
    ),
    "inactive": (
        "New jobs are waiting for you", "وظائف جديدة بانتظارك",
        "Come back and see the latest jobs that match your profile.",
        "عد لتطّلع على أحدث الوظائف المناسبة لملفك.",
    ),
}


def _gate():
    if not flags.is_enabled(FLAG_KEY, default=False):
        return _fail("Candidate administration is switched off.", "feature_off", status.HTTP_403_FORBIDDEN)
    return None


def _candidates():
    return User.objects.filter(role__in=CANDIDATE_ROLES, is_deleted=False)


def _has_cv_q():
    """Users with a CV file on either profile model, or at least one resume."""
    return (
        (Q(profile__cv_file__isnull=False) & ~Q(profile__cv_file=""))
        | (Q(career_profile__cv_file__isnull=False) & ~Q(career_profile__cv_file=""))
        | Q(resumes__isnull=False)
    )


def _flag_qs(flag: str, now=None):
    now = now or timezone.now()
    base = _candidates().filter(is_active=True)
    if flag == "no_cv_3d":
        with_cv = User.objects.filter(_has_cv_q()).values("pk")
        return base.filter(created_at__lte=now - timedelta(days=3)).exclude(pk__in=with_cv)
    if flag == "no_apply_14d":
        return (base.filter(created_at__lte=now - timedelta(days=14))
                .annotate(n_apps=Count("job_applications")).filter(n_apps=0))
    if flag == "inactive_30d":
        cut = now - timedelta(days=30)
        return base.filter(created_at__lte=cut).filter(Q(last_login__lte=cut) | Q(last_login__isnull=True))
    raise KeyError(flag)


def _user_flags(u, now=None) -> list[str]:
    return [f for f in _DROP_FLAGS if _flag_qs(f, now).filter(pk=u.pk).exists()]


def _iso(v):
    return v.isoformat() if v else None


def _brief(u) -> dict:
    return {
        "id": u.pk, "email": u.email, "name": f"{u.first_name} {u.last_name}".strip(),
        "joined_at": _iso(u.created_at), "last_login": _iso(u.last_login), "is_active": u.is_active,
    }


class AdminCandidateDropOffsView(APIView):
    permission_classes = [rbac.HasAdminPermission("candidates.view")]

    def get(self, request):
        if (off := _gate()) is not None:
            return off
        flag = request.query_params.get("flag", "")
        if flag and flag not in _DROP_FLAGS:
            return _fail("Unknown flag.", "bad_flag", status.HTTP_400_BAD_REQUEST, "flag")
        now = timezone.now()
        counts = {f: _flag_qs(f, now).count() for f in _DROP_FLAGS}
        rows, total = [], 0
        if flag:
            try:
                page = max(1, int(request.query_params.get("page", 1)))
            except (TypeError, ValueError):
                page = 1
            qs = _flag_qs(flag, now).order_by("created_at", "pk")
            total = counts[flag]
            rows = [_brief(u) for u in qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]]
        return _ok({"counts": counts, "flag": flag or None, "total": total, "page_size": PAGE_SIZE, "results": rows})


def _section(name: str, fn):
    """One broken section must not hide the rest; the failure is logged and the section reads null."""
    try:
        return fn()
    except Exception:
        logger.exception("admin_candidate_section_failed section=%s", name)
        return None


def _profile(u):
    p = getattr(u, "profile", None)
    if p is None:
        return None
    return {
        "current_role": p.current_role, "experience_years": p.experience_years, "skills": p.skills,
        "education": p.education, "languages": p.languages, "certifications": p.certifications,
        "preferences": {
            "desired_roles": p.desired_roles, "desired_locations": p.desired_locations,
            "preferred_type": p.preferred_type, "open_to_remote": p.open_to_remote,
            "min_salary": p.min_salary, "salary_currency": p.salary_currency,
            "email_alerts": p.email_alerts, "alert_frequency": p.alert_frequency,
        },
        "cv": {
            "has_file": bool(p.cv_file), "uploaded_at": _iso(p.cv_uploaded_at),
            "parse_status": p.cv_parse_status, "parsed_at": _iso(p.cv_parsed_at),
        },
    }


def _career(u):
    from apps.career.models import CareerUserSkill

    cp = getattr(u, "career_profile", None)
    skills = [{"name": s.skill.name, "proficiency": s.proficiency}
              for s in CareerUserSkill.objects.filter(user=u).select_related("skill")[:50]]
    return {
        "has_profile": cp is not None,
        "current_role": cp.current_role if cp else "",
        "current_company": cp.current_company if cp else "",
        "cv": ({"has_file": bool(cp.cv_file), "parse_status": cp.cv_parse_status, "parsed_at": _iso(cp.cv_parsed_at)}
               if cp else None),
        "target_roles": cp.target_roles if cp else [],
        "skills": skills,
    }


def _resumes(u):
    return [{"uuid": str(r.uuid), "title": r.title, "updated_at": _iso(r.updated_at)}
            for r in u.resumes.order_by("-updated_at")[:20]]


def _applications(u):
    from apps.employers.models import JobApplication

    qs = JobApplication.objects.filter(user=u)
    return {
        "total": qs.count(),
        "recent": [{"id": a.pk, "job_id": a.job_id, "status": a.status, "applied_at": _iso(a.applied_at)}
                   for a in qs.order_by("-applied_at")[:10]],
    }


def _alerts(u):
    return [{"uuid": str(a.uuid), "keyword": a.keyword, "work_mode": a.work_mode, "industry": a.industry,
             "frequency": a.frequency, "is_active": a.is_active} for a in u.alerts.all()[:20]]


def _interviews(u):
    from apps.career.models import InterviewSession as CareerSession
    from apps.interviews.models import InterviewSession as LegacySession

    rows = [{"source": "career", "uuid": str(s.uuid), "type": s.interview_type, "target_role": s.target_role,
             "mode": s.mode, "score": s.overall_score, "started_at": _iso(s.started_at),
             "completed_at": _iso(s.completed_at)}
            for s in CareerSession.objects.filter(user=u).order_by("-started_at")[:10]]
    rows += [{"source": "practice", "uuid": str(s.pk), "type": s.interview_type, "target_role": s.target_role,
              "mode": s.mode, "status": s.status, "score": s.overall_score, "started_at": _iso(s.started_at),
              "completed_at": _iso(s.completed_at)}
             for s in LegacySession.objects.filter(user=u).order_by("-started_at")[:10]]
    return rows


def _talent(u):
    ts = getattr(u, "talent_score", None)
    if ts is None:
        return None
    return {"overall": ts.overall_score, "dimensions": ts.get_dimension_breakdown(),
            "confidence": ts.ai_confidence, "calculated_at": _iso(ts.last_calculated_at)}


def _goals(u):
    return [{"uuid": str(g.uuid), "title": g.title, "type": g.goal_type, "status": g.status,
             "priority": g.priority, "target_date": _iso(g.target_date)}
            for g in u.career_goals.order_by("-created_at")[:20]]


class AdminCandidateDetailView(APIView):
    permission_classes = [rbac.HasAdminPermission("candidates.view")]

    def get(self, request, user_id: int):
        if (off := _gate()) is not None:
            return off
        u = _candidates().filter(pk=user_id).first()
        if u is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        sections = {
            "profile": lambda: _profile(u), "career": lambda: _career(u), "cv_versions": lambda: _resumes(u),
            "applications": lambda: _applications(u), "alerts": lambda: _alerts(u),
            "interviews": lambda: _interviews(u), "talent_score": lambda: _talent(u), "goals": lambda: _goals(u),
        }
        data = {"overview": _brief(u), "flags": _user_flags(u)}
        data.update({name: _section(name, fn) for name, fn in sections.items()})
        return _ok(data)


class AdminCandidateNudgeView(APIView):
    permission_classes = [rbac.HasAdminPermission("candidates.manage")]

    def post(self, request, user_id: int):
        if (off := _gate()) is not None:
            return off
        from apps.users.models import Notification

        body = _body(request)
        kind = str(body.get("kind") or "")
        reason = str(body.get("reason") or "").strip()
        if kind not in NUDGES:
            return _fail("Unknown nudge kind.", "bad_kind", status.HTTP_400_BAD_REQUEST, "kind")
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                u = _candidates().select_for_update().filter(pk=user_id, is_active=True).first()
                if u is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                recent = Notification.objects.filter(
                    user=u, type="system", metadata__admin_nudge=kind,
                    created_at__gte=timezone.now() - NUDGE_COOLDOWN).exists()
                if recent:
                    return _fail("This candidate was already nudged for this in the last 7 days.", "cooldown",
                                 status.HTTP_409_CONFLICT)
                en_t, ar_t, en_b, ar_b = NUDGES[kind]
                Notification.objects.create(
                    user=u, type="system", title=f"{en_t} | {ar_t}", body=f"{en_b}\n{ar_b}",
                    metadata={"admin_nudge": kind})
                _audited(request=request, action="candidates.nudge", target=f"user:{u.pk}", result="allowed",
                         status_code=200, reason=reason[:500], before=None, after={"kind": kind})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": user_id, "kind": kind})
