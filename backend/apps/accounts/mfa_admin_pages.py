"""Two-step sign-in pages inside the Django admin sign-in flow (Unfold layout, EN and AR).

Called from accounts.mfa.wrap_admin_login for a signed-in staff user who still needs a code:
- mfa_required        -> code page
- mfa_enroll_required -> enrolment page (QR code and secret, first code), then the recovery codes once.
"""
from __future__ import annotations

import io

from django import forms
from django.contrib import admin
from django.http import HttpResponseRedirect, JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from unfold.widgets import UnfoldAdminTextInputWidget

from apps.accounts import break_glass, mfa


class CodeForm(forms.Form):
    code = forms.CharField(
        label=gettext_lazy("Authenticator code"), max_length=32,
        widget=UnfoldAdminTextInputWidget(attrs={"inputmode": "numeric", "autocomplete": "one-time-code",
                                                 "autofocus": True}))


def qr_svg(uri: str) -> str:
    """Inline SVG of the otpauth link (pure python, no image library)."""
    import qrcode
    import qrcode.image.svg

    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode()
    return svg[svg.index("<svg"):]


def _next_url(request) -> str:
    nxt = request.GET.get("next") or request.POST.get("next") or reverse("admin:index")
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        nxt = reverse("admin:index")
    return nxt


def _failure_message(result) -> str:
    if result.status == "locked":
        return _("Too many wrong codes. Try again in 15 minutes.")
    if result.status == "reused":
        return _("That code was already used. Wait for the next code (up to 30 seconds).")
    return _("That code is not right.")


def _respond(request, template: str, status: int, **ctx):
    context = {**admin.site.each_context(request), "form": ctx.pop("form", CodeForm()), "next": _next_url(request),
               "app_path": request.get_full_path(), "user": request.user, **ctx}
    response = TemplateResponse(request, template, context, status=status)
    add_never_cache_headers(response)  # secrets and recovery codes must not be cached
    return response


def render(request, user, reason: str):
    nxt = _next_url(request)
    if reason == "mfa_enroll_required":
        return _enrol(request, user, nxt)
    return _code(request, user, nxt)


def _key_ceremony(request, user, nxt):
    """JSON side of 'Use security key' on the two-step page (?webauthn=options, then ?webauthn=verify)."""
    from apps.accounts import webauthn_admin as wa
    from apps.accounts.webauthn_admin_pages import json_error

    try:
        if request.GET.get("webauthn") == "options":
            response = JsonResponse(wa.begin_login(request))
        else:
            wa.finish_login(request, request.body)
            response = JsonResponse({"ok": True, "next": nxt})
    except wa.WebAuthnError as exc:
        return json_error(exc, 403)
    except ImportError:  # the package is missing on this server: the code page keeps working
        return json_error(wa.WebAuthnError("verify_failed"), 503)
    response["Cache-Control"] = "no-store"
    return response


def _code(request, user, nxt):
    title = _("Two-step sign-in")
    from apps.accounts import webauthn_admin as wa

    if request.method == "POST" and request.GET.get("webauthn") in ("options", "verify"):
        return _key_ceremony(request, user, nxt)
    if request.method != "POST":
        sep = "&" if "?" in request.get_full_path() else "?"
        return _respond(request, "admin/mfa/code.html", 200, title=title, has_keys=wa.has_keys(user),
                        key_url=request.get_full_path() + sep + "webauthn=")
    form = CodeForm(request.POST)
    posted = str(request.POST.get("code") or "")
    if break_glass.looks_like_code(posted) and break_glass.consume(user, posted, request):
        mfa.mark_django_session(request, user)  # M20.3b: one-time emergency code, audited
        return HttpResponseRedirect(nxt)
    result = mfa.verify_code(mfa.get_device(user), posted, request=request, context="admin_login")
    if result.ok:
        mfa.mark_django_session(request, user)
        return HttpResponseRedirect(nxt)
    status = 429 if result.status == "locked" else 403
    sep = "&" if "?" in request.get_full_path() else "?"
    return _respond(request, "admin/mfa/code.html", status, title=title, form=form, message=_failure_message(result),
                    has_keys=wa.has_keys(user), key_url=request.get_full_path() + sep + "webauthn=")


def _enrol(request, user, nxt):
    title = _("Set up two-step sign-in")
    secret = mfa.start_enrolment(user, request)
    if secret is None:  # a device was confirmed in the meantime: ask for its code
        return _code(request, user, nxt)
    ctx = dict(title=title, secret=secret, secret_grouped=" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)),
               qr=qr_svg(mfa.provisioning_uri(secret, user.email)))
    if request.method != "POST":
        return _respond(request, "admin/mfa/enrol.html", 200, **ctx)
    form = CodeForm(request.POST)
    result, codes = mfa.confirm_enrolment(user, str(request.POST.get("code") or ""), request)
    if not result.ok:
        status = 429 if result.status == "locked" else 403
        return _respond(request, "admin/mfa/enrol.html", status, form=form, message=_failure_message(result), **ctx)
    mfa.mark_django_session(request, user)
    return _respond(request, "admin/mfa/recovery.html", 200, title=_("Save your recovery codes"),
                    recovery_codes=codes, continue_url=nxt, generated_at=timezone.now())
