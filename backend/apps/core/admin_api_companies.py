"""
Spec 04 task 1: company verification queue and company state changes, audited.

GET  /admin-api/company-verifications/?state=pending|verified|rejected|all   employers.verify
POST /admin-api/company-verifications/<profile_id>/decision/                 employers.verify + step-up
     {decision: approve|reject|revoke, reason}
POST /admin-api/companies/<uuid>/suspend/                                    employers.verify + step-up {reason}
POST /admin-api/companies/<uuid>/reactivate/                                 employers.verify + step-up {reason}

Same rules as the Django admin actions, but with a reason, a step-up code and an audit row written in the same
transaction (no row, no change). Company and candidate permissions are separate: nothing here touches a candidate.
"""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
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
        "company": {"uuid": str(p.company.uuid), "name": p.company.name, "domain": p.company.domain,
                    "website": p.company.website, "is_active": p.company.is_active},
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
            qs = qs.filter(is_verified=False, verification_requested_at__isnull=False)
        elif state == "verified":
            qs = qs.filter(is_verified=True)
        elif state == "rejected":
            qs = qs.filter(is_verified=False, verification_rejected_at__isnull=False)
        rows = [_row(p) for p in qs.order_by("verification_requested_at", "pk")[:200]]
        if state == "pending":
            rows = [r for r in rows if r["state"] == "pending"]
        elif state == "rejected":
            rows = [r for r in rows if r["state"] == "rejected"]
        return _ok({"state": state, "results": rows})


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
