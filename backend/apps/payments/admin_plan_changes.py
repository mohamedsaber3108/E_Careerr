"""Django admin: plan changes. One draft holds names, wording, limits and prices; preview, cost, publish, undo.

A form field left as it is adds nothing to the draft: only real differences are kept in the payload.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext_lazy as _

from apps.core import approvals
from apps.core.admin_gates import gated, table_probe
from apps.core.admin_upgrade import register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record_strict

from . import fx, plan_changes, plans_v2, sellable
from .admin_matrix import AUDIT_DOWN, cell_text, parse_cell
from .admin_pricing import PERM, _Bad
from .models import Feature, Plan, PlanChange

PRICE_FIELDS = [("month", "EGP"), ("year", "EGP"), ("month", "USD"), ("year", "USD")]
GROUP_NAMES = {"find": _("Find"), "apply": _("Apply"), "cv": _("CV"), "interview": _("Interviews"),
               "rashid": _("Rashid"), "insight": _("Insight"), "hiring": _("Hiring"), "team": _("Team"), "more": _("More")}


def _ctx(request, title, **extra):
    return {**admin.site.each_context(request), "title": title, **extra}


def _plans():
    return list(Plan.objects.filter(is_active=True, is_custom=False).order_by("audience", "sort", "slug"))


def _merged(change: PlanChange) -> tuple[dict, dict]:
    """(plan slug -> everything as it would be, plan slug -> feature key -> value)."""
    text, cells = {}, {}
    for plan in _plans():
        spec = change.payload.get("plans", {}).get(plan.slug, {})
        text[plan.slug] = {k: spec.get(k, getattr(plan, k)) for k in
                           (*plan_changes.PLAN_TEXT, "benefits", "highlight", "is_public")}
        prices = {}
        for interval, currency in PRICE_FIELDS:
            now = plan_changes._live_price(plan, interval, currency)
            prices[(interval, currency)] = now.amount if now else None
        prices.update({(p["interval"], p["currency"]): p["amount"] for p in spec.get("prices") or []})
        text[plan.slug]["prices"] = prices
        cells[plan.slug] = {pf.feature.key: pf.value_json for pf in plan.plan_features.select_related("feature")}
        cells[plan.slug].update(spec.get("values") or {})
    return text, cells


def _features(change: PlanChange) -> list[Feature]:
    feats = list(Feature.objects.filter(is_active=True))
    for f in feats:
        for field, value in (change.payload.get("features", {}).get(f.key) or {}).items():
            setattr(f, field, value)
    order = {g: i for i, g in enumerate(plans_v2.GROUPS)}
    return sorted(feats, key=lambda f: (order.get(f.group, 99), f.sort or 999, f.key))


def _amount(raw: str, currency: str) -> int | None:
    raw = (raw or "").strip().replace(",", "")
    if not raw:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise _Bad(f"{raw}: not a price.", "bad_price", "prices")
    if not value.is_finite() or value <= 0:
        raise _Bad(f"{raw}: a price above zero.", "bad_price", "prices")
    return fx.to_minor(value, currency)


def _read_form(request, change: PlanChange) -> dict:
    """The whole form -> a payload with differences from the database only."""
    plans, features = {}, {}
    feats = list(Feature.objects.filter(is_active=True))
    for plan in _plans():
        if f"t__{plan.slug}__name_en" not in request.POST:
            continue
        spec: dict = {k: request.POST.get(f"t__{plan.slug}__{k}", "").strip() for k in plan_changes.PLAN_TEXT}
        spec["benefits"] = [k.strip() for k in request.POST.get(f"t__{plan.slug}__benefits", "").split(",") if k.strip()]
        spec["highlight"] = f"t__{plan.slug}__highlight" in request.POST
        spec["is_public"] = f"t__{plan.slug}__is_public" in request.POST
        spec = {k: v for k, v in spec.items() if v != getattr(plan, k)}
        now = {pf.feature.key: pf.value_json for pf in plan.plan_features.select_related("feature")}
        values = {}
        for f in feats:
            name = f"v__{plan.slug}__{f.key}"
            if name in request.POST:
                value = parse_cell(f, request.POST[name])
                if value != now.get(f.key) or type(value) is not type(now.get(f.key)):
                    values[f.key] = value
        prices = []
        for interval, currency in PRICE_FIELDS:
            amount = _amount(request.POST.get(f"p__{plan.slug}__{interval}__{currency}", ""), currency)
            live = plan_changes._live_price(plan, interval, currency)
            if amount is not None and (live is None or live.amount != amount):
                prices.append({"interval": interval, "currency": currency, "amount": amount})
        spec.update({k: v for k, v in (("values", values), ("prices", prices)) if v})
        if spec:
            plans[plan.slug] = spec
    for f in feats:
        spec = {}
        for field in ("label_en", "label_ar", "group", "sort"):
            raw = request.POST.get(f"f__{f.key}__{field}")
            if raw is None:
                continue
            value = (int(raw) if raw.strip().isdigit() else 0) if field == "sort" else raw.strip()
            if value != getattr(f, field):
                spec[field] = value
        if spec:
            features[f.key] = spec
    return plan_changes.clean({"plans": plans, "features": features})


def _preview_cards(change: PlanChange) -> list[dict]:
    """The plan cards as the public page would show them, with lines that are switched off marked."""
    text, cells = _merged(change)
    feats = _features(change)
    state = sellable.states([f.key for f in feats])
    cards = []
    for plan in _plans():
        t = text[plan.slug]
        if plan.slug not in change.payload.get("plans", {}):
            continue
        lines = [{"en": f.label_en, "ar": f.label_ar or f.label_en, "value": cell_text(f, cells[plan.slug].get(f.key)),
                  "state": state[f.key], "bool": f.type == "bool"}
                 for f in feats if cells[plan.slug].get(f.key) not in (None, False, 0, "")]
        cards.append({**t, "slug": plan.slug, "lines": lines, "hidden": sum(x["state"] != sellable.LIVE for x in lines),
                      "prices": [f"{fx.to_major(a, c)} {c} / {i}" for (i, c), a in t["prices"].items() if a]})
    return cards


def list_view(request):
    if request.method == "POST":
        change = PlanChange.objects.create(title=(request.POST.get("title") or "").strip()[:160] or str(_("Plan changes")),
                                           created_by=request.user, payload={"plans": {}, "features": {}})
        return redirect("admin:pricing_change", pk=change.pk)
    changes = [plan_changes.refresh_status(c) for c in PlanChange.objects.select_related("created_by")[:50]]
    return render(request, "admin/payments/plan_changes.html", _ctx(request, _("Plan changes"), changes=changes))


def _act(request, change: PlanChange):
    action = request.POST.get("action", "save")
    reason = (request.POST.get("reason") or "").strip()
    S = PlanChange.Status
    if action == "save":
        if change.status != S.DRAFT:
            raise _Bad(str(_("Only a draft can be edited.")), "not_draft")
        change.payload = _read_form(request, change)
        change.title = (request.POST.get("title") or change.title).strip()[:160]
        change.save(update_fields=["payload", "title", "updated_at"])
        messages.success(request, _("Draft saved."))
        return
    if not reason:
        raise _Bad(str(_("A reason is required.")), "reason_required")
    if action == "publish":
        plan_changes.request_publish(change, user=request.user, reason=reason, confirm=request.POST.get("confirm", ""),
                                     request=request)
        messages.success(request, _("Sent for approval. If you are the only approver, you can approve it yourself "
                                    "after 10 minutes on the Approvals page."))
    elif action == "undo":
        kept = plan_changes.undo(change, user=request.user, reason=reason, request=request)["kept"]
        messages.success(request, _("The changes were undone."))
        if kept:
            messages.warning(request, _("Left as they are, because they changed after publishing: %s") % ", ".join(kept))
    elif action == "discard":
        if change.status != S.DRAFT:
            raise _Bad(str(_("Only a draft can be discarded.")), "not_draft")
        with transaction.atomic():
            change.status = S.DISCARDED
            change.save(update_fields=["status", "updated_at"])
            record_strict(request=request, action="pricing.plans_discard", target=f"plan_change:{change.pk}",
                          result="allowed", status_code=200, reason=reason[:500])
        messages.success(request, _("Draft discarded."))


def detail_view(request, pk):
    change = plan_changes.refresh_status(get_object_or_404(PlanChange, pk=pk))
    if request.method == "POST":
        try:
            _act(request, change)
        except _Bad as e:
            messages.error(request, e.message)
        except approvals.ApprovalError as e:
            messages.error(request, str(e))
        except AuditWriteFailed:
            messages.error(request, AUDIT_DOWN)
        return redirect("admin:pricing_change", pk=change.pk)
    draft = change.status == PlanChange.Status.DRAFT
    ctx = {"change": change, "draft": draft, "cards": _preview_cards(change),
           "impact": plan_changes.impact(change.payload), "costs": plan_changes.cost_check(change.payload),
           "diff": plan_changes.diff(change.payload) if change.status in ("draft", "waiting") else []}
    ctx["needs_confirm"] = any(c["level"] == "confirm" for c in ctx["costs"])
    if draft:
        text, cells = _merged(change)
        plans = _plans()
        feats = _features(change)
        state = sellable.states([f.key for f in feats])
        ctx["plans"] = [{"slug": p.slug, "audience": p.audience, **{k: v for k, v in text[p.slug].items() if k != "prices"},
                         "benefits": ", ".join(text[p.slug]["benefits"]),
                         "prices": [{"name": f"p__{p.slug}__{i}__{c}", "label": f"{i} {c}",
                                     "value": "" if text[p.slug]["prices"][(i, c)] is None
                                     else fx.to_major(text[p.slug]["prices"][(i, c)], c)} for i, c in PRICE_FIELDS]}
                        for p in plans]
        ctx["groups"] = GROUP_NAMES
        ctx["rows"] = [{"f": f, "state": state[f.key], "group_name": GROUP_NAMES.get(f.group, GROUP_NAMES["more"]),
                        "cells": [{"name": f"v__{p.slug}__{f.key}", "text": cell_text(f, cells[p.slug].get(f.key))}
                                  for p in plans]} for f in feats]
    return render(request, "admin/payments/plan_change.html", _ctx(request, change.title, **ctx))


register_admin_view, register_page = gated(register_admin_view, register_page,
                                           probe=table_probe("payments.PlanChange", "payments.Plan"))
register_admin_view("pricing-changes/", list_view, name="pricing_changes", permission=PERM)
register_admin_view("pricing-changes/<int:pk>/", detail_view, name="pricing_change", permission=PERM)
register_page("payments", title_en="Plan changes", title_ar="تعديل الباقات والأسعار", icon="edit_note",
              url_name="admin:pricing_changes", permission=PERM)
