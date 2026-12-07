"""Shared pieces for the people-area Django admin classes (users, privacy operations, notes).

* ReasonActionForm: one optional "reason / note" box next to the action menu of a changelist. Actions that change
  a person's state read it with `action_reason` and refuse to run without one.
* User directory filters (spec 01 requirement 7.1, spec 04 requirement 2): MFA, plan and the three drop-off flags.
  The drop-off rules live in apps/core/admin_api_candidates.py (`_flag_qs`); they are reused here, not copied.
"""
from __future__ import annotations

from django import forms
from django.contrib import admin, messages
from django.utils.translation import gettext_lazy as _
from unfold.forms import ActionForm


class ReasonActionForm(ActionForm):
    reason = forms.CharField(
        required=False, max_length=500, label="",
        widget=forms.TextInput(attrs={"placeholder": _("Reason or note (required for state changes)")}),
    )


def action_reason(modeladmin, request, *, required: bool = True, limit: int = 500) -> str | None:
    """The text typed in the action bar, or None (with an error message shown) when it is required and empty."""
    text = (request.POST.get("reason") or "").strip()
    if required and not text:
        modeladmin.message_user(request, _("Type a reason in the box next to the action menu first."),
                                level=messages.ERROR)
        return None
    return text[:limit]


# ── Filters ───────────────────────────────────────────────────────────────────
class MfaStatusFilter(admin.SimpleListFilter):
    title = _("2-step sign-in")
    parameter_name = "mfa"

    def lookups(self, request, model_admin):
        return [("on", _("Enrolled")), ("pending", _("Started, not confirmed")), ("off", _("Not enrolled"))]

    def queryset(self, request, queryset):
        v = self.value()
        if v == "on":
            return queryset.filter(staff_mfa__confirmed_at__isnull=False)
        if v == "pending":
            return queryset.filter(staff_mfa__isnull=False, staff_mfa__confirmed_at__isnull=True)
        if v == "off":
            return queryset.filter(staff_mfa__isnull=True)
        return queryset


class PlanFilter(admin.SimpleListFilter):
    """Users with a live (trial or active) subscription to one plan, or with none."""

    title = _("plan")
    parameter_name = "plan"

    def lookups(self, request, model_admin):
        from apps.core.models import SubscriptionPlan

        rows = [(str(pk), name) for pk, name in SubscriptionPlan.objects.order_by("name").values_list("pk", "name")]
        return [("none", _("No plan"))] + rows

    def queryset(self, request, queryset):
        from apps.core.models import UserSubscription

        v = self.value()
        if not v:
            return queryset
        live = UserSubscription.objects.filter(status__in=("trial", "active"))
        if v == "none":
            return queryset.exclude(pk__in=live.values("user_id"))
        if v.isdigit():
            return queryset.filter(pk__in=live.filter(plan_id=int(v)).values("user_id"))
        return queryset.none()


class DropOffFilter(admin.SimpleListFilter):
    title = _("drop-off")
    parameter_name = "dropoff"

    def lookups(self, request, model_admin):
        return [
            ("no_cv_3d", _("No CV after 3 days")),
            ("no_apply_14d", _("No application after 14 days")),
            ("inactive_30d", _("Inactive for 30 days")),
        ]

    def queryset(self, request, queryset):
        from apps.core.admin_api_candidates import _DROP_FLAGS, _flag_qs

        v = self.value()
        if v in _DROP_FLAGS:
            return queryset.filter(pk__in=_flag_qs(v).values("pk"))
        return queryset
