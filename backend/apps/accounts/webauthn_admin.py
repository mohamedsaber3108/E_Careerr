"""WebAuthn security keys and passkeys as an optional second factor for staff in the Django admin (ADR 0006).

The protocol work (challenge, origin, RP id, signature, attestation, sign counter) is done by the `webauthn`
package (py_webauthn, BSD-3). This module holds the settings, the challenge store, the audit rows and the database
rows. Credential material (credential id, public key, attestation, signatures) is never logged or audited.
The four functions `lib_*` are the only places that touch the package, so tests can replace them.
"""
from __future__ import annotations

import base64
import json
import time

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts import mfa
from apps.accounts.models_mfa import StaffSecurityKey
from apps.core.audit import record

CHALLENGE_SESSION_KEY = "admin_webauthn_challenge"
CHALLENGE_MAX_AGE = 300
MAX_KEYS = 5
NAME_MAX = 60


class WebAuthnError(Exception):
    """A refused ceremony. The message is a short code, safe to audit; it never holds credential material."""


# ── settings ─────────────────────────────────────────────────────────────────
def rp_id(request) -> str:
    """ADMIN_WEBAUTHN_RP_ID, else the host name of this request (the host header is checked by ALLOWED_HOSTS)."""
    return (getattr(settings, "ADMIN_WEBAUTHN_RP_ID", "") or request.get_host().split(":")[0]).strip().lower()


def expected_origin(request) -> str:
    """ADMIN_WEBAUTHN_ORIGIN, else scheme and host of this request."""
    configured = (getattr(settings, "ADMIN_WEBAUTHN_ORIGIN", "") or "").strip().rstrip("/")
    if configured:
        return configured
    return f"{'https' if request.is_secure() else 'http'}://{request.get_host()}"


def rp_name() -> str:
    return getattr(settings, "MFA_ISSUER", "E-Career")


# ── the package (lazy import: the sign-in page works without it until a key is used) ──
def lib_registration_options(*, rp, user, exclude_ids: list[bytes]) -> tuple[dict, bytes]:
    """(options as a JSON dict for navigator.credentials.create, challenge bytes)."""
    from webauthn import generate_registration_options
    from webauthn.helpers import options_to_json_dict
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                          UserVerificationRequirement)

    opts = generate_registration_options(
        rp_id=rp, rp_name=rp_name(), user_id=str(user.pk).encode(), user_name=user.email,
        user_display_name=user.email,
        exclude_credentials=[PublicKeyCredentialDescriptor(id=i) for i in exclude_ids],
        authenticator_selection=AuthenticatorSelectionCriteria(
            user_verification=UserVerificationRequirement.PREFERRED))
    return options_to_json_dict(opts), opts.challenge


def lib_verify_registration(*, credential: dict, challenge: bytes, rp: str, origin: str) -> dict:
    """{"credential_id", "public_key", "sign_count"} or raises. The package checks origin, RP id and challenge."""
    from webauthn import verify_registration_response

    v = verify_registration_response(credential=credential, expected_challenge=challenge,
                                     expected_rp_id=rp, expected_origin=origin)
    return {"credential_id": v.credential_id, "public_key": v.credential_public_key, "sign_count": v.sign_count}


def lib_authentication_options(*, rp, credential_ids: list[bytes]) -> tuple[dict, bytes]:
    from webauthn import generate_authentication_options
    from webauthn.helpers import options_to_json_dict
    from webauthn.helpers.structs import PublicKeyCredentialDescriptor, UserVerificationRequirement

    opts = generate_authentication_options(
        rp_id=rp, allow_credentials=[PublicKeyCredentialDescriptor(id=i) for i in credential_ids],
        user_verification=UserVerificationRequirement.PREFERRED)
    return options_to_json_dict(opts), opts.challenge


