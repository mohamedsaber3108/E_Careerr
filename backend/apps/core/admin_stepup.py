"""One step-up policy for the Django admin (spec 01 req 3.2, 3.3, master spec 20.3, S12-c).

Sensitive admin actions call `require(request, "<action>")` (or `guard_bulk` for list actions). When the user has not
re-entered a password or a two-step code in the last ADMIN_STEPUP_MINUTES the call returns an HttpResponse, a page that
asks for it and then replays the original POST. The window is the same one the admin API uses (StaffMFA.stepup_until),
plus a session stamp, so a code entered in either place counts in both.

Like `RequiresStepUp`, the policy is off while ADMIN_MFA_REQUIRED is off (development and tests).

Dual approval (3.3): `submit_for_approval` and `decide` wrap apps.core.approvals. The requester can never approve
their own request, and permissions are checked again when the action runs (both enforced inside approvals.decide).

Hooks the Lead adds to admin_upgrade.py are listed in the task reply.
"""
from __future__ import annotations

import json
import time

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _

SESSION_KEY = "usam_stepup"
CONFIRM_KEY = "usam_bulk_confirm"
CONFIRM_SECONDS = 300
MAX_REPLAY_BYTES = 200_000
MAX_FAILS = 5
FAIL_WINDOW = 600

# Actions that need step-up. key -> label (English is the msgid; Arabic is in the catalogue).
ACTIONS = {
    "bulk_export": _("Bulk data export"),
    "role_escalation": _("Role escalation"),
    "refund_above_threshold": _("Refund above the limit"),
    "price_change": _("Price change"),
    "mass_publish": _("Mass publish"),
    "mass_delete": _("Mass delete"),
    "mass_action": _("Bulk action on many rows"),
    "scraping_config": _("Heavy scraping configuration"),
    "payment_settings": _("Payment settings"),
    "ai_key_change": _("AI key change"),
}


def stepup_minutes() -> int:
    return int(getattr(settings, "ADMIN_STEPUP_MINUTES", 10))


def _mfa_on() -> bool:
    from apps.accounts import mfa

    return bool(mfa.mfa_required_setting())


def is_fresh(request) -> bool:
    """True while a password or code was entered in the last ADMIN_STEPUP_MINUTES (always True when MFA is off)."""
    if not _mfa_on():
        return True
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated):
        return False
    stamp = request.session.get(SESSION_KEY) if hasattr(request, "session") else None
    if stamp and stamp.get("uid") == user.pk and time.time() - stamp.get("at", 0) < stepup_minutes() * 60:
        return True
    from django.utils import timezone

    from apps.accounts import mfa

    d = mfa.get_device(user)
    return bool(d and d.confirmed and d.stepup_until and d.stepup_until > timezone.now())


def mark_fresh(request) -> None:
    request.session[SESSION_KEY] = {"uid": request.user.pk, "at": time.time()}


def _fail_key(user) -> str:
    return f"admin_stepup_fail:{user.pk}"


def verify(request, method: str, secret: str) -> tuple[bool, str]:
    """Check the password or the two-step code. Returns (ok, reason). Never logs the secret."""
    from apps.accounts import mfa
    from apps.core.audit import record

    user = request.user
    fails = cache.get(_fail_key(user), 0)
    if fails >= MAX_FAILS:
        record(request=request, actor=user, action="admin.stepup", target=f"user:{user.pk}", result="denied",
               reason="locked: too many wrong entries")
        return False, "locked"
    secret = (secret or "").strip()
    ok = False
    if method == "code":
        d = mfa.get_device(user)
        if d is not None and d.confirmed and secret:
            result = mfa.verify_code(d, secret, request=request, context="step_up")
            ok = result.ok
            if ok:
                d.refresh_from_db()
                mfa.open_step_up(d)
    elif secret:
        ok = bool(user.check_password(secret))
        if ok:
            d = mfa.get_device(user)
            if d is not None and d.confirmed:
                mfa.open_step_up(d)
    if not ok:
        cache.set(_fail_key(user), fails + 1, FAIL_WINDOW)
        record(request=request, actor=user, action="admin.stepup", target=f"user:{user.pk}", result="denied",
               reason=f"wrong {'code' if method == 'code' else 'password'}")
        return False, "wrong"
    cache.delete(_fail_key(user))
    mark_fresh(request)
    record(request=request, actor=user, action="admin.stepup", target=f"user:{user.pk}", result="allowed",
           reason=f"re-entered {'two-step code' if method == 'code' else 'password'}")
    return True, ""


def _replay_payload(request) -> str:
    if request.method != "POST":
        return ""
    data = {k: request.POST.getlist(k) for k in request.POST if k not in ("csrfmiddlewaretoken", "password", "code")}
    raw = json.dumps(data)
    return raw if len(raw) <= MAX_REPLAY_BYTES else ""


def _has_device(user) -> bool:
    from apps.accounts import mfa

    return mfa.has_confirmed_device(user)


def _stepup_context(request, action, next_url, replay, error=""):
    from django.contrib import admin

    return {**admin.site.each_context(request), "title": _("Confirm it is you"), "action_label": ACTIONS.get(action, ""),
            "action": action, "next": next_url, "replay": replay, "error": error, "has_device": _has_device(request.user),
            "minutes": stepup_minutes()}


def require(request, action: str) -> HttpResponse | None:
    """None when the user may go on. Otherwise the step-up page (status 200) that replays this POST after success."""
    if is_fresh(request):
        return None
    from apps.core.audit import record

    record(request=request, actor=request.user, action="admin.stepup_required", target=action, result="denied",
           status_code=403, reason=f"step-up needed for {action}")
    return render(request, "admin/core/shell_stepup.html",
                  _stepup_context(request, action, request.get_full_path(), _replay_payload(request)))


