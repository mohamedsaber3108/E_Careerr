"""
Spec 01 tasks 2.3 and 6: approvals inbox and staff notifications.

GET  /admin-api/approvals/                 approvals.decide   all requests (filter ?status=)
GET  /admin-api/approvals/mine/            any staff          my own requests
POST /admin-api/approvals/<id>/decide/     approvals.decide + step-up  {approve: bool, note}

GET  /admin-api/notifications/             system.health      ?status= &category= &severity=
GET  /admin-api/notifications/summary/     system.health      counts for the bell
POST /admin-api/notifications/<id>/action/ system.health      {action: ack|assign|snooze|resolve|note, ...}
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.views import APIView

from apps.accounts import mfa
from apps.accounts.mfa import RequiresStepUp
from apps.core import approvals, rbac
from apps.core.list_params import ListParamError, apply_list_params
from apps.core.audit import AuditWriteFailed, record, record_strict
from apps.core.models import AdminNotification, ApprovalRequest
from apps.core.role_views import _audit_down, _body, _fail, _ok


class IsStaff(BasePermission):
    """Holds at least one admin role and passes the MFA gate."""

    def has_permission(self, request, view):
        reason = mfa.mfa_block_reason(request)
        if reason:
            self.message = {"code": reason, "detail": "Multi-factor sign-in is required for staff."}
            return False
        return bool(rbac.user_roles(request.user))


def _preview(a: ApprovalRequest, spec, viewer) -> dict | None:
    """What the approver is about to publish. Only AI drafts carry one, only a viewer who holds the action's own
    approve permission sees it, and an action without a preview function shows nothing (never the raw payload)."""
    if spec is None or not spec.ai_draft or spec.preview is None:
        return None
    if viewer is None or not rbac.has_admin_permission(viewer, spec.approve_permission):
        return None
    try:
        return spec.preview(a)
    except Exception:  # a missing source never breaks the list
        return {"kind": "unavailable"}


def _approval_row(a: ApprovalRequest, viewer=None) -> dict:
    spec = approvals.ACTIONS.get(a.action)
    return {
        "ai_draft": bool(spec and spec.ai_draft), "preview": _preview(a, spec, viewer),
        "id": a.pk, "action": a.action, "summary": a.summary, "risk": a.risk, "status": a.status,
        "requested_by": a.requested_by.email if a.requested_by_id else "",
        "decided_by": a.decided_by.email if a.decided_by_id else "",
        "decision_note": a.decision_note, "created_at": a.created_at.isoformat(),
        "expires_at": a.expires_at.isoformat(),
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "result": a.result,
    }


class ApprovalListView(APIView):
    permission_classes = [rbac.HasAdminPermission("approvals.decide")]

    def get(self, request):
        qs = ApprovalRequest.objects.select_related("requested_by", "decided_by")
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        kind = request.query_params.get("action")
        if kind:  # P01: one type of request, for example job_summary.publish
            qs = qs.filter(action=kind[:80])
        # expired rows are marked on read so the queue never shows a stale "pending"
        ApprovalRequest.objects.filter(status="pending", expires_at__lte=timezone.now()).update(status="expired")
        term = (request.query_params.get("search") or "").strip()[:100]
        if term:  # P01: search and paging on the server
            qs = qs.filter(Q(summary__icontains=term) | Q(action__icontains=term)
                           | Q(requested_by__email__icontains=term))
        try:
            rows, meta = apply_list_params(request, qs, default="-created_at", orderings={
                "created_at": "created_at", "expires_at": "expires_at", "risk": "risk", "status": "status"})
        except ListParamError as exc:
            return _fail(exc.message, "bad_param", status.HTTP_400_BAD_REQUEST, exc.field)
        return _ok({"results": [_approval_row(a, request.user) for a in rows], **meta})


BULK_MAX = 500
# Only low-risk, human-reviewable drafts may be decided in one go. Anything that sends mail or runs an admin-agent
# write needs a look at each item, so it is never added here by its ai_draft flag alone.
BULK_ALLOWED = frozenset({"job_summary.publish", "skills.translate_ar"})


class ApprovalBulkDecideView(APIView):
    """P01: approve or reject many AI drafts of ONE type with one reason (POST /admin-api/approvals/bulk-decide/).

    Body: {action, approve, note, ids: [..]} or {action, approve, note, all_pending: true}; at most 500 per call.
    Only the actions in BULK_ALLOWED (never risk high) are allowed here. Every item goes through approvals.decide on its own, so each one has its
    own permission check, its own audit row and its own result; one refusal never stops the others.
    """

    permission_classes = [rbac.HasAdminPermission("approvals.decide"), RequiresStepUp]

    def post(self, request):
        body = _body(request)
        kind = body.get("action")
        spec = approvals.ACTIONS.get(kind) if isinstance(kind, str) else None
        if spec is None or not spec.ai_draft or kind not in BULK_ALLOWED or spec.risk == "high":
            return _fail("Bulk decisions are only for AI drafts of one known type.", "bad_action",
                         status.HTTP_400_BAD_REQUEST, "action")
        if not isinstance(body.get("approve"), bool):
            return _fail("approve must be true or false.", "bad_decision", status.HTTP_400_BAD_REQUEST, "approve")
        note = str(body.get("note") or "").strip()
        if len(note) < 3:
            return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "note")
        ids = body.get("ids")
        if body.get("all_pending") is True:
            ids = list(ApprovalRequest.objects.filter(action=kind, status="pending", expires_at__gt=timezone.now())
                       .order_by("created_at").values_list("pk", flat=True)[:BULK_MAX])
        elif (not isinstance(ids, list) or not ids or len(ids) > BULK_MAX
              or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids)):
            return _fail(f"Send 1 to {BULK_MAX} ids, or all_pending.", "bad_ids", status.HTTP_400_BAD_REQUEST, "ids")
        else:
            wrong = ApprovalRequest.objects.filter(pk__in=ids).exclude(action=kind).exists()
            if wrong:
                return _fail("All items must be of the same type.", "mixed_types", status.HTTP_400_BAD_REQUEST, "ids")
        done, refused = 0, {}
        for pk in ids:
            try:
                approvals.decide(approval_id=pk, approver=request.user, approve=body["approve"], note=note,
                                 request=request)
                done += 1
            except AuditWriteFailed:
                # Earlier items are already decided and committed, so the caller gets the counts with the 503.
                res = _audit_down()
                res.data["data"] = {"action": kind, "requested": len(ids), "decided": done, "refused": refused,
                                    "stopped": True}
                return res
            except approvals.ApprovalError as e:
                refused[e.code] = refused.get(e.code, 0) + 1
        return _ok({"action": kind, "requested": len(ids), "decided": done, "refused": refused})


class MyApprovalsView(APIView):
    permission_classes = [IsStaff]

    def get(self, request):
        qs = ApprovalRequest.objects.filter(requested_by=request.user).select_related("requested_by", "decided_by")
        return _ok({"results": [_approval_row(a, request.user) for a in qs[:100]]})


class ApprovalDecideView(APIView):
    permission_classes = [rbac.HasAdminPermission("approvals.decide"), RequiresStepUp]

    def post(self, request, approval_id: int):
        body = _body(request)
        if not isinstance(body.get("approve"), bool):
            return _fail("approve must be true or false.", "bad_decision", status.HTTP_400_BAD_REQUEST, "approve")
        try:
            req = approvals.decide(approval_id=approval_id, approver=request.user, approve=body["approve"],
                                   note=str(body.get("note") or ""), request=request)
        except AuditWriteFailed:
            return _audit_down()
        except approvals.ApprovalError as e:
            http = {"not_found": 404, "self_approval_blocked": 403, "not_allowed": 403,
                    "reason_required": 400}.get(e.code, 409)
            return _fail(str(e), e.code, http)
        return _ok(_approval_row(req, request.user))


def _note_row(n: AdminNotification) -> dict:
    return {
        "id": n.pk, "category": n.category, "severity": n.severity, "title": n.title, "body": n.body,
        "entity_ref": n.entity_ref, "status": n.status, "count": n.count,
        "first_seen": n.first_seen.isoformat(), "last_seen": n.last_seen.isoformat(),
        "snoozed_until": n.snoozed_until.isoformat() if n.snoozed_until else None,
        "assignee": n.assignee.email if n.assignee_id else "", "notes": n.notes,
    }


def _wake_snoozed():
    AdminNotification.objects.filter(status="snoozed", snoozed_until__lte=timezone.now()).update(
        status="open", snoozed_until=None)


class NotificationListView(APIView):
    permission_classes = [rbac.HasAdminPermission("system.health")]

    def get(self, request):
        _wake_snoozed()
        qs = AdminNotification.objects.select_related("assignee")
        q = request.query_params
        st = q.get("status") or "active"
        if st == "active":
            qs = qs.exclude(status="resolved")
        elif st != "all":
            qs = qs.filter(status=st)
        for f in ("category", "severity"):
            if q.get(f):
                qs = qs.filter(**{f: q[f]})
        order = {"critical": 0, "high": 1, "warning": 2, "info": 3}
        rows = sorted(qs[:300], key=lambda n: (order.get(n.severity, 9), -n.last_seen.timestamp()))
        return _ok({"results": [_note_row(n) for n in rows]})


class NotificationSummaryView(APIView):
    permission_classes = [rbac.HasAdminPermission("system.health")]

    def get(self, request):
        _wake_snoozed()
        active = AdminNotification.objects.exclude(status="resolved")
        by_sev = {r["severity"]: r["n"] for r in active.values("severity").annotate(n=Count("id"))}
        pending = 0
        if rbac.has_admin_permission(request.user, "approvals.decide"):
            pending = ApprovalRequest.objects.filter(status="pending", expires_at__gt=timezone.now()).count()
        return _ok({"open": active.filter(status="open").count(), "by_severity": by_sev,
                    "pending_approvals": pending})


class NotificationActionView(APIView):
    permission_classes = [rbac.HasAdminPermission("system.health")]

    def post(self, request, notification_id: int):
        body = _body(request)
        action = str(body.get("action") or "")
        note = str(body.get("note") or "").strip()
        try:
            return self._act(request, notification_id, body, action, note)
        except AuditWriteFailed:
            return _audit_down()

    def _act(self, request, notification_id, body, action, note):
        with transaction.atomic():
            n = AdminNotification.objects.select_for_update().filter(pk=notification_id).first()
            if n is None:
                return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
            before = {"status": n.status, "assignee": n.assignee_id}
            now = timezone.now()
            if action == "ack":
                n.status = "acknowledged"
            elif action == "assign":
                User = get_user_model()
                target = User.objects.filter(pk=body.get("user_id"), is_active=True).first()
                if target is None or not rbac.user_roles(target):
                    return _fail("The assignee must be an active staff user.", "bad_assignee",
                                 status.HTTP_400_BAD_REQUEST, "user_id")
                n.assignee = target
            elif action == "snooze":
                try:
                    hours = int(body.get("hours"))
                except (TypeError, ValueError):
                    return _fail("hours must be a number.", "bad_hours", status.HTTP_400_BAD_REQUEST, "hours")
                if not 1 <= hours <= 24 * 30:
                    return _fail("hours must be between 1 and 720.", "bad_hours", status.HTTP_400_BAD_REQUEST, "hours")
                n.status, n.snoozed_until = "snoozed", now + timedelta(hours=hours)
            elif action == "reopen":
                from apps.core.admin_notifications import reopen_notification

                if not reopen_notification(n):
                    return _fail("Only a resolved alert can be reopened, and not while another alert with the same "
                                 "key is open.", "cannot_reopen", status.HTTP_409_CONFLICT, "action")
                n.refresh_from_db()
            elif action == "resolve":
                if not note:
                    return _fail("A note is required to resolve.", "note_required", status.HTTP_400_BAD_REQUEST, "note")
                n.status, n.resolved_at = "resolved", now
            elif action != "note":
                return _fail("Unknown action.", "bad_action", status.HTTP_400_BAD_REQUEST, "action")
            if note:
                n.notes = list(n.notes) + [{"by": request.user.email, "at": now.isoformat(), "text": note[:500]}]
            elif action == "note":
                return _fail("A note is required.", "note_required", status.HTTP_400_BAD_REQUEST, "note")
            n.save()
            record_strict(request=request, action=f"notifications.{action}", target=f"notification:{n.pk}",
                          result="allowed", status_code=200, reason=note[:500], before=before,
                          after={"status": n.status, "assignee": n.assignee_id})
        return _ok(_note_row(n))


class AdminMeView(APIView):
    """What the admin console needs to draw itself: my permissions, the environment and global switches."""

    permission_classes = [IsStaff]

    def get(self, request):
        import os

        from django.conf import settings

        from apps.core.models import FeatureFlag

        user = request.user
        env = os.getenv("DJANGO_ENVIRONMENT") or ("development" if settings.DEBUG else "production")
        device = mfa.get_device(user)
        return _ok({
            "id": user.pk, "email": user.email, "name": f"{user.first_name} {user.last_name}".strip(),
            "roles": sorted(rbac.user_roles(user)),
            "permissions": sorted(rbac.user_permissions(user)),
            "environment": env,
            "mfa": {"required": mfa.mfa_required_setting(), "confirmed": bool(device and device.confirmed),
                    "session_verified": mfa.request_has_mfa(request)},
            "flags": {f.key: f.is_enabled for f in FeatureFlag.objects.all()},
        })