def lib_verify_authentication(*, credential: dict, challenge: bytes, rp: str, origin: str, public_key: bytes,
                              sign_count: int) -> int:
    """The new sign count, or raises."""
    from webauthn import verify_authentication_response

    v = verify_authentication_response(credential=credential, expected_challenge=challenge, expected_rp_id=rp,
                                       expected_origin=origin, credential_public_key=public_key,
                                       credential_current_sign_count=sign_count)
    return v.new_sign_count


# ── challenge store (server session, single use, 5 minutes) ──────────────────
def _store_challenge(request, purpose: str, challenge: bytes) -> None:
    request.session[CHALLENGE_SESSION_KEY] = {"p": purpose, "c": challenge.hex(), "u": request.user.pk and str(request.user.pk),
                                              "at": time.time()}


def _take_challenge(request, purpose: str) -> bytes:
    data = request.session.pop(CHALLENGE_SESSION_KEY, None)
    if (not data or data.get("p") != purpose or data.get("u") != str(request.user.pk)
            or time.time() - data.get("at", 0) > CHALLENGE_MAX_AGE):
        raise WebAuthnError("no_challenge")
    return bytes.fromhex(data["c"])


def _parse(body) -> dict:
    try:
        data = json.loads(body) if isinstance(body, (bytes, str)) else body
    except ValueError:
        raise WebAuthnError("bad_json")
    if not isinstance(data, dict):
        raise WebAuthnError("bad_json")
    return data


# ── keys ─────────────────────────────────────────────────────────────────────
def keys_of(user):
    return StaffSecurityKey.objects.filter(user_id=user.pk).order_by("created_at")


def has_keys(user) -> bool:
    return keys_of(user).exists()


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())[:NAME_MAX]
    if not name:
        raise WebAuthnError("name_required")
    return name


# ── enrolment ────────────────────────────────────────────────────────────────
def begin_registration(request) -> dict:
    user = request.user
    if not mfa.has_confirmed_device(user):
        raise WebAuthnError("totp_first")
    existing = list(keys_of(user).values_list("credential_id", flat=True))
    if len(existing) >= MAX_KEYS:
        raise WebAuthnError("too_many_keys")
    options, challenge = lib_registration_options(rp=rp_id(request), user=user,
                                                  exclude_ids=[bytes(i) for i in existing])
    _store_challenge(request, "register", challenge)
    return options


def finish_registration(request, body) -> StaffSecurityKey:
    user = request.user
    data = _parse(body)
    name = clean_name(str(data.get("name") or ""))
    credential = data.get("credential")
    if not isinstance(credential, dict):
        raise WebAuthnError("bad_json")
    challenge = _take_challenge(request, "register")
    try:
        verified = lib_verify_registration(credential=credential, challenge=challenge, rp=rp_id(request),
                                           origin=expected_origin(request))
    except Exception as exc:  # the package raises its own error types; the text may hold values, so only the type is kept
        record(request=request, actor=user, action="mfa.webauthn_enrol", target=f"user:{user.pk}", result="denied",
               reason=f"verification failed ({type(exc).__name__})")
        raise WebAuthnError("verify_failed")
    transports = (credential.get("response") or {}).get("transports")
    transports = [str(t)[:20] for t in transports][:8] if isinstance(transports, list) else []
    with transaction.atomic():
        if keys_of(user).count() >= MAX_KEYS:
            raise WebAuthnError("too_many_keys")
        if StaffSecurityKey.objects.filter(credential_id=verified["credential_id"]).exists():
            raise WebAuthnError("already_registered")
        key = StaffSecurityKey.objects.create(
            user=user, credential_id=verified["credential_id"], public_key=verified["public_key"],
            sign_count=int(verified["sign_count"] or 0), transports=transports, name=name)
    record(request=request, actor=user, action="mfa.webauthn_enrol", target=f"user:{user.pk}", result="allowed",
           reason=f"security key added (key {key.pk}, name: {name})")
    mfa._notify_user(user, "A security key was added to your account",
                     "A security key or passkey was added to your two-step sign-in. If this was not you, "
                     "ask a Super Admin to remove it and change your password now.")
    return key


