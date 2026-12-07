"""Admin shell: header data, AI chat bridge, page gate (spec 01 req 1.1d-f and 1.2).

The header (templates/admin/base_site.html + static admin_brand/shell.js) asks `summary` for the unread
notifications and the approvals waiting for the signed-in person, and posts chat messages to `copilot`. Both are plain
Django session views behind the same sign-in, two-step and role checks as every admin page.

Import this module from an admin.py (`from . import admin_shell  # noqa`) so its routes and sidebar pages register.
"""
from __future__ import annotations

import functools
import json
import logging

from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_GET, require_POST

from apps.core.admin_upgrade import _role_ok, register_admin_view

logger = logging.getLogger(__name__)

BELL_ITEMS = 5
MAX_MESSAGE = 2000


def _url(name: str, *args) -> str | None:
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return None


# ── 1.2 page gate ────────────────────────────────────────────────────────────
def module_visible(request, *, flag: str | None = None, code: str | None = None, probe=None) -> tuple[bool, str]:
    """(True, "") when the page may show: its flag is on, the user holds the code and the health probe passes.

    Otherwise (False, reason) with reason flag_off, no_permission or unhealthy. A probe is a callable returning a
    truthy value; one that raises counts as failed.
    """
    if flag:
        from apps.core.flags import is_enabled

        if not is_enabled(flag, user=request.user):
            return False, "flag_off"
    if code and not _role_ok(request, code):
        return False, "no_permission"
    if probe is not None:
        try:
            if not probe():
                return False, "unhealthy"
        except Exception:
            logger.warning("admin page probe failed", exc_info=True)
            return False, "unhealthy"
    return True, ""


def gate_page(*, flag: str | None = None, code: str | None = None, probe=None):
    """Decorator for an admin view: 404 when the flag is off, 403 without the code, 503 page when the probe fails."""

    def deco(view):
        @functools.wraps(view)
        def inner(request, *args, **kwargs):
            ok, reason = module_visible(request, flag=flag, code=code, probe=probe)
            if ok:
                return view(request, *args, **kwargs)
            if reason == "flag_off":
                raise Http404
            if reason == "no_permission":
                raise PermissionDenied
            from django.contrib import admin

            return render(request, "admin/core/shell_unavailable.html",
                          {**admin.site.each_context(request), "title": _("Page unavailable")}, status=503)

        return inner

    return deco


# ── Header data ──────────────────────────────────────────────────────────────
@require_GET
def summary(request):
    user = request.user
    out: dict = {"bell": None, "approvals": None, "copilot": False}
    if _role_ok(request, "system.health"):
        from apps.core.models import AdminNotification

        qs = AdminNotification.objects.filter(status="open").exclude(snoozed_until__gt=timezone.now())
        items = []
        for n in qs.order_by("-last_seen")[:BELL_ITEMS]:
            items.append({"id": n.pk, "title": n.title[:200], "severity": n.severity, "category": n.category,
                          "url": _url("admin:core_adminnotification_change", n.pk)
                          or _url("admin:core_adminnotification_changelist")})
        out["bell"] = {"count": qs.count(), "items": items, "url": _url("admin:core_adminnotification_changelist")}
    if _role_ok(request, "approvals.decide"):
        from apps.core.models import ApprovalRequest

        pending = (ApprovalRequest.objects.filter(status="pending", expires_at__gt=timezone.now())
                   .exclude(requested_by=user).count())
        out["approvals"] = {"count": pending, "url": _url("admin:core_approvalrequest_changelist")}
    if _role_ok(request, "admin.copilot"):
        from apps.core.flags import is_enabled

        out["copilot"] = is_enabled("admin_agent", user=user)
    return JsonResponse(out)


# ── 1.1f AI chat bridge ──────────────────────────────────────────────────────
@require_POST
def copilot(request):
    """Send one message to the existing admin copilot endpoint with the signed-in staff user.

    The copilot only proposes: any change it wants goes into the approvals queue (see AdminCopilotChatView) and the
    drawer lists those requests. Needs admin.copilot (checked by the route) and the admin_agent flag.
    """
    from apps.core.flags import is_enabled

    if not is_enabled("admin_agent", user=request.user):
        return JsonResponse({"detail": str(_("The admin assistant is switched off."))}, status=403)
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"detail": "Bad request."}, status=400)
    message = str(body.get("message") or "").strip()[:MAX_MESSAGE]
    if not message:
        return JsonResponse({"detail": str(_("Write a message first."))}, status=400)
    ctx = body.get("context") if isinstance(body.get("context"), dict) else {}
    ctx = {"module": str(ctx.get("module", ""))[:80], "record": str(ctx.get("record", ""))[:120]}

    from rest_framework.test import APIRequestFactory, force_authenticate

    from apps.core.admin_api_views import AdminCopilotChatView

    # The session already passed sign-in and two-step (the route's role check), so the API request carries that claim.
    api_request = APIRequestFactory().post("/api/v1/admin-api/copilot/chat/", {"message": message, "context": ctx},
                                           format="json")
    force_authenticate(api_request, user=request.user, token={"mfa": True})
    response = AdminCopilotChatView.as_view()(api_request)
    data = dict(response.data) if isinstance(response.data, dict) else {"detail": str(response.data)}
    for a in data.get("approvals") or []:
        a["url"] = _url("admin:core_approvalrequest_change", a.get("id")) or _url("admin:core_approvalrequest_changelist")
    if response.status_code >= 400:
        data.setdefault("detail", str(_("The assistant could not answer.")))
    return JsonResponse(data, status=response.status_code)


# ── Routes ───────────────────────────────────────────────────────────────────
def _register():
    from apps.core import admin_security, admin_stepup

    register_admin_view("shell/summary/", summary, name="usam_shell_summary", permission="django_admin.access")
    register_admin_view("shell/copilot/", copilot, name="usam_shell_copilot", permission="admin.copilot")
    register_admin_view("security/stepup/", admin_stepup.stepup_view, name="usam_stepup",
                        permission="django_admin.access")
    admin_security.register()


_register()
