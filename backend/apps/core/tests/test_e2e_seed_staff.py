"""seed_e2e / seed_e2e_payments: the staff accounts the browser specs sign in with (DEBUG-only seeds)."""
import pytest
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffMFA


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_seed_e2e_staff_not_enrolled_and_admin_stays_unenrolled():
    call_command("seed_e2e")
    from django.contrib.auth import get_user_model

    U = get_user_model()
    staff = U.objects.get(email="e2e-staff@example.test")
    assert staff.is_staff and staff.check_password("E2ETestPass!2345")
    assert not StaffMFA.objects.filter(user=staff).exists()
    assert not StaffMFA.objects.filter(user__email="e2e-admin@example.test").exists()
    call_command("seed_e2e")  # idempotent


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_seed_e2e_staff_enrolled_from_env(monkeypatch):
    monkeypatch.setenv("E2E_STAFF_TOTP_SECRET", "JBSWY3DPEHPK3PXP")
    call_command("seed_e2e")
    d = StaffMFA.objects.get(user__email="e2e-staff@example.test")
    assert d.confirmed and d.secret == "JBSWY3DPEHPK3PXP"


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_seed_e2e_payments_devices_verify_and_step_up():
    from apps.payments.management.commands.seed_e2e_payments import ADMINS, RECOVERY_CODES, TOTP_SECRETS

    call_command("seed_e2e_payments")
    for email in ADMINS:
        d = StaffMFA.objects.get(user__email=email)
        assert d.confirmed
        assert mfa.verify_code(d, mfa.totp_at(TOTP_SECRETS[email], mfa.current_step())).ok
        assert mfa.verify_code(d, RECOVERY_CODES[email][0]).ok  # the step-up code the spec uses
        d.refresh_from_db()
        mfa.open_step_up(d)
        assert d.stepup_until > timezone.now()
