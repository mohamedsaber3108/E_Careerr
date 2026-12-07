"""Master spec 9.5: failed-renewal follow-up (dunning).

A subscription that missed its renewal is PAST_DUE (reconciliation.process_grace sets that). While the core flag
`dunning` is ON (default OFF) and PAYMENTS_ENABLED is true, `run` schedules one step per configured day after the
period end and mails the owner at each step. The schedule is the admin-editable PricingSetting `dunning`
{"days": [1, 3, 5]}.

shortcut: a step is a reminder to update the payment, not an automatic card charge. Retrying a charge needs a
saved payment method from the gateway, which does not exist while payments are stubbed. Add the charge call at the
marked place in `_send_step` when the gateway vault is live.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from .models import DunningAttempt, FinancialAuditLog, PricingSetting, Subscription
from .reconciliation import _on, _recipients

log = logging.getLogger(__name__)

FLAG = "dunning"
DEFAULT_DAYS = (1, 3, 5)
MAX_STEPS = 10


def schedule_days() -> tuple[int, ...]:
    row = PricingSetting.objects.filter(key="dunning").first()
    raw = (row.value_json or {}).get("days") if row and isinstance(row.value_json, dict) else None
    try:
        days = tuple(sorted({int(d) for d in raw if int(d) >= 0}))[:MAX_STEPS] if raw else ()
    except (TypeError, ValueError):
        days = ()
    return days or DEFAULT_DAYS


def _send_step(att: DunningAttempt) -> bool:
    from apps.emails.service import EmailService

    sub = att.subscription
    text = (f"We could not renew your {sub.plan.name_en} plan. Please update your payment from the billing page "
            "to keep your access.")
    delivered = False
    for email in _recipients(sub):
        try:
            ok, _ = EmailService().send_email(to_email=email, subject="Please update your payment",
                                              html_content=f"<p>{text}</p>", text_content=text,
                                              template_type="dunning", tracking_enabled=False)
        except Exception:  # noqa: BLE001
            log.exception("dunning mail failed for subscription %s", sub.pk)
            ok = False
        delivered = delivered or bool(ok)
    # A charge retry would go here (see the module note).
    return delivered


def run(now=None) -> dict | None:
    """Daily. None when the switch is off. Otherwise {"scheduled": n, "sent": n, "failed": n, "resolved": n}."""
    if not _on(FLAG):
        return None
    now = now or timezone.now()
    out = {"scheduled": 0, "sent": 0, "failed": 0, "resolved": 0}
    past_due = (Subscription.objects.filter(status=Subscription.Status.PAST_DUE, current_period_end__isnull=False)
                .select_related("plan"))
    for sub in past_due:
        for step, day in enumerate(schedule_days(), start=1):
            _, made = DunningAttempt.objects.get_or_create(
                subscription=sub, step=step, defaults={"due_at": sub.current_period_end + timedelta(days=day)})
            out["scheduled"] += int(made)
    out["resolved"] = (DunningAttempt.objects.filter(state=DunningAttempt.State.SCHEDULED)
                       .exclude(subscription__status=Subscription.Status.PAST_DUE)
                       .update(state=DunningAttempt.State.RESOLVED, note="Subscription is no longer past due"))
    due = (DunningAttempt.objects.filter(state=DunningAttempt.State.SCHEDULED, due_at__lte=now)
           .select_related("subscription__plan"))
    for att in due:
        ok = _send_step(att)
        att.state = DunningAttempt.State.SENT if ok else DunningAttempt.State.FAILED
        att.sent_at = now if ok else None
        att.note = "Reminder mailed" if ok else "No mail could be sent"
        att.save(update_fields=["state", "sent_at", "note", "updated_at"])
        FinancialAuditLog.objects.create(action="dunning.step", entity_type="Subscription",
                                         entity_ref=str(att.subscription_id), context={"step": att.step, "ok": ok})
        out["sent" if ok else "failed"] += 1
    return out
