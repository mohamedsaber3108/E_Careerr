"""Spec 02 req 1.2 and 2.2: admin control of the unverified-link policy and the resolver threshold.

GET /admin-api/apply-link-policy/  jobs.moderate
PUT /admin-api/apply-link-policy/  jobs.moderate + step-up {unverified_policy?, resolver_threshold?, require_fresh_check_hours?, reason}

The change and its audit row are written in one transaction (503 and rollback if the audit fails).
"""
from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok

from . import policy
from .models import ApplyLinkSetting


def _state() -> dict:
    return {"unverified_policy": policy.unverified_policy(), "resolver_threshold": policy.resolver_threshold(),
            "require_fresh_check_hours": policy.require_fresh_check_hours()}


class ApplyLinkPolicyView(APIView):
    def get_permissions(self):
        perms = [rbac.HasAdminPermission("jobs.moderate")()]
        if self.request.method == "PUT":
            perms.append(RequiresStepUp())
        return perms

    def get(self, request):
        row = ApplyLinkSetting.objects.filter(pk=1).first()
        summary = dict(row.last_reverify_summary) if row and isinstance(row.last_reverify_summary, dict) else {}
        history = summary.pop("history", [])
        last = {"summary": summary, "at": row.last_reverify_at.isoformat()} if row and row.last_reverify_at else None
        return _ok({**_state(), "last_reverify": last, "reverify_runs": history, "choices": list(policy.POLICIES), "default_threshold": policy.DEFAULT_THRESHOLD})

    def put(self, request):
        body = _body(request)
        reason = str(body.get("reason") or "").strip()[:300]
        if not reason:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
        new = {}
        if "unverified_policy" in body:
            if body["unverified_policy"] not in policy.POLICIES:
                return _fail("unverified_policy must be label or hide.", "bad_policy",
                             status.HTTP_400_BAD_REQUEST, "unverified_policy")
            new["unverified_policy"] = body["unverified_policy"]
        if "resolver_threshold" in body:
            t = body["resolver_threshold"]
            if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0.5 <= t <= 1:
                return _fail("resolver_threshold is a number from 0.5 to 1.", "bad_threshold",
                             status.HTTP_400_BAD_REQUEST, "resolver_threshold")
            new["resolver_threshold"] = float(t)
        if "require_fresh_check_hours" in body:
            h = body["require_fresh_check_hours"]
            if isinstance(h, bool) or not isinstance(h, int) or not 0 <= h <= 720:
                return _fail("require_fresh_check_hours is a whole number from 0 (off) to 720.", "bad_hours",
                             status.HTTP_400_BAD_REQUEST, "require_fresh_check_hours")
            new["require_fresh_check_hours"] = h
        if not new:
            return _fail("Nothing to change.", "empty", status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                before = _state()
                row, _ = ApplyLinkSetting.objects.get_or_create(
                    pk=1, defaults={"unverified_policy": before["unverified_policy"],
                                    "resolver_threshold": before["resolver_threshold"],
                                    "require_fresh_check_hours": before["require_fresh_check_hours"]})
                for k, v in new.items():
                    setattr(row, k, v)
                row.updated_by = request.user
                row.save()
                after = {"unverified_policy": row.unverified_policy, "resolver_threshold": row.resolver_threshold,
                         "require_fresh_check_hours": row.require_fresh_check_hours}
                _audited(request=request, action="verification.apply_link_policy.update",
                         target="apply_link_setting:1", result="allowed", status_code=200,
                         reason=reason, before=before, after=after)
        except _AuditWriteFailed:
            return _audit_down()
        policy.clear_cache()
        return _ok(after)
