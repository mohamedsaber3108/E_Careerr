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


class StaffSecurityKey(models.Model):
    """An optional WebAuthn security key or passkey, a second factor next to the TOTP device (ADR 0006).

    Only the public key is stored. The credential id is unique. The sign count is checked at every sign-in.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="security_keys")
    credential_id = models.BinaryField(unique=True)
    public_key = models.BinaryField()
    sign_count = models.PositiveBigIntegerField(default=0)
    transports = models.JSONField(default=list, blank=True)
    name = models.CharField(max_length=60)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "accounts_staff_security_key"
        ordering = ["created_at"]

    def __str__(self):
        return f"security key {self.pk} of user {self.user_id}"


class BreakGlassCode(models.Model):
    """M20.3b: a one-time emergency code that lets one account skip the authenticator once, inside a short window.

    Made only by `manage.py admin_break_glass` on the server. Only a hash is stored; the code is shown once.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="break_glass_codes")
    code_hash = models.CharField(max_length=64)
    reason = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    used_ip = models.CharField(max_length=45, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "accounts_break_glass_code"
        ordering = ["-created_at"]

    def __str__(self):
        return f"break-glass {self.user_id} ({self.created_at:%Y-%m-%d %H:%M})"
