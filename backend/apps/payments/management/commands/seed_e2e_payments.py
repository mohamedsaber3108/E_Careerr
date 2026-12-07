"""Seed the rows the payments browser e2e needs (frontend/e2e/payments-gating.spec.ts). Idempotent.

    DJANGO_SETTINGS_MODULE=config.settings.e2e python manage.py seed_e2e_payments

Refuses to run unless DEBUG is on, so it cannot touch a production database. Creates: the `checkout` switch on, 14%
VAT, one public plan with one monthly price of 114.00 EGP (VAT included), the matching package, and two staff users
for the two-person refund. The passwords are throwaway test values, printed nowhere.
"""
from __future__ import annotations

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

PLAN_SLUG = "e2e-pro"
PACKAGE_SLUG = "e2e-pro-monthly"
PRICE_MINOR = 11400  # 100.00 + 14% VAT
ADMIN_PASSWORD = "E2EAdminPass!2345"
ADMINS = ("e2e-admin-maker@example.test", "e2e-admin-checker@example.test")


class Command(BaseCommand):
    help = "Seed plan, price, VAT, the checkout switch and two staff users for the payments browser e2e (DEBUG only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_e2e_payments runs only with DEBUG on (test settings).")
        from apps.core.models import FeatureFlag
        from apps.payments.models import Package, Plan, PlanPrice, PricingSetting

        FeatureFlag.objects.update_or_create(key="checkout", defaults={"label": "checkout", "is_enabled": True})
        PricingSetting.objects.update_or_create(key="vat", defaults={"value_json": {"rate_percent": 14}})
        plan, _ = Plan.objects.update_or_create(
            slug=PLAN_SLUG,
            defaults={"name_en": "E2E Pro", "name_ar": "إي تو إي برو", "audience": "individual",
                      "is_public": True, "is_active": True})
        pkg, _ = Package.objects.update_or_create(
            slug=PACKAGE_SLUG,
            defaults={"name": "E2E Pro monthly", "price_amount": PRICE_MINOR, "interval": "month",
                      "audience": "individual", "is_active": True})
        PlanPrice.objects.update_or_create(
            plan=plan, package=pkg, interval="month",
            defaults={"amount": PRICE_MINOR, "version": 1, "is_active": True})
        User = get_user_model()
        for email in ADMINS:
            user, _ = User.objects.get_or_create(email=email, defaults={"role": "admin"})
            user.role = "admin"
            user.set_password(ADMIN_PASSWORD)
            user.save()
        self.stdout.write("seed_e2e_payments: ok")
