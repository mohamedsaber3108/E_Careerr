"""
Spec 04 task 1: company verification queue and company state changes, audited.

GET  /admin-api/company-verifications/?state=pending|verified|rejected|all&search=&ordering=&page=&page_size=   employers.verify
POST /admin-api/company-verifications/<profile_id>/decision/                 employers.verify + step-up
     {decision: approve|reject|revoke, reason}
POST /admin-api/companies/<uuid>/suspend/                                    employers.verify + step-up {reason}
POST /admin-api/companies/<uuid>/reactivate/                                 employers.verify + step-up {reason}

Same rules as the Django admin actions, but with a reason, a step-up code and an audit row written in the same
transaction (no row, no change). Company and candidate permissions are separate: nothing here touches a candidate.
"""
from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.list_params import ListParamError, apply_list_params
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

_STATES = {"pending", "verified", "rejected", "all"}
_DECISIONS = {"approve", "reject", "revoke"}


def _reason(request) -> str:
    return str(_body(request).get("reason") or "").strip()


def _state(p) -> str:
    if p.is_verified:
        return "verified"
    if p.verification_rejected_at and (not p.verification_requested_at
                                       or p.verification_rejected_at >= p.verification_requested_at):
        return "rejected"
    if p.verification_requested_at:
        return "pending"
    return "not_requested"


def _domain_match(p) -> bool | None:
    domain = (p.company.domain or "").strip().lower().lstrip("@")
    if not domain:
        return None
    email = (p.user.email or "").lower()
    return email.rsplit("@", 1)[-1] == domain


def _row(p) -> dict:
    return {
        "id": p.pk,
        "state": _state(p),
        "company": {"id": p.company_id, "uuid": str(p.company.uuid), "name": p.company.name,
                    "domain": p.company.domain, "website": p.company.website, "is_active": p.company.is_active},
        "employer": {"user_id": p.user_id, "email": p.user.email, "job_title": p.job_title},
        "domain_email_match": _domain_match(p),
        "requested_at": p.verification_requested_at.isoformat() if p.verification_requested_at else None,
        "note": p.verification_note,
        "verified_at": p.verified_at.isoformat() if p.verified_at else None,
        "verified_by": p.verified_by.email if p.verified_by_id else None,
        "rejected_at": p.verification_rejected_at.isoformat() if p.verification_rejected_at else None,
        "decision_note": p.verification_decision_note,
    }


class AdminCompanyVerificationListView(APIView):
    permission_classes = [rbac.HasAdminPermission("employers.verify")]

    def get(self, request):
        from apps.employers.models import EmployerProfile

        state = request.query_params.get("state", "pending")
        if state not in _STATES:
            return _fail("Unknown state.", "bad_state", status.HTTP_400_BAD_REQUEST, "state")
        qs = EmployerProfile.objects.select_related("company", "user", "verified_by")
        if state == "pending":
            qs = qs.filter(is_verified=False, verification_requested_at__isnull=False).filter(
                Q(verification_rejected_at__isnull=True) | Q(verification_rejected_at__lt=F("verification_requested_at")))
        elif state == "verified":
            qs = qs.filter(is_verified=True)
        elif state == "rejected":
            qs = qs.filter(is_verified=False, verification_rejected_at__isnull=False).filter(
                Q(verification_requested_at__isnull=True)
                | Q(verification_rejected_at__gte=F("verification_requested_at")))
        term = (request.query_params.get("search") or "").strip()[:100]
        if term:  # P01: search on the server, not in the browser
            qs = qs.filter(Q(company__name__icontains=term) | Q(user__email__icontains=term)
                           | Q(company__domain__icontains=term))
        try:
            page_rows, meta = apply_list_params(request, qs, default="requested_at", orderings={
                "requested_at": "verification_requested_at", "company": "company__name", "email": "user__email"})
        except ListParamError as exc:
            return _fail(exc.message, "bad_param", status.HTTP_400_BAD_REQUEST, exc.field)
        return _ok({"state": state, "results": [_row(p) for p in page_rows], **meta})