# ── sign-in ──────────────────────────────────────────────────────────────────
def begin_login(request) -> dict:
    user = request.user
    ids = [bytes(i) for i in keys_of(user).values_list("credential_id", flat=True)]
    if not ids:
        raise WebAuthnError("no_keys")
    options, challenge = lib_authentication_options(rp=rp_id(request), credential_ids=ids)
    _store_challenge(request, "login", challenge)
    return options


def _deny_login(request, user, why: str):
    record(request=request, actor=user, action="mfa.webauthn_login", target=f"user:{user.pk}", result="denied",
           reason=why)
    raise WebAuthnError(why)


def finish_login(request, body) -> None:
    """Verify the assertion for one of the user's own keys. On success the session is marked like a TOTP pass."""
    user = request.user
    data = _parse(body)
    challenge = _take_challenge(request, "login")
    try:
        raw = str(data.get("rawId") or data.get("id") or "")
        cred_id = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except Exception:
        _deny_login(request, user, "bad_credential_id")
    failure = None  # set inside the transaction, audited after it (a rollback would take the row with it)
    with transaction.atomic():
        key = StaffSecurityKey.objects.select_for_update().filter(user_id=user.pk, credential_id=cred_id).first()
        if key is None:
            failure = "unknown_key"
        else:
            try:
                new_count = int(lib_verify_authentication(
                    credential=data, challenge=challenge, rp=rp_id(request), origin=expected_origin(request),
                    public_key=bytes(key.public_key), sign_count=key.sign_count) or 0)
            except Exception as exc:
                failure = f"verification failed ({type(exc).__name__})"
            else:
                # Replay or cloned key: a counter that does not go up. Keys that always answer 0 stay valid.
                if (new_count or key.sign_count) and new_count <= key.sign_count:
                    failure = "counter_not_increased"
                else:
                    key.sign_count = new_count
                    key.last_used_at = timezone.now()
                    key.save(update_fields=["sign_count", "last_used_at"])
    if failure:
        _deny_login(request, user, failure)
    mfa.mark_django_session(request, user)
    record(request=request, actor=user, action="mfa.webauthn_login", target=f"user:{user.pk}", result="allowed",
           reason=f"security key accepted (key {key.pk})")


# ── removal ──────────────────────────────────────────────────────────────────
def remove_own(request, key_id) -> bool:
    user = request.user
    deleted = StaffSecurityKey.objects.filter(pk=key_id, user_id=user.pk).first()
    if deleted is None:
        return False
    name = deleted.name
    deleted.delete()
    record(request=request, actor=user, action="mfa.webauthn_remove", target=f"user:{user.pk}", result="allowed",
           reason=f"own security key removed (name: {name})")
    mfa._notify_user(user, "A security key was removed from your account",
                     "A security key was removed from your two-step sign-in. If this was not you, "
                     "tell your administrator and change your password now.")
    return True


def remove_by_super_admin(request, key_id, reason: str) -> bool:
    """A Super Admin removes a staff member's key. The reason is required and goes to the audit row."""
    reason = " ".join((reason or "").split())[:300]
    if not reason:
        raise WebAuthnError("reason_required")
    key = StaffSecurityKey.objects.select_related("user").filter(pk=key_id).first()
    if key is None:
        return False
    owner, name = key.user, key.name
    key.delete()
    record(request=request, actor=request.user, action="mfa.webauthn_remove", target=f"user:{owner.pk}",
           result="allowed", reason=f"removed by a Super Admin (name: {name}). Reason: {reason}"[:500])
    mfa._notify_user(owner, "A security key was removed from your account",
                     "A Super Admin removed a security key from your two-step sign-in. "
                     "You can still sign in with your authenticator code.")
    return True

