"""
Spec 01 task 2.3: dual approval for sensitive actions.

A domain flow calls `create_request(...)`. A second staff member decides with
`decide(...)`. The registry below says who may request, who may approve and what
runs on approval. Rules:
- The requester never approves their own request. One exception, for actions registered with `solo_after_minutes`
  (prices and plans, never refunds or mass grants): when no other person could decide it, the requester may, after
  that delay and with a written reason. The audit row says it was a self-approval.
- The approver needs approvals.decide and the action's approve permission.
- On approval, the requester must STILL hold the request permission (checked at
  execution time, not only when the request was made). Otherwise it is marked failed.
- A request expires (default 48 h). An expired request cannot be approved.
- Every state change writes its audit row in the same transaction. If the row cannot be
  written, AuditWriteFailed is raised and the change is rolled back (the view answers 503).
- A refused attempt (self-approval, no permission, expired) is recorded AFTER the transaction,
  so raising the refusal cannot roll the audit row back.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from django.db import transaction
from django.utils import timezone

from apps.core import rbac
from apps.core.audit import AuditWriteFailed, record, record_strict  # noqa: F401  (AuditWriteFailed re-exported)
from apps.core.models import ApprovalRequest

DEFAULT_TTL_HOURS = 48
SOLO_DELAY_MINUTES = 10


@dataclass(frozen=True)
class ApprovalAction:
    key: str
    request_permission: str
    approve_permission: str
    execute: Callable[[ApprovalRequest], dict]
    risk: str = "medium"
    # P01 "Admin AI operator" rule: content written by AI is saved as a draft and goes live only through this queue.
    # An ai_draft action needs a reason to approve or reject, and may give the console a preview of the draft.
    ai_draft: bool = False
    preview: Callable[[ApprovalRequest], dict] | None = None
    solo_after_minutes: int = 0  # 0: a second person is always needed


ACTIONS: dict[str, ApprovalAction] = {}


class ApprovalError(Exception):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def register(action: ApprovalAction) -> None:
    ACTIONS[action.key] = action


def _can_approve(user, spec: ApprovalAction) -> bool:
    return bool(user.is_active and rbac.has_admin_permission(user, "approvals.decide")
                and rbac.has_admin_permission(user, spec.approve_permission))


def another_approver_exists(spec: ApprovalAction, requester_id) -> bool:
    """True when someone other than the requester could decide this action now."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    staff = get_user_model().objects.filter(is_active=True).exclude(pk=requester_id).filter(
        Q(role="admin") | Q(is_staff=True) | Q(is_superuser=True) | Q(pk__in=_role_holders()))
    return any(_can_approve(u, spec) for u in staff.iterator())


def _role_holders():
    from apps.core.models import AdminRoleAssignment

    return AdminRoleAssignment.objects.values("user_id")


def solo_block(req: ApprovalRequest, spec: ApprovalAction, note: str = "", check_note: bool = True):
    """Why the requester may not approve their own request, as (message, code), or None when they may."""
    if not spec.solo_after_minutes or another_approver_exists(spec, req.requested_by_id):
        return "You cannot approve your own request.", "self_approval_blocked"
    ready = req.created_at + timedelta(minutes=spec.solo_after_minutes)
    if timezone.now() < ready:
        return (f"You are the only approver. You can approve this after {ready:%H:%M} UTC.", "self_approval_too_early")
    if check_note and not note.strip():
        return "Write a reason to approve your own request.", "reason_required"
    return None


