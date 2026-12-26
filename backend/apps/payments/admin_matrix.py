"""Django admin: feature catalogue, plan x feature matrix, global switches and grants (spec 07 req 1 and 3, spec 10 req 3).

Everything writes through the rules of the old pricing API (`admin_pricing`): `clean_value` for cells, `clean_grant`
and `create_grant` for grants, the `pricing.mass_grant` approval for segment and everyone grants, the catalogue kill
switch for global on/off. Sign-in to /admin/ already needs the second step, so the API's extra step-up is not repeated.

Lead: add this line at the bottom of apps/payments/admin.py
    from . import admin_matrix  # noqa: E402,F401
"""
from __future__ import annotations

from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core import approvals, flags
from apps.core.admin_gates import gated, table_probe
from apps.core.admin_upgrade import register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record_strict
from apps.core.models import FeatureFlag

from . import catalogue_switches
from apps.analytics.models import Segment

from .admin_pricing import PERM, _Bad, clean_grant, clean_value, create_grants
from .catalogue_suggested import ADMIN_SOURCE
from .models import AddonSpec, Feature, Grant, Plan, PlanChange, PlanFeature

User = get_user_model()
AUDIT_DOWN = _("The change was not saved because the audit log could not be written. Try again.")


# ── Model admins ──────────────────────────────────────────────────────────────
@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
    """07-1.1 catalogue list: key, type, period, AR/EN labels, gating endpoints."""

    list_display = ("key", "type", "period", "audience", "label_en", "label_ar", "gates", "switch", "is_active")
    list_filter = ("type", "period", "audience", "is_active")
    search_fields = ("key", "label_en", "label_ar", "description")
    ordering = ("key",)

    @admin.display(description=_("Gating endpoints"))
    def gates(self, obj):
        return ", ".join(obj.gating_endpoints or []) or "-"

    @admin.display(description=_("Global switch"), boolean=True)
    def switch(self, obj):
        return switch_state(obj.key)


@admin.register(PlanFeature)
class PlanFeatureAdmin(admin.ModelAdmin):
    """Read-only list. Cells are edited on the matrix page so every value goes through `clean_value`."""

    list_display = ("plan", "feature", "value_json", "source")
    list_filter = ("plan", "feature__type")
    search_fields = ("plan__slug", "feature__key")
    list_select_related = ("plan", "feature")

    def has_add_permission(self, request, *a):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Grant)
class GrantAdmin(admin.ModelAdmin):
    list_display = ("target_type", "target_id", "kind", "feature", "plan", "reason", "expires_at", "revoked_at",
                    "granted_by", "created_at")
    list_filter = ("target_type", "kind", "feature")
    search_fields = ("target_id", "reason", "feature__key", "plan__slug")
    list_select_related = ("feature", "plan", "granted_by")
    date_hierarchy = "created_at"


# ── Helpers ───────────────────────────────────────────────────────────────────
def switch_state(key: str) -> bool:
    """A missing row means on (same rule as flags.is_enabled(default=True))."""
    row = FeatureFlag.objects.filter(key=key).only("is_enabled").first()
    return True if row is None else bool(row.is_enabled)


def _ctx(request, title, **extra):
    return {**admin.site.each_context(request), "title": title, **extra}


def _audit(request, action, target, reason, before=None, after=None):
    record_strict(request=request, action=action, target=target, result="allowed", status_code=200,
                  reason=reason[:500], before=before, after=after)


def parse_cell(feature: Feature, raw: str):
    """Form text -> value for `clean_value`. Empty text means no cell (None)."""
    raw = (raw or "").strip()
    if raw == "":
        return None
    if feature.type == "bool":
        if raw not in ("on", "off"):
            raise _Bad(f"{feature.key}: on or off.", "bad_value", feature.key)
        return raw == "on"
    if feature.type == "limit":
        try:
            return int(raw)
        except ValueError:
            raise _Bad(f"{feature.key}: a whole number.", "bad_value", feature.key)
    if feature.type == "number":
        try:
            return int(raw) if raw.lstrip("-").isdigit() else float(raw)
        except ValueError:
            raise _Bad(f"{feature.key}: a number.", "bad_value", feature.key)
    return raw


def cell_text(feature: Feature, value) -> str:
    if value is None:
        return ""
    if feature.type == "bool":
        return "on" if value else "off"
    return str(value)


# ── Matrix page (07-1.1, 10-3.1, 10-3.2) ──────────────────────────────────────
def matrix_view(request):
    plans = list(Plan.objects.filter(is_active=True).order_by("audience", "sort", "slug"))
    features = list(Feature.objects.order_by("key"))
    if request.method == "POST":
        return _matrix_post(request, plans, features)
    cells = {(pf.plan_id, pf.feature_id): pf for pf in PlanFeature.objects.filter(plan__in=plans)}
    flags = {f.key: f.is_enabled for f in FeatureFlag.objects.filter(key__in=[x.key for x in features])}
    rows = []
    for f in features:
        rows.append({
            "feature": f,
            "enabled": flags.get(f.key, True),
            "flag_id": FeatureFlag.objects.filter(key=f.key).values_list("pk", flat=True).first(),
            "cells": [{"plan": p, "name": f"c__{p.uuid}__{f.key}",
                       "text": cell_text(f, cells[(p.pk, f.pk)].value_json) if (p.pk, f.pk) in cells else ""}
                      for p in plans],
        })
    return render(request, "admin/payments/matrix.html", _ctx(
        request, _("Plans and features"), plans=plans, rows=rows, grants_url=reverse("admin:pricing_grants")))


