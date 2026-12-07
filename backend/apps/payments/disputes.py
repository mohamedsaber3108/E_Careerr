"""Master spec 9.4 / 9.5: disputes and chargebacks.

The payment provider stub does not report disputes (no dispute event is parsed in webhook_events.py), so a dispute
is entered by hand. `Dispute.source` already allows "webhook", so a later webhook handler can call `open_dispute`
with source="webhook" and nothing else changes.

Money effect: evidence and a won dispute change no money, so staff do them directly (audited). Marking a dispute LOST
or ACCEPTED means the gateway takes the money back, so it goes through the dual-approval action
`finance.dispute_resolve`: one person asks, a different person approves.

shortcut: approval changes the dispute status and writes the finance audit row only. Booking the lost amount in the
ledger (a compensating entry) is a separate finance decision and is not done here.
"""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.core import approvals

from .models import Dispute, FinancialAuditLog, Payment

PERM = "finance.manage"
CLOSED = (Dispute.Status.WON, Dispute.Status.LOST, Dispute.Status.ACCEPTED)
MONEY_OUTCOMES = {"lost": Dispute.Status.LOST, "accepted": Dispute.Status.ACCEPTED}


class DisputeError(ValueError):
    pass


def open_dispute(*, payment: Payment, reason: str, amount: int, gateway_reference: str = "", respond_by=None,
                 notes: str = "", actor=None, source: str = Dispute.Source.MANUAL, opened_at=None) -> Dispute:
    reason = (reason or "").strip()
    if not reason:
        raise DisputeError("A reason is required.")
    if amount is None or amount <= 0:
        raise DisputeError("The amount must be above zero.")
    if amount > payment.amount:
        raise DisputeError("The amount is more than the payment.")
    gw = (gateway_reference or "").strip()
    if gw and Dispute.objects.filter(gateway_reference=gw).exists():
        raise DisputeError("A dispute with this gateway reference already exists.")
    with transaction.atomic():
        d = Dispute.objects.create(payment=payment, reason=reason[:200], amount=amount, currency=payment.currency,
                                   gateway_reference=gw[:200], respond_by=respond_by, evidence_notes=notes.strip(),
                                   created_by=actor, source=source, opened_at=opened_at or timezone.now())
        FinancialAuditLog.objects.create(actor=actor, action="dispute.opened", entity_type="Dispute",
                                         entity_ref=d.reference, after={"amount": amount, "payment": payment.reference})
    return d


def _guard_open(d: Dispute):
    if d.status in CLOSED:
        raise DisputeError("This dispute is already closed.")


def send_evidence(d: Dispute, notes: str, actor=None) -> Dispute:
    notes = (notes or "").strip()
    if not notes:
        raise DisputeError("Evidence notes are required.")
    with transaction.atomic():
        d = Dispute.objects.select_for_update().get(pk=d.pk)
        _guard_open(d)
        stamp = timezone.now().strftime("%Y-%m-%d %H:%M")
        d.evidence_notes = (d.evidence_notes + "\n" if d.evidence_notes else "") + f"[{stamp}] {notes}"
        d.status = Dispute.Status.EVIDENCE_SENT
        d.save(update_fields=["evidence_notes", "status", "updated_at"])
        FinancialAuditLog.objects.create(actor=actor, action="dispute.evidence", entity_type="Dispute",
                                         entity_ref=d.reference)
    return d


def mark_won(d: Dispute, actor=None) -> Dispute:
    with transaction.atomic():
        d = Dispute.objects.select_for_update().get(pk=d.pk)
        _guard_open(d)
        d.status, d.resolved_at = Dispute.Status.WON, timezone.now()
        d.save(update_fields=["status", "resolved_at", "updated_at"])
        FinancialAuditLog.objects.create(actor=actor, action="dispute.won", entity_type="Dispute",
                                         entity_ref=d.reference)
    return d


def request_money_outcome(*, request, d: Dispute, outcome: str, note: str):
    """Ask for LOST or ACCEPTED. Creates the approval request; nothing changes until a second person approves."""
    if outcome not in MONEY_OUTCOMES:
        raise DisputeError("Unknown outcome.")
    _guard_open(d)
    if not (note or "").strip():
        raise DisputeError("A reason is required.")
    return approvals.create_request(
        user=request.user, action="finance.dispute_resolve",
        payload={"dispute": d.reference, "outcome": outcome, "note": note.strip()[:300]},
        summary=f"Dispute {d.reference}: mark as {outcome} ({d.amount} {d.currency}). {note.strip()[:100]}",
        request=request)


def _execute(req) -> dict:
    p = req.payload or {}
    with transaction.atomic():
        d = Dispute.objects.select_for_update().filter(reference=p.get("dispute")).first()
        status = MONEY_OUTCOMES.get(p.get("outcome"))
        if d is None or status is None:
            raise DisputeError("The dispute or outcome is not valid any more.")
        _guard_open(d)
        d.status, d.resolved_at = status, timezone.now()
        d.save(update_fields=["status", "resolved_at", "updated_at"])
        FinancialAuditLog.objects.create(actor=req.decided_by, action=f"dispute.{p['outcome']}",
                                         entity_type="Dispute", entity_ref=d.reference,
                                         context={"approval": req.pk, "note": p.get("note", "")})
    return {"dispute": d.reference, "status": d.status}


approvals.register(approvals.ApprovalAction(
    key="finance.dispute_resolve", request_permission=PERM, approve_permission=PERM, execute=_execute, risk="high"))
