"""
Spec 01 task 2.3: dual approval for sensitive actions.

A domain flow calls `create_request(...)`. A second staff member decides with
`decide(...)`. The registry below says who may request, who may approve and what
runs on approval. Rules:
- The requester never approves their own request.
- The approver needs approvals.decide and the action's approve permission.
- On approval, the requester must STILL hold the request permission (checked at
  execution time, not only when the request was made). Otherwise it is marked failed.
- A request expires (default 48 h). An expired request cannot be approved.
- Every create and decision is written to the audit log.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from django.db import transaction
from django.utils import timezone

from apps.core import rbac
from apps.core.audit import record
from apps.core.models import ApprovalRequest

DEFAULT_TTL_HOURS = 48


@dataclass(frozen=True)
class ApprovalAction:
    key: str
    request_permission: str
    approve_permission: str
    execute: Callable[[ApprovalRequest], dict]
    risk: str = "medium"


ACTIONS: dict[str, ApprovalAction] = {}


class ApprovalError(Exception):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def register(action: ApprovalAction) -> None:
    ACTIONS[action.key] = action


def create_request(*, user, action: str, payload: dict, summary: str, request=None,
                   ttl_hours: int = DEFAULT_TTL_HOURS) -> ApprovalRequest:
    spec = ACTIONS.get(action)
    if spec is None:
        raise ApprovalError("Unknown approval action.", "unknown_action")
    if not rbac.has_admin_permission(user, spec.request_permission):
        raise ApprovalError("You cannot request this action.", "not_allowed")
    req = ApprovalRequest.objects.create(
        action=action, summary=summary[:300], payload=payload, risk=spec.risk, requested_by=user,
        expires_at=timezone.now() + timedelta(hours=ttl_hours),
    )
    record(request=request, actor=user, action="approvals.request", target=f"approval:{req.pk} {action}",
           result="allowed", reason=summary[:500], after={"payload_keys": sorted(payload)})
    from apps.core.admin_notifications import raise_notification

    raise_notification(category="approvals", severity="warning", title=f"Approval needed: {summary[:120]}",
                       dedupe_key=f"approval:{req.pk}", entity_ref=f"approval:{req.pk}")
    return req


def _expire_if_due(req: ApprovalRequest) -> bool:
    if req.status == "pending" and req.expires_at <= timezone.now():
        req.status = "expired"
        req.save(update_fields=["status"])
        return True
    return req.status == "expired"


def decide(*, approval_id: int, approver, approve: bool, note: str = "", request=None) -> ApprovalRequest:
    with transaction.atomic():
        req = ApprovalRequest.objects.select_for_update().select_related("requested_by").filter(pk=approval_id).first()
        if req is None:
            raise ApprovalError("Not found.", "not_found")
        spec = ACTIONS.get(req.action)
        if spec is None:
            raise ApprovalError("Unknown approval action.", "unknown_action")
        if _expire_if_due(req):
            raise ApprovalError("This request has expired.", "expired")
        if req.status != "pending":
            raise ApprovalError("This request was already decided.", "already_decided")
        if req.requested_by_id == approver.pk:
            record(request=request, actor=approver, action="approvals.decide", target=f"approval:{req.pk}",
                   result="denied", status_code=403, reason="self_approval_blocked")
            raise ApprovalError("You cannot approve your own request.", "self_approval_blocked")
        if not (rbac.has_admin_permission(approver, "approvals.decide")
                and rbac.has_admin_permission(approver, spec.approve_permission)):
            raise ApprovalError("You cannot decide this request.", "not_allowed")

        req.decided_by = approver
        req.decided_at = timezone.now()
        req.decision_note = note[:500]
        if not approve:
            req.status = "rejected"
            req.save()
            record(request=request, actor=approver, action="approvals.reject", target=f"approval:{req.pk}",
                   result="allowed", reason=note[:500])
            return req

        # Permission re-check at execution time.
        requester = req.requested_by
        if requester is None or not requester.is_active or not rbac.has_admin_permission(
                requester, spec.request_permission):
            req.status = "failed"
            req.result = {"error": "requester_lost_permission"}
            req.save()
            record(request=request, actor=approver, action="approvals.approve", target=f"approval:{req.pk}",
                   result="denied", status_code=403, reason="requester_lost_permission")
            return req
        try:
            with transaction.atomic():
                req.result = spec.execute(req) or {}
            req.status = "executed"
        except Exception as exc:  # the action failed; the approval stays on record
            req.status = "failed"
            req.result = {"error": type(exc).__name__}
        req.save()
        record(request=request, actor=approver, action="approvals.approve", target=f"approval:{req.pk} {req.action}",
               result="allowed" if req.status == "executed" else "error", reason=note[:500],
               after={"status": req.status})
        return req