def _matrix_post(request, plans, features):
    reason = (request.POST.get("reason") or "").strip()
    action = request.POST.get("action", "cells")
    back = redirect("admin:pricing_matrix")
    draft_mode = flags.is_enabled("plans_v2", default=False)
    if not reason:
        messages.error(request, _("A reason is required."))
        return back
    try:
        with transaction.atomic():
            if action == "switch":
                f = Feature.objects.filter(key=request.POST.get("feature", "")).first()
                if f is None:
                    messages.error(request, _("Feature not found."))
                    return back
                flag = FeatureFlag.objects.select_for_update().get(pk=catalogue_switches.ensure_switch(f).pk)
                before = {"enabled": flag.is_enabled}
                flag.is_enabled = request.POST.get("enabled") == "1"
                flag.save()
                _audit(request, "pricing.feature.switch", f"feature:{f.key}", reason, before,
                       {"enabled": flag.is_enabled})
                messages.success(request, _("Switch saved."))
                return back
            as_draft: dict[str, dict] = {}  # with the new plans page on, an edit waits as a draft: preview, cost, undo
            changed = 0
            for plan in Plan.objects.select_for_update().filter(pk__in=[p.pk for p in plans]):
                existing = {pf.feature_id: pf for pf in plan.plan_features.all()}
                before, after = {}, {}
                for f in features:
                    name = f"c__{plan.uuid}__{f.key}"
                    if name not in request.POST:
                        continue
                    new = parse_cell(f, request.POST[name])
                    if new is not None:
                        new = clean_value(f, new)
                    old_row = existing.get(f.pk)
                    old = old_row.value_json if old_row else None
                    if new == old and (old_row is not None) == (new is not None):
                        continue
                    before[f.key] = old
                    if draft_mode:
                        after[f.key] = new
                        continue
                    if new is None:
                        old_row.delete()
                    else:
                        PlanFeature.objects.update_or_create(plan=plan, feature=f,
                                                             defaults={"value_json": new, "source": ADMIN_SOURCE})
                        after[f.key] = new
                if before and draft_mode:
                    as_draft[plan.slug] = {"values": after}
                elif before:
                    plan.admin_edited = True
                    plan.save(update_fields=["admin_edited", "updated_at"])
                    _audit(request, "pricing.matrix.update", f"plan:{plan.slug}", reason, before, after)
                    changed += len(before)
            if as_draft:
                change = PlanChange.objects.create(title=reason[:160], reason=reason[:300], created_by=request.user,
                                                   payload={"plans": as_draft, "features": {}})
                messages.success(request, _("Saved as a draft. Check it, then publish it."))
                return redirect("admin:pricing_change", pk=change.pk)
            messages.success(request, _("Matrix saved: %(n)d cells changed.") % {"n": changed})
    except _Bad as e:
        messages.error(request, e.message)
    except AuditWriteFailed:
        messages.error(request, AUDIT_DOWN)
    return back


# ── Grants page (07-3.3, 07-3.4) ──────────────────────────────────────────────
def _target_id(request) -> tuple[str, str]:
    """(target_type, target_id) from the form. Looks a user up by email and a company by id or name."""
    t = request.POST.get("target_type", "")
    raw = (request.POST.get("target", "") or "").strip()
    if t == "user":
        u = User.objects.filter(email__iexact=raw).first() or (User.objects.filter(pk=raw).first() if raw.isdigit() else None)
        if u is None:
            raise _Bad("User not found.", "bad_grant", "target")
        return t, str(u.pk)
    if t == "company":
        from apps.jobs.models import Company
        c = Company.objects.filter(pk=raw).first() if raw.isdigit() else Company.objects.filter(name__iexact=raw).first()
        if c is None:
            raise _Bad("Company not found.", "bad_grant", "target")
        return t, str(c.pk)
    if t == "segment":
        return t, request.POST.get("segment", "")
    return t, ""


def _grant_payload(request) -> dict:
    kind = request.POST.get("kind", "")
    t, tid = _target_id(request)
    data = {"target_type": t, "target_id": tid, "kind": kind, "reason": request.POST.get("reason", ""),
            "expires_at": request.POST.get("expires_at") or None, "feature": request.POST.get("feature") or None,
            "plan": request.POST.get("plan") or None, "addon": request.POST.get("addon") or None, "payload": {}}
    value = (request.POST.get("value") or "").strip()
    if kind in ("extra_limit", "ai_credits"):
        if not value.lstrip("-").isdigit():
            raise _Bad("A positive whole amount is required.", "bad_grant", "value")
        data["payload"] = {"amount": int(value)}
    elif kind == "feature_override":
        f = Feature.objects.filter(key=data["feature"]).first()
        if f is None:
            raise _Bad("feature not found.", "bad_grant", "feature")
        v = parse_cell(f, value)
        if v is None:
            raise _Bad("payload.value is required.", "bad_grant", "value")
        data["payload"] = {"value": v}
    return data


