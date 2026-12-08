"""Audit panel on detail pages (01-4.2b) and the saved admin theme (01-1.1g).

The panel shows the last 50 AuditEvent rows for a record on the User, Company, Job and EmployerProfile change pages.
The theme (light, dark, system) is stored in core.StaffUiPreference and applied on load by
apps/core/static/admin_brand/theme.js.
"""
from __future__ import annotations

import json

from django.http import HttpResponseBadRequest, JsonResponse
from django.views.decorators.http import require_http_methods

PANEL_MODELS = {"accounts.User", "jobs.Company", "jobs.Job", "employers.EmployerProfile"}
PANEL_ROWS = 50
PANEL_CODE = "audit.view"
THEMES = ("light", "dark", "system")


def audit_targets(obj) -> list[str]:
    """Target strings the audit writers use: 'app.Model:pk' (Django admin) and 'model:pk' (domain flows)."""
    meta, pk = obj._meta, obj.pk
    names = {meta.model_name}
    if meta.label == "accounts.User":
        names.add("user")
    return [f"{meta.label}:{pk}"] + [f"{n}:{pk}" for n in sorted(names)]


def audit_panel_context(request, obj) -> dict:
    from apps.core.admin_upgrade import _role_ok
    from apps.core.models import AuditEvent

    if obj is None or obj.pk is None or obj._meta.label not in PANEL_MODELS or not _role_ok(request, PANEL_CODE):
        return {}
    rows = list(AuditEvent.objects.filter(target__in=audit_targets(obj)).order_by("-created_at", "-id")[:PANEL_ROWS])
    return {"usam_audit_rows": rows}


@require_http_methods(["GET", "POST"])
def theme_view(request):
    """GET returns the saved theme. POST {"theme": "light|dark|system"} saves it for the signed-in staff user."""
    from apps.core.models import StaffUiPreference

    if request.method == "GET":
        pref = StaffUiPreference.objects.filter(user=request.user).first()
        return JsonResponse({"theme": pref.theme if pref and pref.theme in THEMES else None})
    theme = request.POST.get("theme")
    if theme is None and request.content_type == "application/json":
        try:
            theme = json.loads(request.body or b"{}").get("theme")
        except (ValueError, AttributeError):
            theme = None
    if theme not in THEMES:
        return HttpResponseBadRequest("theme must be light, dark or system")
    pref, _created = StaffUiPreference.objects.update_or_create(user=request.user, defaults={"theme": theme})
    return JsonResponse({"theme": pref.theme})
