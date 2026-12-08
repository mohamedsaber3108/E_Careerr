"""User admin: verify/unverify e-mail (M5.2b) and duplicate-account merge with approval (M5.2c).

Merge rules (master spec 5.2): validated workflow, conflict preview, history kept, nothing deleted.
* Only rows in SAFE_MOVES are re-pointed to the surviving account. A row that would break a unique rule stays on the
  duplicate and is counted as a conflict.
* Money and legal records (MANUAL_REVIEW) are never moved. Their counts are shown so a person can review them.
* The duplicate is deactivated, never deleted. Both accounts get an internal note.
* Staff accounts cannot be merged. A second person must approve (apps/core/approvals.py, action `users.merge`).
"""
from __future__ import annotations

from django.apps import apps
from django.db import IntegrityError, transaction

from apps.core import approvals

ACTION = "users.merge"
# (model label, field) re-pointed from the duplicate to the surviving account.
SAFE_MOVES: list[tuple[str, str]] = [
    ("employers.JobApplication", "user"),
    ("users.SavedJob", "user"),
    ("users.Alert", "user"),
    ("resume.Resume", "user"),
    ("career.CoverLetter", "user"),
    ("career.CareerGoal", "user"),
    ("core.AdminUserNote", "user"),
]
# Counted and shown, never moved.
MANUAL_REVIEW: list[tuple[str, str]] = [
    ("payments.Order", "user"),
    ("payments.LedgerAccount", "owner_user"),
    ("core.UserSubscription", "user"),
    ("legal.PrivacyRequest", "user"),
    ("legal.ConsentRecord", "user"),
    ("legal.PolicyAcceptance", "user"),
    ("employers.EmployerProfile", "user"),
    ("account.EmailAddress", "user"),
]


class MergeRefused(Exception):
    pass


def resolve_target(text: str):
    """The surviving account from an e-mail or a numeric id (None when not found)."""
    from apps.accounts.models import User

    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        return User.objects.filter(pk=int(text)).first()
    return User.objects.filter(email__iexact=text).first()


def check_pair(source, target) -> None:
    """Raises MergeRefused with a plain reason."""
    from apps.core import rbac

    if source is None or target is None:
        raise MergeRefused("Both accounts must exist.")
    if source.pk == target.pk:
        raise MergeRefused("An account cannot be merged into itself.")
    for u in (source, target):
        if rbac.user_roles(u):  # any admin role; rbac counts role=admin and superusers
            raise MergeRefused(f"{u.email}: staff accounts cannot be merged.")
    if not target.is_active:
        raise MergeRefused("The surviving account must be active.")
    if source.admin_notes.filter(text__startswith="Merged into").exists():
        raise MergeRefused(f"{source.email} was already merged.")


def _count(label, field, user) -> int:
    return apps.get_model(label)._default_manager.filter(**{field: user}).count()


def manual_review_counts(source) -> dict[str, int]:
    return {label: n for label, field in MANUAL_REVIEW if (n := _count(label, field, source))}


def move_rows(source, target) -> dict:
    """Re-point the safe rows. Returns {"moved": {label: n}, "conflicts": {label: n}}."""
    moved: dict[str, int] = {}
    conflicts: dict[str, int] = {}
    for label, field in SAFE_MOVES:
        model = apps.get_model(label)
        for pk in list(model._default_manager.filter(**{field: source}).values_list("pk", flat=True)):
            try:
                with transaction.atomic():
                    model._default_manager.filter(pk=pk).update(**{field: target})
                moved[label] = moved.get(label, 0) + 1
            except IntegrityError:
                conflicts[label] = conflicts.get(label, 0) + 1
    return {"moved": moved, "conflicts": conflicts}


def preview(source, target) -> dict:
    """Dry run: the real move inside a transaction that is rolled back. Nothing is saved."""
    with transaction.atomic():
        result = move_rows(source, target)
        transaction.set_rollback(True)
    result["manual"] = manual_review_counts(source)
    return result


def execute_merge(req) -> dict:
    """Approval executor: re-checks the pair, moves the safe rows, deactivates the duplicate, writes notes and audit."""
    from apps.accounts.models import User
    from apps.core.admin_user_views import _revoke_sessions
    from apps.core.audit import record_strict
    from apps.core.models import AdminUserNote

    source = User.objects.select_for_update().filter(pk=req.payload["source_id"]).first()
    target = User.objects.select_for_update().filter(pk=req.payload["target_id"]).first()
    check_pair(source, target)  # a MergeRefused marks the approval as failed
    result = move_rows(source, target)
    manual = manual_review_counts(source)
    source.is_active = False
    source.status = "inactive"
    source.save(update_fields=["is_active", "status"])
    _revoke_sessions(source)
    actor = req.decided_by
    reason = (req.payload.get("reason") or "")[:300]
    AdminUserNote.objects.create(user=source, author=actor, text=f"Merged into {target.email} (account {target.pk}). {reason}")
    AdminUserNote.objects.create(user=target, author=actor, text=f"Absorbed duplicate {source.email} (account {source.pk}). "
                                 f"Manual review: {manual or 'none'}.")
    record_strict(actor=actor, action="users.merge", target=f"user:{source.pk}", result="allowed", status_code=200,
                  reason=reason, before={"is_active": True},
                  after={"into": target.pk, **result, "manual_review": manual, "approval": req.pk})
    return {**result, "manual_review": manual}


approvals.register(approvals.ApprovalAction(
    key=ACTION, request_permission="users.manage", approve_permission="users.manage",
    execute=execute_merge, risk="high"))


# ── verify / unverify e-mail ──────────────────────────────────────────────────
def set_email_verified(user, verified: bool) -> tuple[bool, bool]:
    """Sets the verified flag of the user's sign-in e-mail (allauth EmailAddress). Returns (before, after)."""
    from allauth.account.models import EmailAddress

    row = EmailAddress.objects.filter(user=user, email__iexact=user.email).first()
    before = bool(row and row.verified)
    if row is None:
        row = EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=verified)
    elif row.verified != verified:
        row.verified = verified
        row.save(update_fields=["verified"])
    return before, verified
