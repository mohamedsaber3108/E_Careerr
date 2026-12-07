"""
P09 (spec 07 task 10 and task 9): the scheduled money checks on the MPGS path.

  run_daily()               internal check (orders, payments, ledger) plus a check of recent gateway payments
                            against the gateway's own record; any mismatch raises ONE critical admin alert.
  send_renewal_reminders()  mail the owner of a subscription that ends soon and will renew.

Both do nothing unless PAYMENTS_ENABLED is true and their own switch (core flag, default off) is on:
  billing_reconciliation, billing_renewal_reminders.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.core import flags
from apps.core.admin_notifications import raise_notification

from . import analytics
from .models import FinancialAuditLog, Payment, PricingSetting, Subscription

log = logging.getLogger(__name__)

RECONCILIATION_FLAG = "billing_reconciliation"
REMINDER_FLAG = "billing_renewal_reminders"
GATEWAY_PROVIDER = "alexbank"  # the MPGS gateway is recorded under this provider name
GATEWAY_WINDOW_DAYS = 3
GATEWAY_MAX_CHECKS = 200
DEFAULT_REMINDER_DAYS = (7, 1)


def _on(flag: str) -> bool:
    return bool(getattr(settings, "PAYMENTS_ENABLED", False)) and flags.is_enabled(flag, default=False)


def gateway_exceptions(now=None) -> list[dict]:
    """Recent MPGS payments we marked paid, compared with what the gateway itself holds for the order."""
    from .mpgs_confirm import _minor
    from .providers import ProviderError
    from .providers.mpgs_operations import retrieve_order

    now = now or timezone.now()
    payments = (Payment.objects.filter(provider=GATEWAY_PROVIDER, status=Payment.Status.SUCCEEDED,
                                       updated_at__gte=now - timedelta(days=GATEWAY_WINDOW_DAYS))
                .select_related("order").order_by("-updated_at")[:GATEWAY_MAX_CHECKS])
    out: list[dict] = []
    for p in payments:
        try:
            gw = retrieve_order(p.order.reference)
        except ProviderError as e:
            out.append({"type": "gateway_unreachable", "order": p.order.reference,
                        "detail": f"Gateway lookup failed: {type(e).__name__}"})
            continue
        if gw.result != "SUCCESS" or gw.status != "CAPTURED":
            out.append({"type": "gateway_not_captured", "order": p.order.reference,
                        "detail": f"We hold a succeeded payment; gateway says {gw.result}/{gw.status}"})
        elif _minor(gw.total_captured_amount) != p.amount or gw.currency != p.currency:
            out.append({"type": "gateway_amount_mismatch", "order": p.order.reference,
                        "detail": "Gateway captured amount or currency differs from the payment"})
    return out


def run_daily(now=None) -> dict | None:
    """Run the checks and raise a critical alert on any mismatch. None when switched off."""
    if not _on(RECONCILIATION_FLAG):
        return None
    report = analytics.reconcile()
    gateway = gateway_exceptions(now)
    exceptions = list(report["exceptions"]) + gateway
    result = {"matched": report["matched"], "exception_count": report["exception_count"] + len(gateway),
              "gateway_exceptions": len(gateway), "exceptions": exceptions[:200]}
    FinancialAuditLog.objects.create(
        action="reconciliation.daily", entity_type="Reconciliation",
        entity_ref=(now or timezone.now()).date().isoformat(),
        after={"matched": result["matched"], "exceptions": result["exception_count"]})
    if result["exception_count"]:
        kinds = sorted({e["type"] for e in exceptions})
        raise_notification(
            category="payments", severity="critical",
            title=f"Daily reconciliation found {result['exception_count']} mismatch(es)",
            body="Types: " + ", ".join(kinds) + ". Open the transaction center, reconciliation view.",
            dedupe_key="payments:reconciliation:mismatch", entity_ref="reconciliation:daily")
    return result


def reminder_days() -> tuple[int, ...]:
    row = PricingSetting.objects.filter(key="billing_reminders").first()
    raw = (row.value_json or {}).get("days_before") if row else None
    try:
        days = tuple(sorted({int(d) for d in raw if int(d) > 0}, reverse=True)) if raw else ()
    except (TypeError, ValueError):
        days = ()
    return days or DEFAULT_REMINDER_DAYS


def _recipients(sub: Subscription) -> list[str]:
    from django.contrib.auth import get_user_model

    User = get_user_model()
    if sub.subject_type == "user":
        qs = User.objects.filter(pk=sub.subject_id)
    else:
        from apps.employers.models import EmployerTeamMember

        ids = EmployerTeamMember.objects.filter(company_id=sub.subject_id, role__in=("owner", "admin"),
                                                is_active=True).values_list("user_id", flat=True)
        qs = User.objects.filter(pk__in=list(ids))
    return [e for e in qs.values_list("email", flat=True) if e]


def send_renewal_reminders(now=None) -> int:
    """One email per (subscription, reminder day). Returns how many mails went out."""
    if not _on(REMINDER_FLAG):
        return 0
    from apps.emails.service import EmailService

    now = now or timezone.now()
    sent = 0
    subs = (Subscription.objects.filter(status=Subscription.Status.ACTIVE, cancel_at_period_end=False,
                                        current_period_end__isnull=False, current_period_end__gt=now)
            .select_related("plan"))
    for sub in subs:
        left = (sub.current_period_end - now).days + 1  # whole days left, counting today
        day = next((d for d in reminder_days() if left == d), None)
        if day is None:
            continue
        marker = f"{sub.pk}:{day}"
        if FinancialAuditLog.objects.filter(action="renewal.reminder", entity_ref=marker).exists():
            continue
        subject = f"Your {sub.plan.name_en} plan renews in {day} day{'s' if day != 1 else ''}"
        text = (f"Your {sub.plan.name_en} plan renews on {sub.current_period_end:%Y-%m-%d}. "
                "You can change or cancel it from your billing page before then.")
        html = f"<p>{text}</p>"
        delivered = False
        for email in _recipients(sub):
            try:
                ok, _ = EmailService().send_email(to_email=email, subject=subject, html_content=html,
                                                  text_content=text, template_type="renewal_reminder",
                                                  tracking_enabled=False)
            except Exception:  # noqa: BLE001
                log.exception("renewal reminder failed for subscription %s", sub.pk)
                ok = False
            delivered = delivered or bool(ok)
        if delivered:
            FinancialAuditLog.objects.create(
                action="renewal.reminder", entity_type="Subscription", entity_ref=marker,
                context={"days_before": day, "plan": sub.plan.slug})
            sent += 1
    return sent


# ── Renewal grace and downgrade ──────────────────────────────────────────────

GRACE_FLAG = "billing_renewal_grace"
DEFAULT_GRACE_DAYS = 3


def grace_days() -> int:
    """Admin-editable PricingSetting `billing_grace` {"days": n}; default 3."""
    row = PricingSetting.objects.filter(key="billing_grace").first()
    try:
        days = int((row.value_json or {}).get("days")) if row else DEFAULT_GRACE_DAYS
    except (TypeError, ValueError):
        days = DEFAULT_GRACE_DAYS
    return days if days >= 0 else DEFAULT_GRACE_DAYS


def _enter_grace(sub: Subscription, days: int) -> None:
    """Period ended without a paid renewal: keep access for `days` more through a PLAN grant (the entitlement
    engine already honours it), mark the subscription past due, and tell the owner once."""
    from .models import Grant
    from .services import GRACE_GRANT_REASON

    until = sub.current_period_end + timedelta(days=days)
    sub.status = Subscription.Status.PAST_DUE
    sub.save(update_fields=["status", "updated_at"])
    if days > 0:
        # A grace grant left from an earlier period must not be reused with its old end date.
        Grant.objects.filter(target_type=sub.subject_type, target_id=sub.subject_id, reason=GRACE_GRANT_REASON,
                             revoked_at__isnull=True).exclude(expires_at=until).update(revoked_at=timezone.now())
        Grant.objects.get_or_create(
            target_type=sub.subject_type, target_id=sub.subject_id, kind=Grant.Kind.PLAN, plan=sub.plan,
            reason=GRACE_GRANT_REASON, revoked_at=None, defaults={"expires_at": until})
    marker = f"{sub.pk}:grace:{sub.current_period_end.isoformat()}"  # one notice per period, not per subscription
    if FinancialAuditLog.objects.filter(action="renewal.grace_notice", entity_ref=marker).exists():
        return
    from apps.emails.service import EmailService

    text = (f"We could not renew your {sub.plan.name_en} plan. Your access continues until {until:%Y-%m-%d}. "
            "Update your payment from the billing page to keep it.")
    for email in _recipients(sub):
        try:
            EmailService().send_email(to_email=email, subject="Your plan could not be renewed",
                                      html_content=f"<p>{text}</p>", text_content=text,
                                      template_type="renewal_grace", tracking_enabled=False)
        except Exception:  # noqa: BLE001
            log.exception("grace notice failed for subscription %s", sub.pk)
    FinancialAuditLog.objects.create(action="renewal.grace_notice", entity_type="Subscription", entity_ref=marker,
                                     context={"grace_until": until.isoformat(), "plan": sub.plan.slug})


def _expire(sub: Subscription) -> None:
    from .models import Grant
    from .services import GRACE_GRANT_REASON

    sub.status = Subscription.Status.EXPIRED
    sub.save(update_fields=["status", "updated_at"])
    Grant.objects.filter(target_type=sub.subject_type, target_id=sub.subject_id, reason=GRACE_GRANT_REASON,
                         revoked_at__isnull=True).update(revoked_at=timezone.now())
    FinancialAuditLog.objects.create(action="subscription.downgraded", entity_type="Subscription",
                                     entity_ref=str(sub.pk), context={"plan": sub.plan.slug})


def process_grace(now=None) -> dict | None:
    """Daily. Ended and not renewed: active -> past due with grace; past due and grace over -> expired (the
    subject falls back to the free plan); cancel-at-period-end -> expired at the period end. None when off."""
    if not _on(GRACE_FLAG):
        return None
    now = now or timezone.now()
    days = grace_days()
    out = {"grace_started": 0, "expired": 0}
    ended = Subscription.objects.filter(current_period_end__isnull=False, current_period_end__lte=now,
                                        status__in=[Subscription.Status.TRIAL, Subscription.Status.ACTIVE,
                                                    Subscription.Status.PAST_DUE]
                                        ).select_related("plan")
    for sub in ended:
        # A trial that ended is over: nothing was paid, so there is no grace period for it.
        if sub.status == Subscription.Status.TRIAL or sub.cancel_at_period_end \
                or sub.current_period_end + timedelta(days=days) <= now:
            _expire(sub)
            out["expired"] += 1
        elif sub.status == Subscription.Status.ACTIVE:
            _enter_grace(sub, days)
            out["grace_started"] += 1
    return out
