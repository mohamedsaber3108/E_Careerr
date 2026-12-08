"""Master spec 9.5: failed-renewal follow-up (dunning).

A subscription that missed its renewal is PAST_DUE (reconciliation.process_grace sets that). While the core flag
`dunning` is ON (default OFF) and PAYMENTS_ENABLED is true, `run` schedules one step per configured day after the
period end and mails the owner at each step. The schedule is the admin-editable PricingSetting `dunning`
{"days": [1, 3, 5]}.

Card retry (card_retry.py): a step first tries the owner's saved gateway token, once per step, only while
PAYMENTS_ENABLED and the switch are both on. A verified charge renews through the normal paid path and the step is
resolved without a mail; a failed or missing charge falls back to the reminder mail and the next scheduled step.
With PAYMENTS_ENABLED off nothing is charged or mailed and one audit row "dunning.charge_skipped_payments_off" is kept.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.core import flags

from . import card_retry
from .models import DunningAttempt, FinancialAuditLog, PricingSetting, Subscription
from .reconciliation import _recipients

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
    return delivered


def run(now=None) -> dict | None:
    """Daily. None when the switch is off. Otherwise {"scheduled": n, "sent": n, "failed": n, "resolved": n}."""
    if not flags.is_enabled(FLAG, default=False):
        return None
    now = now or timezone.now()
    if not getattr(settings, "PAYMENTS_ENABLED", False):
        if Subscription.objects.filter(status=Subscription.Status.PAST_DUE).exists():
            FinancialAuditLog.objects.create(action="dunning.charge_skipped_payments_off", entity_type="Subscription",
                                             entity_ref="", context={"reason": "PAYMENTS_ENABLED is off"})
        return None
    out = {"scheduled": 0, "sent": 0, "failed": 0, "resolved": 0, "charged": 0, "charge_failed": 0}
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
        charge = card_retry.charge_attempt(att, now)
        if charge == card_retry.SUCCEEDED:
            att.state, att.note = DunningAttempt.State.RESOLVED, "Renewed by charging the saved card"
            att.save(update_fields=["state", "note", "updated_at"])
            out["charged"] += 1
            continue
        out["charge_failed"] += int(bool(charge))
        ok = _send_step(att)
        att.state = DunningAttempt.State.SENT if ok else DunningAttempt.State.FAILED
        att.sent_at = now if ok else None
        att.note = "Reminder mailed" if ok else "No mail could be sent"
        if charge:
            att.note = f"{att.note}; card charge {charge}"[:300]
        att.save(update_fields=["state", "sent_at", "note", "updated_at"])
        FinancialAuditLog.objects.create(action="dunning.step", entity_type="Subscription",
                                         entity_ref=str(att.subscription_id), context={"step": att.step, "ok": ok})
        out["sent" if ok else "failed"] += 1
    return out