class AdminCompanyVerificationDecisionView(APIView):
    permission_classes = [rbac.HasAdminPermission("employers.verify"), RequiresStepUp]

    def post(self, request, profile_id: int):
        from apps.employers.models import EmployerProfile

        body = _body(request)
        decision = str(body.get("decision") or "")
        reason = _reason(request)
        if decision not in _DECISIONS:
            return _fail("Decision must be approve, reject or revoke.", "bad_decision",
                         status.HTTP_400_BAD_REQUEST, "decision")
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                p = (EmployerProfile.objects.select_for_update().select_related("company", "user")
                     .filter(pk=profile_id).first())
                if p is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {"state": _state(p), "is_verified": p.is_verified}
                now = timezone.now()
                if decision == "approve":
                    if p.is_verified:
                        return _fail("Already verified.", "already_verified", status.HTTP_409_CONFLICT)
                    p.is_verified, p.verified_at, p.verified_by = True, now, request.user
                    p.verification_rejected_at, p.verification_decision_note = None, reason[:500]
                elif decision == "reject":
                    if p.is_verified:
                        return _fail("Revoke a verified employer instead.", "is_verified", status.HTTP_409_CONFLICT)
                    p.verification_rejected_at, p.verification_decision_note = now, reason[:500]
                else:  # revoke
                    if not p.is_verified:
                        return _fail("Not verified.", "not_verified", status.HTTP_409_CONFLICT)
                    p.is_verified, p.verified_at, p.verified_by = False, None, None
                    p.verification_rejected_at, p.verification_decision_note = now, reason[:500]
                p.save(update_fields=["is_verified", "verified_at", "verified_by",
                                      "verification_rejected_at", "verification_decision_note"])
                _audited(request=request, action=f"employers.verification.{decision}",
                         target=f"employer_profile:{p.pk} company:{p.company_id}", result="allowed",
                         status_code=200, reason=reason[:500], before=before,
                         after={"state": _state(p), "is_verified": p.is_verified})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_row(p))


class _CompanyState(APIView):
    permission_classes = [rbac.HasAdminPermission("employers.verify"), RequiresStepUp]
    target_active = False
    action = ""

    def post(self, request, uuid):
        from apps.jobs.models import Company

        reason = _reason(request)
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        try:
            with transaction.atomic():
                c = Company.objects.select_for_update().filter(uuid=uuid).first()
                if c is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                before = {"is_active": c.is_active}
                c.is_active = self.target_active
                c.save(update_fields=["is_active"])
                _audited(request=request, action=self.action, target=f"company:{c.pk}", result="allowed",
                         status_code=200, reason=reason[:500], before=before, after={"is_active": c.is_active})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"uuid": str(c.uuid), "is_active": c.is_active})


class AdminCompanySuspendView(_CompanyState):
    target_active = False
    action = "companies.suspend"


class AdminCompanyReactivateView(_CompanyState):
    target_active = True
    action = "companies.reactivate"


# ---------------------------------------------------------------------------
# Spec 04 task 4: company team, jobs, applicants, usage and quality metrics (read only).
#   GET /admin-api/companies/<uuid>/overview/    employers.view, behind the switch `company_admin_insights`
# Applicants are counts by stage only: no candidate identity leaves this endpoint.
# ---------------------------------------------------------------------------
INSIGHTS_FLAG = "company_admin_insights"


def listing_quality(post) -> tuple[int, list[str]]:
    """0-100 from five fixed checks; returns the score and the checks that failed."""
    checks = [
        (25, "description_300", len((post.description or "").strip()) >= 300),
        (20, "requirements_100", len((post.requirements or "").strip()) >= 100),
        (20, "salary_range", bool(post.salary_min and post.salary_max)),
        (25, "apply_url_verified", bool(post.apply_url_verified)),
        (10, "location", bool((post.location or "").strip())),
    ]
    return sum(w for w, _, ok in checks if ok), [name for _, name, ok in checks if not ok]


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    v = sorted(values)
    mid = len(v) // 2
    return v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2


