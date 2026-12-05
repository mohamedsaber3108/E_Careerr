"""Spec 01 task 2.1: TOTP multi-factor sign-in for staff."""
from django.conf import settings
from django.db import models
from encrypted_model_fields.fields import EncryptedTextField


class StaffMFA(models.Model):
    """One TOTP device per staff user. The secret is encrypted at rest and never returned after enrolment."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="staff_mfa")
    secret = EncryptedTextField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    # Last accepted 30-second step: a code can be used once (replay protection).
    last_step = models.BigIntegerField(default=0)
    # sha256 hashes of single-use recovery codes.
    backup_code_hashes = models.JSONField(default=list, blank=True)
    # Step-up: sensitive admin actions need a code entered within this window.
    stepup_until = models.DateTimeField(null=True, blank=True)
    # Brute-force guard (apps/accounts/mfa.py verify_code): 5 wrong codes in 10 minutes lock the device for 15.
    failed_count = models.PositiveSmallIntegerField(default=0)
    window_started_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_staff_mfa"

    @property
    def confirmed(self) -> bool:
        return self.confirmed_at is not None

    def __str__(self):
        return f"MFA {self.user_id} ({'on' if self.confirmed else 'pending'})"