def grants_view(request):
    if request.method == "POST":
        return _grants_post(request)
    qs = Grant.objects.select_related("feature", "plan", "granted_by")
    if request.GET.get("live") == "1":
        qs = qs.filter(revoked_at__isnull=True)
    now = timezone.now()
    grants = [{"g": g, "live": g.is_live(now)} for g in qs[:200]]
    segments = [(s, s) for s in ["audience:individual", "audience:employer"]
                + [f"plan:{p.slug}" for p in Plan.objects.order_by("slug")]]
    segments += [(f"segment:{s.pk}", f"{s.name} (saved segment)") for s in Segment.objects.order_by("name")]
    addons = AddonSpec.objects.select_related("package").order_by("package__slug")
    return render(request, "admin/payments/grants.html", _ctx(
        request, _("Grants"), grants=grants, segments=segments, addons=addons, kinds=Grant.Kind.choices, targets=Grant.Target.choices,
        features=Feature.objects.order_by("key"), plans=Plan.objects.filter(is_active=True).order_by("slug"),
        live_only=request.GET.get("live") == "1", matrix_url=reverse("admin:pricing_matrix")))


def _grants_post(request):
    back = redirect("admin:pricing_grants")
    try:
        with transaction.atomic():
            if request.POST.get("action") == "revoke_batch":
                reason = (request.POST.get("reason") or "").strip()
                if not reason:
                    raise _Bad("A reason is required.", "reason_required", "reason")
                batch = request.POST.get("batch", "")
                rows = Grant.objects.select_for_update().filter(payload_json__batch=batch, revoked_at__isnull=True) \
                    if batch else Grant.objects.none()
                n = rows.update(revoked_at=timezone.now())
                if not n:
                    raise _Bad("Not found.", "not_found")
                _audit(request, "pricing.grant.revoke_batch", f"batch:{batch}", reason, {"count": n})
                messages.success(request, _("Revoked %(n)s grants.") % {"n": n})
                return back
            if request.POST.get("action") == "revoke":
                reason = (request.POST.get("reason") or "").strip()
                if not reason:
                    raise _Bad("A reason is required.", "reason_required", "reason")
                g = Grant.objects.select_for_update().filter(uuid=request.POST.get("grant", ""),
                                                            revoked_at__isnull=True).first()
                if g is None:
                    raise _Bad("Not found.", "not_found")
                g.revoked_at = timezone.now()
                g.save(update_fields=["revoked_at", "updated_at"])
                _audit(request, "pricing.grant.revoke", f"{g.target_type}:{g.target_id}", reason, {"kind": g.kind})
                messages.success(request, _("Grant revoked."))
                return back
            data = _grant_payload(request)
            clean_grant(data)  # refuse a bad request now, not when the approver clicks
            if data["target_type"] in ("segment", "all"):
                req = approvals.create_request(
                    user=request.user, action="pricing.mass_grant", payload=data,
                    summary=f"Grant {data['kind']} to {data['target_type']} {data['target_id']}: "
                            f"{str(data['reason'])[:120]}", request=request)
                messages.success(request, _("Sent for approval by a second person (request %(id)s).") % {"id": req.pk})
                return back
            g = create_grants(data, granted_by=request.user)[0]
            _audit(request, "pricing.grant.create", f"{g.target_type}:{g.target_id}", g.reason, None,
                   {"kind": g.kind, "payload": g.payload_json,
                    "expires_at": g.expires_at.isoformat() if g.expires_at else None})
            messages.success(request, _("Grant saved."))
    except _Bad as e:
        messages.error(request, e.message)
    except approvals.ApprovalError as e:
        messages.error(request, str(e))
    except AuditWriteFailed:
        messages.error(request, AUDIT_DOWN)
    return back


# Gate (spec 01 req 1.2): the old "pricing" module had no flag; probe = the catalogue tables answer.
register_admin_view, register_page = gated(register_admin_view, register_page,
                                           probe=table_probe("payments.Feature", "payments.Plan", "payments.Grant"))
register_admin_view("pricing-matrix/", matrix_view, name="pricing_matrix", permission=PERM)
register_admin_view("pricing-grants/", grants_view, name="pricing_grants", permission=PERM)
register_page("payments", title_en="Plans and features", title_ar="الخطط والمزايا", icon="grid_view",
              url_name="admin:pricing_matrix", permission=PERM)
register_page("payments", title_en="Grants", title_ar="المنح", icon="redeem",
              url_name="admin:pricing_grants", permission=PERM)
