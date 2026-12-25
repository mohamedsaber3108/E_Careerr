"""Spec 07 task 7: scheduled jobs for promotions."""
from celery import shared_task
from apps.core.task_locks import single_instance


@shared_task(name="apps.payments.tasks.expire_trials")
@single_instance("payments.expire_trials", ttl=1800)
def expire_trials() -> int:
    """Mark trials past their end as expired. Customers are already back on their old plan by then."""
    from . import promotions

    return promotions.expire_trials()


@shared_task(name="apps.payments.tasks.send_renewal_reminders")
def send_renewal_reminders() -> int:
    """Mail owners of subscriptions that renew soon. No-op unless PAYMENTS_ENABLED and billing_renewal_reminders."""
    from . import reconciliation

    return reconciliation.send_renewal_reminders()


@shared_task(name="apps.payments.tasks.reconcile_daily")
def reconcile_daily() -> dict | None:
    """Daily orders / payments / ledger / gateway check; a mismatch raises one critical admin alert.

    No-op unless PAYMENTS_ENABLED and billing_reconciliation are on.
    """
    from . import reconciliation

    return reconciliation.run_daily()


@shared_task(name="apps.payments.tasks.process_renewal_grace")
@single_instance("payments.process_renewal_grace", ttl=1800)
def process_renewal_grace() -> dict | None:
    """Daily: unrenewed subscriptions get the grace period, then fall back to the free plan.

    No-op unless PAYMENTS_ENABLED and billing_renewal_grace are on.
    """
    from . import reconciliation

    return reconciliation.process_grace()


@shared_task(name="apps.payments.tasks.run_dunning")
@single_instance("payments.run_dunning", ttl=1800)
def run_dunning() -> dict | None:
    """Daily: schedule and send reminders for past-due subscriptions. No-op unless PAYMENTS_ENABLED and dunning are on."""
    from . import dunning

    return dunning.run()


@shared_task(name="apps.payments.tasks.give_rollover_credits")
@single_instance("payments.give_rollover_credits", ttl=1800)
def give_rollover_credits() -> int:
    """Daily, once per person and month: carry unused plan credits over. No-op while `credits_rollover` is off."""
    from . import rollover

    return rollover.run()