def create_request(*, user, action: str, payload: dict, summary: str, request=None,
                   ttl_hours: int = DEFAULT_TTL_HOURS) -> ApprovalRequest:
    spec = ACTIONS.get(action)
    if spec is None:
        raise ApprovalError("Unknown approval action.", "unknown_action")
    # user=None is a system request (an AI feature saved a draft): nobody to check, nobody who cannot approve it.
    if user is not None and not rbac.has_admin_permission(user, spec.request_permission):
        raise ApprovalError("You cannot request this action.", "not_allowed")
    with transaction.atomic():
        req = ApprovalRequest.objects.create(
            action=action, summary=summary[:300], payload=payload, risk=spec.risk, requested_by=user,
            expires_at=timezone.now() + timedelta(hours=ttl_hours),
        )
        record_strict(request=request, actor=user, action="approvals.request", target=f"approval:{req.pk} {action}",
                      result="allowed", reason=summary[:500], after={"payload_keys": sorted(payload)})
    from apps.core.admin_notifications import raise_notification

    raise_notification(category="approvals", severity="warning", title=f"Approval needed: {summary[:120]}",
                       dedupe_key=f"approval:{req.pk}", entity_ref=f"approval:{req.pk}")
    return req


def decide(*, approval_id: int, approver, approve: bool, note: str = "", request=None) -> ApprovalRequest:
    error: ApprovalError | None = None
    denial: dict | None = None  # audit row written after the transaction
    req: ApprovalRequest | None = None

    with transaction.atomic():
        req = ApprovalRequest.objects.select_for_update().select_related("requested_by").filter(pk=approval_id).first()
        spec = ACTIONS.get(req.action) if req is not None else None
        if req is None:
            error = ApprovalError("Not found.", "not_found")
        elif spec is None:
            error = ApprovalError("Unknown approval action.", "unknown_action")
        elif req.status == "pending" and req.expires_at <= timezone.now():
            # The status change is kept: only the answer is an error.
            req.status = "expired"
            req.save(update_fields=["status"])
            error = ApprovalError("This request has expired.", "expired")
            denial = dict(request=request, actor=approver, action="approvals.decide", target=f"approval:{req.pk}",
                          result="denied", status_code=409, reason="expired")
        elif req.status == "expired":
            error = ApprovalError("This request has expired.", "expired")
        elif req.status != "pending":
            error = ApprovalError("This request was already decided.", "already_decided")
        elif spec.ai_draft and not note.strip():
            error = ApprovalError("A reason is required for AI-created content.", "reason_required")
        elif req.requested_by_id == approver.pk and (blocked := solo_block(req, spec, note)):
            error = ApprovalError(*blocked)
            denial = dict(request=request, actor=approver, action="approvals.decide", target=f"approval:{req.pk}",
                          result="denied", status_code=403, reason=blocked[1])
        elif not _can_approve(approver, spec):
            error = ApprovalError("You cannot decide this request.", "not_allowed")
            denial = dict(request=request, actor=approver, action="approvals.decide", target=f"approval:{req.pk}",
                          result="denied", status_code=403, reason="approver_not_allowed")
        else:
            req.decided_by = approver
            req.decided_at = timezone.now()
            req.decision_note = note[:500]
            if not approve:
                req.status = "rejected"
                req.save()
                record_strict(request=request, actor=approver, action="approvals.reject",
                              target=f"approval:{req.pk}", result="allowed", reason=note[:500])
            else:
                requester = req.requested_by
                if req.requested_by_id is not None and (
                        requester is None or not requester.is_active
                        or not rbac.has_admin_permission(requester, spec.request_permission)):
                    req.status = "failed"
                    req.result = {"error": "requester_lost_permission"}
                    req.save()
                    record_strict(request=request, actor=approver, action="approvals.approve",
                                  target=f"approval:{req.pk}", result="denied", status_code=403,
                                  reason="requester_lost_permission")
                else:
                    try:
                        with transaction.atomic():
                            req.result = spec.execute(req) or {}
                        req.status = "executed"
                    except Exception as exc:  # the action failed; the approval stays on record
                        req.status = "failed"
                        req.result = {"error": type(exc).__name__}
                    req.save()
                    record_strict(request=request, actor=approver, action="approvals.approve",
                                  target=f"approval:{req.pk} {req.action}",
                                  result="allowed" if req.status == "executed" else "error", reason=note[:500],
                                  after={"status": req.status, "self_approved": req.requested_by_id == approver.pk})

    # Outside the transaction: a refusal must leave its audit row even though it raises.
    if denial is not None:
        record(**denial)
    if error is not None:
        raise error
    return req