def _safe_next(request, value: str) -> str:
    ok = url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return value if (ok and value.startswith("/")) else _admin_index()


def _admin_index() -> str:
    try:
        return reverse("admin:index")
    except NoReverseMatch:
        return "/admin/"


def stepup_view(request):
    """The step-up form (route security/stepup/). Replays the original POST on success."""
    action = request.POST.get("action") or request.GET.get("action") or ""
    action = action if action in ACTIONS else ""
    next_url = _safe_next(request, request.POST.get("next") or request.GET.get("next") or "")
    if request.method != "POST":
        return render(request, "admin/core/shell_stepup.html", _stepup_context(request, action, next_url, ""))
    replay = request.POST.get("replay", "")
    ok, reason = verify(request, request.POST.get("method", "password"), request.POST.get("secret", ""))
    if not ok:
        msg = _("Too many wrong entries. Try again in a few minutes.") if reason == "locked" else _(
            "That did not match. Try again.")
        return render(request, "admin/core/shell_stepup.html", _stepup_context(request, action, next_url, replay, str(msg)),
                      status=403 if reason == "locked" else 200)
    if replay:
        try:
            fields = {k: v for k, v in json.loads(replay).items() if isinstance(k, str) and isinstance(v, list)}
        except ValueError:
            fields = {}
        if fields:
            from django.contrib import admin

            return render(request, "admin/core/shell_replay.html", {
                **admin.site.each_context(request), "title": _("Confirmed"), "next": next_url,
                "fields": [(k, str(x)) for k, v in fields.items() for x in v]})
    messages.success(request, _("Confirmed. You can repeat the action for the next %(n)s minutes.") % {"n": stepup_minutes()})
    return HttpResponseRedirect(next_url)


# ── Bulk actions (S12-c) ─────────────────────────────────────────────────────
def _bulk_key(request, name, ids) -> str:
    import hashlib

    return hashlib.sha256(f"{request.user.pk}:{request.path}:{name}:{','.join(sorted(ids))}".encode()).hexdigest()[:32]


def guard_bulk(modeladmin, request, queryset, name: str, *, is_delete: bool = False) -> HttpResponse | None:
    """Gate for list actions. Returns a response (step-up page or confirmation page) or None to run the action.

    - Delete over ADMIN_BULK_DELETE_STEPUP_ROWS rows (default 5) and any other action over ADMIN_BULK_STEPUP_ROWS rows
      (default 25) need step-up.
    - Every non-delete action on more than one row shows a confirmation page first (it lists the count and a sample).
    """
    if request.method != "POST":
        return None
    ids = [str(pk) for pk in queryset.values_list("pk", flat=True)[:5000]]
    n = len(ids)
    if n == 0:
        return None
    limit = int(getattr(settings, "ADMIN_BULK_DELETE_STEPUP_ROWS" if is_delete else "ADMIN_BULK_STEPUP_ROWS",
                        5 if is_delete else 25))
    if n > limit:
        resp = require(request, "mass_delete" if is_delete else "mass_action")
        if resp is not None:
            return resp
        if is_delete and request.POST.get("post"):
            # Spec 6.4: a mass delete also needs a second person. Django's own confirm page (no "post" yet) still shows.
            from apps.core import admin_sensitive

            return admin_sensitive.request_mass_delete(modeladmin, request, ids)
    if is_delete or n < 2:
        return None
    key = _bulk_key(request, name, ids)
    token = request.session.get(CONFIRM_KEY) or {}
    if request.POST.get("usam_bulk_confirmed") == "1":
        token[key] = time.time()
        request.session[CONFIRM_KEY] = {k: t for k, t in token.items() if time.time() - t < CONFIRM_SECONDS}
        return None
    if time.time() - token.get(key, 0) < CONFIRM_SECONDS:
        return None
    from django.contrib import admin

    data = [(k, str(v)) for k in request.POST for v in request.POST.getlist(k) if k != "csrfmiddlewaretoken"]
    return render(request, "admin/core/shell_bulk_confirm.html", {
        **admin.site.each_context(request), "title": _("Confirm bulk action"), "count": n,
        "action_name": name.replace("_", " "),
        "model_label": modeladmin.model._meta.verbose_name_plural,
        "sample": [str(o) for o in queryset[:10]], "fields": data, "post_url": request.get_full_path(),
        "back_url": request.get_full_path()})


# ── Dual approval (3.3) ──────────────────────────────────────────────────────
def submit_for_approval(request, action: str, payload: dict, summary: str):
    """Ask for a second person's approval through apps.core.approvals. Returns the request or None (a message tells why)."""
    from apps.core import approvals

    try:
        req = approvals.create_request(user=request.user, action=action, payload=payload, summary=summary, request=request)
    except approvals.ApprovalError as exc:
        messages.error(request, str(exc), fail_silently=True)
        return None
    messages.success(request, _("Sent for approval by a second person (request %(id)s).") % {"id": req.pk}, fail_silently=True)
    return req


def decide(request, approval_id: int, approve: bool, note: str = ""):
    """Approve or reject. approvals.decide refuses self-approval, re-checks the approver and the requester's rights."""
    from apps.core import approvals

    try:
        req = approvals.decide(approval_id=approval_id, approver=request.user, approve=approve, note=note, request=request)
    except approvals.ApprovalError as exc:
        messages.error(request, str(exc), fail_silently=True)
        return None
    messages.success(request, _("Decision saved."), fail_silently=True)
    return req