class AdminCompanyOverviewView(APIView):
    permission_classes = [rbac.HasAdminPermission("employers.view")]

    def get(self, request, uuid):
        from apps.core import flags

        if not flags.is_enabled(INSIGHTS_FLAG, default=False):
            return _fail("Company insights are switched off.", "feature_off", status.HTTP_403_FORBIDDEN)
        from django.db.models import Count, Sum

        from apps.core.models import CompanySubscription
        from apps.employers.models import (
            EmployerProfile, EmployerTeamMember, JobApplication, JobPosting, TalentPool,
        )
        from apps.jobs.models import Company

        c = Company.objects.filter(uuid=uuid).first()
        if c is None:
            return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
        now = timezone.now()

        owners = EmployerProfile.objects.filter(company=c).select_related("user")
        members = EmployerTeamMember.objects.filter(company=c).select_related("user")
        team = {
            "employers": [{"user_id": p.user_id, "email": p.user.email, "job_title": p.job_title,
                           "verified": p.is_verified} for p in owners],
            "members": [{"id": m.pk, "email": m.user.email if m.user_id else m.invite_email, "role": m.role,
                         "active": m.is_active, "pending": m.accepted_at is None} for m in members],
            "active_seats": members.filter(is_active=True, accepted_at__isnull=False).count(),
        }

        posts = JobPosting.objects.filter(company=c)
        by_status = {r["status"]: r["n"] for r in posts.values("status").annotate(n=Count("pk"))}
        expired = posts.filter(status="published", expires_at__lt=now).count()
        live = posts.filter(status__in=("published", "pending_review"))
        scored = []
        for p in live.order_by("-created_at")[:200]:
            score, missing = listing_quality(p)
            scored.append({"uuid": str(p.uuid), "title": p.title, "status": p.status, "score": score,
                           "missing": missing})
        jobs = {
            "by_status": by_status, "expired": expired, "total": posts.count(),
            "recent": [{"uuid": str(p.uuid), "title": p.title, "status": p.status,
                        "published_at": p.published_at.isoformat() if p.published_at else None,
                        "expires_at": p.expires_at.isoformat() if p.expires_at else None}
                       for p in posts.order_by("-created_at")[:20]],
        }

        apps_qs = JobApplication.objects.filter(job__employer_posting__company=c)
        stages = {r["status"]: r["n"] for r in apps_qs.values("status").annotate(n=Count("pk"))}
        total_apps = sum(stages.values())
        responded = apps_qs.filter(first_response_at__isnull=False)
        hours = [(a - b).total_seconds() / 3600
                 for a, b in responded.values_list("first_response_at", "applied_at")[:5000]]
        applicants = {"total": total_apps, "by_stage": stages}
        funnel = {
            "applied": total_apps,
            "viewed": total_apps - stages.get("applied", 0),
            "shortlisted": stages.get("shortlisted", 0),
            "rejected": stages.get("rejected", 0),
        }
        median_h = _median(hours)
        response = {
            "median_hours": round(median_h, 1) if median_h is not None else None,
            "responded": responded.count(), "total": total_apps,
            "note": "Measured from the first status change after the field was added; older applications are not counted.",
        }

        sub = CompanySubscription.objects.filter(company=c).select_related("plan").first()
        totals = posts.aggregate(views=Sum("views_count"), clicks=Sum("clicks_count"))
        plan = None
        if sub is not None:
            plan = {"name": sub.plan.name, "status": sub.status, "started_at": sub.started_at.isoformat(),
                    "job_posting_limit": sub.plan.job_posting_limit, "seat_limit": sub.plan.seat_limit,
                    "candidate_search_limit": sub.plan.candidate_search_limit}
        usage = {
            "plan": plan,
            "active_postings": posts.filter(status="published").count(),
            "active_seats": team["active_seats"],
            "views": totals["views"] or 0, "clicks": totals["clicks"] or 0,
            "applications_30d": apps_qs.filter(applied_at__gte=now - timedelta(days=30)).count(),
            "talent_pools": TalentPool.objects.filter(employer__company=c).count(),
        }
        quality = {
            "average": round(sum(s["score"] for s in scored) / len(scored)) if scored else None,
            "listings": scored,
        }
        return _ok({
            "company": {"uuid": str(c.uuid), "name": c.name, "domain": c.domain, "is_active": c.is_active},
            "team": team, "jobs": jobs, "applicants": applicants, "usage": usage, "quality": quality,
            "response_time": response, "funnel": funnel,
        })
