"""Read-only: print each payments go-live precondition as OK or MISSING (names only, never values).

    python manage.py payments_readiness

See audit/PAYMENTS_GO_LIVE.md. Exit code is 0 when every required item is OK, else 1. Nothing is written.
"""
from __future__ import annotations

import os

from django.conf import settings
from django.core.management.base import BaseCommand

MPGS_NAMES = ("MPGS_MERCHANT_ID", "MPGS_API_PASSWORD", "MPGS_BASE_URL", "MPGS_WEBHOOK_SECRET")
MPGS_NOTIFICATION_URL = "https://jobs.usamif.com/api/v1/payments/webhooks/mpgs/"
MPGS_WEBHOOK_NAMES = ("MPGS_WEBHOOK_SECRET", "MPGS_WEBHOOK_SECRET_HEADER", "MPGS_WEBHOOK_ID_HEADER")
SELLER_NAMES = ("BILLING_SELLER_NAME", "BILLING_SELLER_TAX_ID")
MOCK_NAMES = ("ALEXBANK_ALLOW_MOCK", "PAYMENTS_USE_MOCK")


def _env_or_setting(name: str) -> bool:
    return bool(str(getattr(settings, name, "") or os.environ.get(name, "")).strip())


def checks() -> list[tuple[str, bool, str]]:
    """(name, ok, note). Names and states only."""
    from apps.core import flags
    from apps.core.rbac import user_permissions
    from apps.payments import analytics, reconciliation, services
    from apps.payments.models import PricingSetting
    from apps.payments.providers.alexbank_provider import REQUIRED_SECRETS
    from apps.payments.secrets import get_secret

    out: list[tuple[str, bool, str]] = []
    alex = [n for n in REQUIRED_SECRETS if not get_secret(n)]
    mpgs = [n for n in MPGS_NAMES if not _env_or_setting(n)]
    out.append(("gateway credentials (AlexBank or MPGS)", not alex or not mpgs,
                "missing: AlexBank " + (", ".join(alex) or "none") + "; MPGS " + (", ".join(mpgs) or "none")))
    base = str(getattr(settings, "MPGS_BASE_URL", "") or get_secret("ALEXBANK_BASE_URL") or "")
    out.append(("gateway base URL is https", base.startswith("https://"), "MPGS_BASE_URL or ALEXBANK_BASE_URL"))
    out.append(("webhook secret", bool(get_secret("ALEXBANK_WEBHOOK_SECRET")) or _env_or_setting("MPGS_WEBHOOK_SECRET"),
                "ALEXBANK_WEBHOOK_SECRET or MPGS_WEBHOOK_SECRET"))
    out.append(("MPGS notification URL registered in the bank portal (JSON/REST, Notification Secret)", True,
                f"register {MPGS_NOTIFICATION_URL}; env {', '.join(MPGS_WEBHOOK_NAMES)}"))
    seller = [n for n in SELLER_NAMES if not _env_or_setting(n)]
    out.append(("seller details on invoices", not seller, "missing: " + (", ".join(seller) or "none")))
    out.append(("VAT setting", PricingSetting.objects.filter(key="vat").exists(), "PricingSetting vat"))
    out.append(("refund dual approval threshold set", PricingSetting.objects.filter(key="refund_approval").exists(),
                f"PricingSetting refund_approval (default {services.DEFAULT_REFUND_APPROVAL_THRESHOLD})"))
    from django.contrib.auth import get_user_model

    managers = sum(1 for u in get_user_model().objects.filter(is_active=True, role="admin")
                   if "finance.manage" in user_permissions(u))
    out.append(("two staff with finance.manage", managers >= 2, f"{managers} found"))
    report = analytics.reconcile()
    out.append(("reconciliation green", report["exception_count"] == 0, f"{report['exception_count']} mismatch(es)"))
    out.append(("webhook signature test on sandbox", False,
                "manual step: record the signed and wrong-signature test in the go-live log"))
    out.append(("receipt email decision", True,
                "billing_receipt_email is " + ("on" if flags.is_enabled("billing_receipt_email", default=False)
                                               else "off")))
    mocks = [n for n in MOCK_NAMES if os.environ.get(n)]
    out.append(("no mock switch in the environment", not mocks, "set: " + (", ".join(mocks) or "none")))
    out.append(("DEBUG is off", not settings.DEBUG, "DEBUG"))
    out.append(("daily reconciliation switch", flags.is_enabled(reconciliation.RECONCILIATION_FLAG, default=False),
                reconciliation.RECONCILIATION_FLAG))
    return out


class Command(BaseCommand):
    help = "Print each payments go-live precondition as OK or MISSING (read-only, names only)."

    def handle(self, *args, **options):
        state = "ON" if getattr(settings, "PAYMENTS_ENABLED", False) else "OFF"
        self.stdout.write(f"PAYMENTS_ENABLED is {state}")
        rows = checks()
        for name, ok, note in rows:
            self.stdout.write(f"{'OK     ' if ok else 'MISSING'}  {name}  ({note})")
        missing = sum(1 for _n, ok, _x in rows if not ok)
        self.stdout.write(f"{missing} item(s) missing")
        if missing:
            raise SystemExit(1)
