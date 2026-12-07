"""
Plan limits must not be switched on while a value in use is still only a suggestion.

`pending()` lists the active plans that still hold suggested values nobody approved. The admin API for the
`entitlements_enforced` switch refuses to turn it ON while that list is not empty (409, English and Arabic message
with the plan and feature names). A super admin can override with a reason (step-up is already required to change
a main switch); the override writes its own audit row.

Second guard, in the engine: an unapproved value never limits anyone (see `entitlements._plan_value`), so an
enforcement switch turned on by another route (a shell, Django admin) still cannot apply a limit nobody approved.
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response

from .catalogue_suggested import SUGGESTED_SOURCE
from .models import PlanFeature

ENFORCE_KEY = "entitlements_enforced"
CODE = "unapproved_plan_values"


def pending() -> dict[str, list[str]]:
    """{plan slug: [feature keys]} for every active plan that still holds a suggested, unapproved value."""
    out: dict[str, list[str]] = {}
    rows = (PlanFeature.objects.filter(source=SUGGESTED_SOURCE, plan__is_active=True)
            .values_list("plan__slug", "feature__key").order_by("plan__slug", "feature__key"))
    for slug, key in rows:
        out.setdefault(slug, []).append(key)
    return out


def messages(plans: dict[str, list[str]]) -> tuple[str, str]:
    listing = "; ".join(f"{slug} ({', '.join(keys)})" for slug, keys in plans.items())
    en = (f"Plan limits cannot be switched on yet. These plans still have suggested values nobody has approved: "
          f"{listing}. Approve them in Pricing, Plans (Approve suggested values), then try again. "
          f"A super admin can switch it on anyway with a reason.")
    ar = (f"لا يمكن تفعيل حدود الباقات الآن. ما زالت هذه الباقات تحتوي على قيم مقترحة لم يعتمدها أحد: "
          f"{listing}. اعتمدها من الأسعار ثم الباقات (اعتماد القيم المقترحة) وحاول مرة أخرى. "
          f"يمكن للمشرف الأعلى تفعيلها رغم ذلك مع ذكر السبب.")
    return en, ar


def _refusal(plans, http_status, extra_code=None) -> Response:
    en, ar = messages(plans)
    return Response({"success": False, "data": None, "message": f"{en} | {ar}",
                     "errors": {"code": extra_code or CODE, "message_en": en, "message_ar": ar, "plans": plans}},
                    status=http_status)


def check_request(request, flag) -> Response | None:
    """Called before a main-switch change. Returns a refusal, or None to go ahead.

    Sets `request.enforcement_override` (the pending list) when a super admin overrides, so the caller writes the
    audit row in the same transaction as the change.
    """
    if flag.key != ENFORCE_KEY or flag.is_enabled:
        return None
    data = request.data if hasattr(request.data, "get") else {}
    if data.get("is_enabled") is not True:
        return None
    plans = pending()
    if not plans:
        return None
    if not data.get("override_unapproved"):
        return _refusal(plans, status.HTTP_409_CONFLICT)
    if not getattr(request.user, "is_superuser", False):
        return _refusal(plans, status.HTTP_403_FORBIDDEN, "override_needs_super_admin")
    if len(str(data.get("reason") or "").strip()) < 3:
        return Response({"success": False, "data": None, "message": "A reason is required to override.",
                         "errors": {"code": "reason_required", "plans": plans}}, status=status.HTTP_400_BAD_REQUEST)
    request.enforcement_override = plans
    return None
