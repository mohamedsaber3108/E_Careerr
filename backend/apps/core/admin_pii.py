"""Default masking of personal details in admin lists (spec 01, master spec 5.1, checklist M5.1b).

`mask_list_display(modeladmin, request, columns)` is called from UpgradeMixin.get_list_display. Columns named
email, phone, mobile or address (also `x_email`, `contact_phone`...) show a masked value (a***@d***.com) unless the
viewer holds users.manage. A "Reveal" column links to `reveal_view`, which shows one value and writes an audit row.
shortcut: names are matched by pattern, not by the model's data classification; add exceptions to EXEMPT_*.
"""
from __future__ import annotations

import re

from django.contrib import admin
from django.contrib.admin.utils import lookup_field
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _
import logging

logger = logging.getLogger(__name__)

PII_NAME = re.compile(r"(^|_)(email|phone|mobile|address)$")
# Staff-only or non-person tables: shown in full.
EXEMPT_APPS = {"sites", "auth", "django_celery_beat", "token_blacklist", "admin"}
EXEMPT_MODELS = {"core.AuditEvent", "core.ActivityLog", "core.AdminRoleAssignment", "core.AdminNotification",
                 "core.StaffPermissionDeny", "core.CustomRole"}
EXEMPT_FIELDS: set[tuple[str, str]] = set()  # (model label, column name)
REVEAL_COLUMN = "usam_pii_reveal"
MANAGE_CODE = "users.manage"


def mask_value(value) -> str:
    """a***@d***.com for e-mail; digits hidden but the last two for phone; first character for the rest."""
    if value is None or value == "":
        return "-"
    text = str(value).strip()
    if "@" in text:
        local, _at, domain = text.rpartition("@")
        host, dot, tld = domain.rpartition(".")
        head = (host or domain)[:1]
        return f"{local[:1]}***@{head}***{dot + tld if dot else ''}"
    digits = [c for c in text if c.isdigit()]
    if len(digits) >= 6:
        return "*" * (len(text) - 2) + text[-2:]
    return f"{text[:1]}***"


def is_pii_column(model, name) -> bool:
    if not isinstance(name, str) or not PII_NAME.search(name):
        return False
    label = model._meta.label
    if model._meta.app_label in EXEMPT_APPS or label in EXEMPT_MODELS or (label, name) in EXEMPT_FIELDS:
        return False
    return True


def raw_value(modeladmin, obj, name):
    _f, _attr, value = lookup_field(name, obj, modeladmin)
    if isinstance(value, (tuple, list)):  # unfold display() with a label returns (key, text)
        value = value[-1] if value else ""
    return value


def _masked_column(modeladmin, name):
    def column(obj):
        return mask_value(raw_value(modeladmin, obj, name))

    try:
        from django.contrib.admin.utils import label_for_field

        column.short_description = label_for_field(name, modeladmin.model, modeladmin)
    except Exception:
        column.short_description = name
    try:
        modeladmin.model._meta.get_field(name)
        column.admin_order_field = name
    except Exception:
        logger.warning("admin_pii._masked_column: suppressed error", exc_info=True)
    column.__name__ = f"masked_{name}"
    return column


def _reveal_column(modeladmin, names):
    def reveal(obj):
        links = [(reverse("admin:usam_pii_reveal"), n, obj.pk) for n in names]
        return format_html_join(
            " ", '<a href="{}?model={}&amp;pk={}&amp;field={}" class="text-primary-600 underline">{}</a>',
            ((u, modeladmin.model._meta.label, pk, n, _("Reveal") if len(names) == 1 else n) for u, n, pk in links))

    reveal.short_description = _("Personal details")
    reveal.__name__ = REVEAL_COLUMN
    return reveal


def mask_list_display(modeladmin, request, columns):
    from apps.core.admin_upgrade import _role_ok

    columns = list(columns)
    if _role_ok(request, MANAGE_CODE):
        return columns
    model = modeladmin.model
    out, masked = [], []
    for col in columns:
        if is_pii_column(model, col):
            out.append(_masked_column(modeladmin, col))
            masked.append(col)
        else:
            out.append(col)
    if masked:
        out.append(_reveal_column(modeladmin, masked))
    return out


def reveal_view(request):
    """GET ?model=app.Model&pk=1&field=email. Shows one value in full and audits it (reason: viewer and row)."""
    from django.apps import apps

    from apps.core.audit import record_strict

    label, field, pk = request.GET.get("model", ""), request.GET.get("field", ""), request.GET.get("pk", "")
    try:
        model = apps.get_model(label)
    except (LookupError, ValueError):
        raise PermissionDenied
    modeladmin = admin.site._registry.get(model)
    if modeladmin is None or not is_pii_column(model, field) or not modeladmin.has_view_permission(request):
        raise PermissionDenied
    if field not in [c for c in modeladmin.list_display if isinstance(c, str)]:
        raise PermissionDenied
    obj = get_object_or_404(model, pk=pk)
    value = raw_value(modeladmin, obj, field)
    record_strict(request=request, action="admin.pii_reveal", target=f"{label}:{obj.pk}", result="allowed",
                  status_code=200, reason=f"revealed column {field}")
    back = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
    return render(request, "admin/core/pii_reveal.html", {
        **admin.site.each_context(request), "title": _("Personal detail"), "value": value if value not in (None, "") else "-",
        "field": field, "record": str(obj), "back_url": back})
