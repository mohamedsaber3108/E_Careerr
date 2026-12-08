"""Admin pages for security keys: list and add your own keys, remove them, and (Super Admin) remove a staff key.

Served at /admin/security-keys/ inside admin_view (sign-in and two-step already passed). The sign-in side
(options and verify while the two-step page is open) lives in mfa_admin_pages.py and calls webauthn_admin.
"""
from __future__ import annotations

from django.contrib import admin, messages
from django.http import HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import mfa, webauthn_admin
from apps.accounts.models_mfa import StaffSecurityKey
from apps.core import rbac
from apps.core.admin_upgrade import register_admin_view, register_page

ERRORS = {
    "totp_first": "Set up the authenticator app first.",
    "too_many_keys": "You already have the maximum number of security keys.",
    "name_required": "Give the key a name.",
    "already_registered": "This key is already registered.",
    "verify_failed": "The key could not be verified. Try again.",
    "no_challenge": "The request expired. Try again.",
    "bad_json": "The request was not understood.",
    "reason_required": "A reason is required.",
    "no_keys": "No security key is registered.",
}


def error_text(code: str) -> str:
    return _(ERRORS.get(code, "The key could not be verified. Try again."))


def json_error(exc: webauthn_admin.WebAuthnError, status: int = 400) -> JsonResponse:
    code = str(exc) if str(exc) in ERRORS else "verify_failed"
    response = JsonResponse({"ok": False, "error": code, "message": error_text(code)}, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _is_super_admin(user) -> bool:
    return "super_admin" in rbac.user_roles(user)


def keys_page(request):
    user = request.user
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "remove_own":
            ok = webauthn_admin.remove_own(request, request.POST.get("key_id"))
            (messages.success if ok else messages.error)(
                request, _("The security key was removed.") if ok else _("That key was not found."))
        elif action == "remove_staff" and _is_super_admin(user):
            try:
                ok = webauthn_admin.remove_by_super_admin(request, request.POST.get("key_id"),
                                                          request.POST.get("reason", ""))
            except webauthn_admin.WebAuthnError as exc:
                messages.error(request, error_text(str(exc)))
            else:
                (messages.success if ok else messages.error)(
                    request, _("The security key was removed.") if ok else _("That key was not found."))
        else:
            return HttpResponseNotAllowed(["GET", "POST"])
        return HttpResponseRedirect(reverse("admin:security_keys"))
    staff_keys = None
    if _is_super_admin(user):
        staff_keys = StaffSecurityKey.objects.select_related("user").exclude(user_id=user.pk).order_by("user__email")
    response = render(request, "admin/mfa/security_keys.html", {
        **admin.site.each_context(request), "title": _("Security keys"),
        "keys": webauthn_admin.keys_of(user), "can_add": mfa.has_confirmed_device(user)
        and webauthn_admin.keys_of(user).count() < webauthn_admin.MAX_KEYS,
        "needs_totp": not mfa.has_confirmed_device(user), "staff_keys": staff_keys,
        "options_url": reverse("admin:security_keys_options"), "verify_url": reverse("admin:security_keys_verify"),
        "name_max": webauthn_admin.NAME_MAX})
    response["Cache-Control"] = "no-store"
    return response


@require_POST
def register_options(request):
    try:
        options = webauthn_admin.begin_registration(request)
    except webauthn_admin.WebAuthnError as exc:
        return json_error(exc)
    except ImportError:
        return json_error(webauthn_admin.WebAuthnError("verify_failed"), 503)
    response = JsonResponse(options)
    response["Cache-Control"] = "no-store"
    return response


@require_POST
def register_verify(request):
    try:
        webauthn_admin.finish_registration(request, request.body)
    except webauthn_admin.WebAuthnError as exc:
        return json_error(exc)
    messages.success(request, _("The security key was added."))
    return JsonResponse({"ok": True, "next": reverse("admin:security_keys")})


# permission None: every staff user sees the page in the sidebar (the route itself checks staff with a role).
register_page("settings", title_en="Security keys", title_ar="مفاتيح الأمان", icon="key",
              url_name="admin:security_keys", permission=None)
register_admin_view("security-keys/", keys_page, name="security_keys", permission="*")
register_admin_view("security-keys/options/", register_options, name="security_keys_options", permission="*")
register_admin_view("security-keys/verify/", register_verify, name="security_keys_verify", permission="*")
