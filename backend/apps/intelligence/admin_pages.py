"""
Django admin pages for AI (spec 01b, master spec section 11): "AI Model & API Key" and "AI usage".

The pages write through the same models and gateway the old console API used (config_views.py). Every change needs
the `ai.config` role, a reason, a recent authenticator code (step-up) and leaves an AuditEvent row in the same
transaction. The API key is write-only: it is read from the POST body once, stored encrypted by the model, and never
placed in a template context, a message, a log line, an audit row or an export.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q, Sum
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from apps.accounts import mfa
from apps.core.admin_gates import gated, table_probe
from apps.core.admin_upgrade import register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record, record_strict
from apps.intelligence import gateway, pricing
from apps.intelligence.config_views import PRODUCT_AREAS, PROVIDERS, TASKS, _budget_row, _check_provider_fields, _key_source
from apps.intelligence.gateway import budget as gw_budget
from apps.intelligence.gateway.sanitize import scrub
from apps.intelligence.models import (
    AI_TASKS, AIBudget, AIGatewayConfig, AIModelPrice, AIModelRoute, AIProviderCredential, AIUsage,
)

logger = logging.getLogger(__name__)

PERMISSION = "ai.config"
CONFIG_TEMPLATE = "admin/intelligence/ai_config.html"
USAGE_TEMPLATE = "admin/intelligence/ai_usage.html"


# ── helpers ───────────────────────────────────────────────────────────────────
def _step_up_ok(request) -> bool:
    """The check the old AI config API used (mfa.RequiresStepUp). A code typed on the form opens the window."""
    if mfa.RequiresStepUp().has_permission(request, None):
        return True
    code = str(request.POST.get("otp_code") or "").strip()
    device = mfa.get_device(request.user)
    if code and device is not None and device.confirmed:
        result = mfa.verify_code(device, code, request=request, context="step_up")
        if result.ok:
            device.refresh_from_db()
            mfa.open_step_up(device)
            return True
    return False


def _post_key(request) -> str:
    return str(request.POST.get("api_key") or "").strip()


def _clean(text: str, key: str = "") -> str:
    return scrub(text, (key,), limit=500) if text else ""


def _decimal(raw, *, lo=None, hi=None, allow_blank=True):
    raw = str(raw if raw is not None else "").strip()
    if raw == "":
        if allow_blank:
            return None
        raise ValueError(_("A number is required."))
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(_("Enter a valid number.")) from exc
    if not value.is_finite():  # NaN and Infinity parse but cannot be compared
        raise ValueError(_("Enter a valid number."))
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        raise ValueError(_("The number is out of range."))
    return value


def _int(raw, *, lo, hi):
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(_("Enter a whole number.")) from exc
    if not lo <= value <= hi:
        raise ValueError(_("The number is out of range."))
    return value


def _fail(request, text: str):
    messages.error(request, text)
    return False


def _audit(request, action, target, reason, before=None, after=None):
    record_strict(request=request, action=action, target=target[:300], result="allowed", status_code=200,
                  reason=reason[:500], before=before, after=after)


# ── page data (real queries only) ─────────────────────────────────────────────
def credential_rows():
    rows = []
    for c in AIProviderCredential.objects.select_related("created_by").order_by("provider", "label"):
        rows.append({
            "id": c.pk, "provider": c.provider, "provider_label": c.get_provider_display(), "label": c.label,
            "base_url": c.base_url, "last4": c.key_last4, "has_key": bool(c.key_last4), "is_active": c.is_active,
            "rotated_at": c.rotated_at, "updated_at": c.updated_at,
            "history": [{"last4": h.get("last4", ""), "at": h.get("at", "")}
                        for h in reversed(list(c.rotation_history or [])[-10:])],
        })
    return rows


def route_rows():
    table = pricing.prices_in_force()  # one query for every route's price
    return [{"id": r.pk, "task": r.task, "task_label": r.get_task_display(), "credential": r.credential,
             "provider": r.credential.provider, "model_id": r.model_id, "temperature": r.temperature,
             "max_tokens": r.max_tokens, "timeout_s": r.timeout_s, "retries": r.retries,
             "fallback": r.fallback_route, "is_active": r.is_active,
             "price_source": pricing.route_costs(r.credential.provider, r.model_id, r.cost_in_per_1k,
                                                 r.cost_out_per_1k, table)[2]}
            for r in AIModelRoute.objects.select_related("credential", "fallback_route").order_by("task", "-is_active")]


def _price_row(p):
    return {"id": p.pk, "provider": p.provider, "model_id": p.model_id, "input_per_1m": str(p.input_per_1m),
            "output_per_1m": str(p.output_per_1m),
            "cache_read_per_1m": None if p.cache_read_per_1m is None else str(p.cache_read_per_1m),
            "cache_write_per_1m": None if p.cache_write_per_1m is None else str(p.cache_write_per_1m),
            "batch_discount": str(p.batch_discount), "effective_from": p.effective_from.isoformat(),
            "source_url": p.source_url, "owner_to_confirm": p.owner_to_confirm}


def price_rows():
    return [_price_row(p) for p in AIModelPrice.objects.all()]


def _price_to_edit(request):
    """The row named by ?edit_price=<id>, to fill the price form (same day = the same row is updated)."""
    raw = str(request.GET.get("edit_price") or "")
    if not (raw.isascii() and raw.isdigit()):  # "²" passes isdigit() but int() refuses it
        return None
    row = AIModelPrice.objects.filter(pk=int(raw)).first()
    return _price_row(row) if row else None


def active_source() -> dict:
    """01b-2.4: which key serves AI right now. Per task: an admin route, or the environment fallback."""
    cfg = _key_source()
    active = {r.task: r for r in AIModelRoute.objects.select_related("credential").filter(is_active=True)}
    per_task = []
    for task, label in AI_TASKS:
        r = active.get(task)
        if cfg["gateway_enabled"] and r is not None and r.credential.is_active:
            c = r.credential
            per_task.append({"task": label, "source": "admin", "detail": f"{c.get_provider_display()} / {r.model_id}"
                             + (f" (...{c.key_last4})" if c.key_last4 else "")})
        else:
            per_task.append({"task": label, "source": "env", "detail": _("Server environment (Bedrock)")})
    return {"gateway_enabled": cfg["gateway_enabled"], "environment": cfg["legacy_credentials"], "per_task": per_task}


def status_cards():
    """01b-5.1: per AI feature: flag, model in use, last success, error rate over 24 h."""
    from apps.core.models import FeatureFlag

    now = timezone.now()
    flags = {f.key: f.is_enabled for f in FeatureFlag.objects.all()}
    day = now - timedelta(hours=24)
    recent = {r["feature"]: r for r in AIUsage.objects.filter(created_at__gte=day).values("feature").annotate(
        total=Count("id"), bad=Count("id", filter=Q(ok=False)))}
    cards = []
    for row in AIUsage.objects.values("feature").annotate(last=Max("created_at")).order_by("feature"):
        feat = row["feature"]
        last_ok = AIUsage.objects.filter(feature=feat, ok=True).order_by("-created_at").first()
        r = recent.get(feat)
        total = r["total"] if r else 0
        cards.append({"feature": feat or "-", "enabled": flags.get(feat), "model": last_ok.model_id if last_ok else "",
                      "provider": last_ok.provider if last_ok else "", "last_success": last_ok.created_at if last_ok else None,
                      "calls_24h": total,
                      "error_rate": round(100 * r["bad"] / total, 1) if r and total else None})
    return cards


LEVER_LABELS = {
    "ai_prompt_cache": (gettext_noop("Prompt caching"), "prompt_cache"),
    "ai_semantic_cache": (gettext_noop("Semantic answer cache"), "semantic_cache"),
    "ai_auto_route": (gettext_noop("Auto route text tasks to the cheapest model"), "auto_route"),
    "ai_batch_jobs": (gettext_noop("Batch AI jobs"), "batch"),
}


def lever_rows():
    """Spec 13 R5: each switch with its measured/estimated saving over the last 30 days."""
    from apps.core.flags import is_enabled
    from apps.intelligence import levers

    totals = levers.savings()
    rows = [{"key": key, "label": _(label), "enabled": is_enabled(key, default=False),
             "saving": totals[saving_key],
             "potential": totals.get(f"{saving_key}_potential", Decimal(0)), "toggle": True}
            for key, (label, saving_key) in LEVER_LABELS.items()]
    rows.append({"key": "", "label": _("Per-task max tokens"), "enabled": True,
                 "saving": totals["max_tokens"], "potential": Decimal(0), "toggle": False})
    return rows


# ── write handlers: each returns True when something was saved ────────────────
def _toggle_lever(request, reason):
    from apps.core.models import FeatureFlag

    key = request.POST.get("lever")
    if key not in LEVER_LABELS:
        return _fail(request, _("Choose a cost lever."))
    enabled = request.POST.get("enabled") == "1"
    label = LEVER_LABELS[key][0]
    with transaction.atomic():
        # get_or_create absorbs the race where two admins create the missing row at once
        FeatureFlag.objects.get_or_create(key=key, defaults={"label": label, "description": label,
                                                            "category": "ai", "is_enabled": False})
        flag = FeatureFlag.objects.select_for_update().get(key=key)
        before = bool(flag.is_enabled)
        flag.is_enabled = enabled
        flag.save(update_fields=["is_enabled"])
        _audit(request, "ai.lever.set", f"ai-lever:{key}", reason,
               {"enabled": before}, {"enabled": flag.is_enabled})
    import importlib

    importlib.import_module("apps.intelligence.gateway.resolve").invalidate()
    messages.success(request, _("Cost lever updated."))
    return True


def _save_max_tokens(request, reason):
    route = AIModelRoute.objects.filter(pk=request.POST.get("route_id") or 0, is_active=True).first()
    if route is None:
        return _fail(request, _("Choose an active route."))
    raw = str(request.POST.get("max_tokens") or "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError:
            return _fail(request, _("Max tokens must be a whole number."))
        if not 1 <= value <= 32000:
            return _fail(request, _("Max tokens must be between 1 and 32000."))
    else:
        value = None
    with transaction.atomic():
        before = route.max_tokens
        route.max_tokens = value
        route.save(update_fields=["max_tokens", "updated_at"])
        _audit(request, "ai.route.max_tokens", f"ai-route:{route.pk}", reason,
               {"max_tokens": before}, {"max_tokens": value})
    import importlib

    importlib.import_module("apps.intelligence.gateway.resolve").invalidate()
    messages.success(request, _("Route max tokens saved."))
    return True


def _toggle_gateway(request, reason):
    enabled = request.POST.get("enabled") == "1"
    with transaction.atomic():
        cfg = AIGatewayConfig.get()
        before = cfg.enabled
        cfg.enabled, cfg.updated_by = enabled, request.user
        cfg.save()
        _audit(request, "ai.gateway.enabled", "ai-gateway", reason, {"enabled": before}, {"enabled": enabled})
    messages.success(request, _("The AI gateway is now on.") if enabled else _("The AI gateway is now off."))
    return True


def _decimal_in(raw, low, high):
    """A Decimal within [low, high], or None."""
    try:
        value = Decimal(str(raw or "").strip())
    except (InvalidOperation, ValueError):
        return None
    return value if value.is_finite() and low <= value <= high else None


def _save_alert_thresholds(request, reason):
    """Spec 13 R7: the numbers behind the anomaly and margin alerts. Same guards as every write here."""
    p = request.POST
    multiplier = _decimal_in(p.get("anomaly_multiplier"), Decimal("1.5"), Decimal("100"))
    min_usd = _decimal_in(p.get("anomaly_min_usd"), Decimal("0"), Decimal("100000"))
    margin = _decimal_in(p.get("margin_alert_pct"), Decimal("0"), Decimal("100"))
    if multiplier is None:
        return _fail(request, _("The spend multiplier must be a number from 1.5 to 100."))
    if min_usd is None:
        return _fail(request, _("The smallest spend to alert on must be a number from 0 to 100000."))
    if margin is None:
        return _fail(request, _("The margin alert must be a number from 0 to 100 (0 turns it off)."))
    # the audit row must hold what the database will hold: round to the columns' decimal places first
    multiplier, min_usd, margin = (multiplier.quantize(Decimal("0.01")), min_usd.quantize(Decimal("0.01")),
                                   margin.quantize(Decimal("0.1")))
    with transaction.atomic():
        cfg = AIGatewayConfig.get()
        before = {"anomaly_multiplier": str(cfg.anomaly_multiplier), "anomaly_min_usd": str(cfg.anomaly_min_usd),
                  "margin_alert_pct": str(cfg.margin_alert_pct)}
        cfg.anomaly_multiplier, cfg.anomaly_min_usd, cfg.margin_alert_pct = multiplier, min_usd, margin
        cfg.updated_by = request.user
        # only these columns: a concurrent change of `enabled` or `no_pii_mode` must not be overwritten
        cfg.save(update_fields=["anomaly_multiplier", "anomaly_min_usd", "margin_alert_pct", "updated_by",
                                "updated_at"])
        _audit(request, "ai.alert_thresholds", "ai-gateway", reason, before,
               {"anomaly_multiplier": str(multiplier), "anomaly_min_usd": str(min_usd),
                "margin_alert_pct": str(margin)})
    messages.success(request, _("Alert thresholds saved."))
    return True


def _toggle_no_pii(request, reason):
    """SEC-24: the 'no PII to the model' mode. Same guards as every write here: ai.config, step-up, reason, audit."""
    enabled = request.POST.get("no_pii_mode") == "1"
    with transaction.atomic():
        cfg = AIGatewayConfig.get()
        before = cfg.no_pii_mode
        cfg.no_pii_mode, cfg.updated_by = enabled, request.user
        cfg.save()
        _audit(request, "ai.no_pii_mode", "ai-gateway", reason, {"no_pii_mode": before}, {"no_pii_mode": enabled})
    messages.success(request, _("No-PII mode is now on.") if enabled else _("No-PII mode is now off."))
    return True


def _test_result_for_form(request, provider, model, key, base_url):
    result = gateway.test_connection(provider=provider, model_id=model, api_key=key, base_url=base_url)
    result["error"] = _clean(result.get("error", ""), key)
    return result


def _save_credential(request, reason, ctx):
    key = _post_key(request)
    cred_id = request.POST.get("cred_id") or ""
    cred = AIProviderCredential.objects.filter(pk=cred_id).first() if cred_id else None
    if cred_id and cred is None:
        return _fail(request, _("This credential does not exist."))
    provider = request.POST.get("provider") if cred is None else cred.provider
    base_url = str(request.POST.get("base_url", cred.base_url if cred else "") or "").strip()
    body = {"provider": provider, "base_url": base_url}
    if (msg := _check_provider_fields(body, partial=cred is not None)):
        return _fail(request, msg)
    if provider not in PROVIDERS:
        return _fail(request, _("Choose a provider."))
    label = str(request.POST.get("label", cred.label if cred else "") or "").strip()
    if not label or len(label) > 80:
        return _fail(request, _("A label of 1 to 80 characters is required."))
    if cred is None and provider != "bedrock" and not key and not base_url.startswith("http://localhost"):
        return _fail(request, _("An API key is required for this provider."))
    is_active = request.POST.get("is_active") == "on"
    if key and request.POST.get("save_anyway") != "on":  # 01b-3.2: a failed test blocks the save
        model = str(request.POST.get("test_model_id") or "").strip()
        if not model:
            return _fail(request, _("Give a model id to test the key with, or tick 'save anyway'."))
        result = _test_result_for_form(request, provider, model, key, base_url)
        ctx["test_result"] = result
        if not result["ok"]:
            return _fail(request, _("The test call failed, so nothing was saved. Fix the key or tick 'save anyway'."))
    try:
        with transaction.atomic():
            if cred is None:
                cred = AIProviderCredential(provider=provider, created_by=request.user)
                before = None
            else:
                cred = AIProviderCredential.objects.select_for_update().get(pk=cred.pk)
                before = {"label": cred.label, "base_url": cred.base_url, "is_active": cred.is_active,
                          "key_last4": cred.key_last4}
            cred.label, cred.base_url, cred.is_active = label, base_url, is_active
            if key:
                cred.set_key(key, request.user)
            cred.save()
            _audit(request, "ai.credential.update" if before else "ai.credential.create", f"ai-credential:{cred.pk}",
                   reason, before, {"provider": provider, "label": label, "base_url": base_url, "is_active": is_active,
                                    "key_last4": cred.key_last4, "key_replaced": bool(key)})
    except IntegrityError:
        return _fail(request, _("Could not save. Try again."))
    messages.success(request, _("Credential saved."))
    return True


def _delete_credential(request, reason):
    with transaction.atomic():
        cred = AIProviderCredential.objects.select_for_update().filter(pk=request.POST.get("cred_id") or 0).first()
        if cred is None:
            return _fail(request, _("This credential does not exist."))
        if cred.routes.exists():
            return _fail(request, _("Remove the routes that use this credential first."))
        # Spec 6.4: deleting an AI key needs a second person. The key stays until they approve.
        from apps.core import admin_sensitive

        if admin_sensitive.request_ai_credential_delete(request, cred, reason) is None:
            return _fail(request, _("You cannot request this action."))
    messages.success(request, _("The deletion was sent to a second approver. The key stays until it is approved."))
    return True


def _route_row(r):
    return {"task": r.task, "credential_id": r.credential_id, "model_id": r.model_id, "temperature": r.temperature,
            "max_tokens": r.max_tokens, "timeout_s": r.timeout_s, "retries": r.retries,
            "fallback_route_id": r.fallback_route_id, "is_active": r.is_active}


def _save_route(request, reason):
    p = request.POST
    task = p.get("task")
    if task not in TASKS:
        return _fail(request, _("Choose a task."))
    cred = AIProviderCredential.objects.filter(pk=p.get("credential_id") or 0).first()
    if cred is None:
        return _fail(request, _("Choose a credential."))
    model_id = str(p.get("model_id") or "").strip()
    if not model_id or len(model_id) > 200:
        return _fail(request, _("A model id is required."))
    try:
        temperature = _decimal(p.get("temperature"), lo=0, hi=2)
        max_tokens = None if not str(p.get("max_tokens") or "").strip() else _int(p.get("max_tokens"), lo=1, hi=200000)
        timeout_s = _int(p.get("timeout_s") or 30, lo=1, hi=600)
        retries = _int(p.get("retries") or 1, lo=0, hi=5)
        cost_in = _decimal(p.get("cost_in_per_1k") or "0", lo=0, hi=1000, allow_blank=False)
        cost_out = _decimal(p.get("cost_out_per_1k") or "0", lo=0, hi=1000, allow_blank=False)
    except ValueError as exc:
        return _fail(request, str(exc))
    active = p.get("is_active") == "on"
    if active and not pricing.has_price(cred.provider, model_id, cost_in, cost_out):
        # spec 13 R3: no active route without a price
        return _fail(request, _("This model has no price. Add it to the model price list, or enter the route's "
                                "cost per 1000 tokens, before you make the route active."))
    try:
        with transaction.atomic():
            route = AIModelRoute.objects.select_for_update().filter(pk=p.get("route_id")).first() \
                if p.get("route_id") else None
            before = _route_row(route) if route else None
            fb = None
            if p.get("fallback_route_id"):
                fb = AIModelRoute.objects.filter(pk=p["fallback_route_id"]).first()
                if fb is None or (route and fb.pk == route.pk):
                    return _fail(request, _("The fallback route is not valid."))
            if route is None:
                route = AIModelRoute(is_active=False)
            route.task, route.credential, route.model_id = task, cred, model_id
            route.temperature = None if temperature is None else float(temperature)
            route.max_tokens, route.timeout_s, route.retries = max_tokens, timeout_s, retries
            route.cost_in_per_1k, route.cost_out_per_1k, route.fallback_route = cost_in, cost_out, fb
            if active:  # one active route per task: the new one replaces the old one
                AIModelRoute.objects.filter(task=task, is_active=True).exclude(pk=route.pk).update(is_active=False)
            route.is_active = active
            route.save()
            _audit(request, "ai.route.save", f"ai-route:{route.pk} {task}", reason, before, _route_row(route))
    except IntegrityError:
        return _fail(request, _("Another route for this task is active. Try again."))
    messages.success(request, _("Model route saved."))
    return True


def _delete_route(request, reason):
    with transaction.atomic():
        r = AIModelRoute.objects.select_for_update().filter(pk=request.POST.get("route_id") or 0).first()
        if r is None:
            return _fail(request, _("This route does not exist."))
        info, pk = {"task": r.task, "model_id": r.model_id}, r.pk
        AIModelRoute.objects.filter(fallback_route_id=pk).update(fallback_route=None)
        r.delete()
        _audit(request, "ai.route.delete", f"ai-route:{pk}", reason, info, None)
    messages.success(request, _("Model route deleted."))
    return True


def _save_budget(request, reason):
    p = request.POST
    scope = p.get("scope")
    if scope not in ("global", "feature", "plan", "user_daily"):
        return _fail(request, _("Choose a budget scope."))
    key = str(p.get("feature_key") or "").strip()[:60] if scope != "global" else ""
    if scope == "feature" and not key:
        return _fail(request, _("A feature key is required for a feature budget."))
    if scope == "plan" and not key:
        return _fail(request, _("A plan slug is required for a plan budget."))
    if scope == "user_daily" and not key:
        return _fail(request, _("A user id is required for a user daily budget."))
    if scope == "user_daily":
        from django.contrib.auth import get_user_model

        if (not key.isascii() or not key.isdigit() or len(key) > 18
                or not get_user_model().objects.filter(pk=int(key)).exists()):
            return _fail(request, _("Enter the id of an existing user."))
    if scope == "plan":
        from apps.payments.models_catalogue import Plan

        if not Plan.objects.filter(slug=key).exists():
            return _fail(request, _("Enter the slug of an existing plan."))
    try:
        limit = _decimal(p.get("monthly_limit_usd"), lo=0, hi=10_000_000, allow_blank=scope == "user_daily")
        daily = _decimal(p.get("daily_limit_usd"), lo=0, hi=10_000_000)
    except ValueError as exc:
        return _fail(request, str(exc))
    if scope == "user_daily" and daily is None:
        return _fail(request, _("A daily limit is required for a user daily budget."))
    if limit is None:
        limit = 0
    if daily is not None and limit and daily > limit:
        return _fail(request, _("The daily limit cannot be above the monthly limit."))
    hard = p.get("hard_stop") == "on"
    with transaction.atomic():
        existing = AIBudget.objects.filter(scope=scope, feature_key=key).first()
        before = _budget_row(existing) if existing else None
        b, _created = AIBudget.objects.update_or_create(
            scope=scope, feature_key=key,
            defaults={"monthly_limit_usd": limit, "daily_limit_usd": daily, "hard_stop": hard})
        _audit(request, "ai.budget.set", f"ai-budget:{scope}:{key}", reason, before, _budget_row(b))
    messages.success(request, _("Budget saved."))
    return True


def _delete_budget(request, reason):
    with transaction.atomic():
        b = AIBudget.objects.select_for_update().filter(pk=request.POST.get("budget_id") or 0).first()
        if b is None:
            return _fail(request, _("This budget does not exist."))
        info = {"scope": b.scope, "feature_key": b.feature_key, "monthly_limit_usd": str(b.monthly_limit_usd)}
        pk = b.pk
        b.delete()
        _audit(request, "ai.budget.delete", f"ai-budget:{pk}", reason, info, None)
    messages.success(request, _("Budget deleted."))
    return True


def _save_price(request, reason):
    """Spec 13 R3: add or change one model price (USD per million tokens). Same day + model = the same row."""
    from datetime import date

    p = request.POST
    provider = p.get("provider")
    if provider not in dict(AIProviderCredential.PROVIDERS):
        return _fail(request, _("Choose a provider."))
    model_id = str(p.get("model_id") or "").strip()
    if not model_id or len(model_id) > 200:
        return _fail(request, _("A model id is required."))
    try:
        cin = _decimal(p.get("input_per_1m"), lo=0, hi=100000, allow_blank=False)
        cout = _decimal(p.get("output_per_1m"), lo=0, hi=100000, allow_blank=False)
        cread = _decimal(p.get("cache_read_per_1m"), lo=0, hi=100000)
        cwrite = _decimal(p.get("cache_write_per_1m"), lo=0, hi=100000)
        batch = _decimal(p.get("batch_discount") or "0", lo=0, hi=1, allow_blank=False)
    except ValueError as exc:
        return _fail(request, str(exc))
    if not (cin or cout):
        return _fail(request, _("A price of 0 for both input and output is not a price."))
    raw_day = str(p.get("effective_from") or "").strip()
    try:
        day = date.fromisoformat(raw_day) if raw_day else timezone.localdate()
    except ValueError:
        return _fail(request, _("Enter the date as YYYY-MM-DD."))
    url = str(p.get("source_url") or "").strip()
    if url and (not url.startswith("https://") or len(url) > 300):
        return _fail(request, _("The source link must start with https://."))
    try:
        with transaction.atomic():
            existing = AIModelPrice.objects.select_for_update().filter(
                provider=provider, model_id=model_id, effective_from=day).first()
            before = _price_row(existing) if existing else None
            row, _created = AIModelPrice.objects.update_or_create(
                provider=provider, model_id=model_id, effective_from=day,
                defaults={"input_per_1m": cin, "output_per_1m": cout, "cache_read_per_1m": cread,
                          "cache_write_per_1m": cwrite, "batch_discount": batch, "source_url": url,
                          "owner_to_confirm": p.get("owner_to_confirm") == "on"})
            row.refresh_from_db()  # the audit shows the stored (rounded) values
            _audit(request, "ai.price.save", f"ai-price:{provider}:{model_id}:{day}", reason, before,
                   _price_row(row))
    except IntegrityError:
        return _fail(request, _("Someone else saved this price at the same time. Try again."))
    messages.success(request, _("Model price saved."))
    return True


def _run_test(request, ctx):
    """01b-3.1: a live minimal call through the gateway test service. Needs step-up like the old API (it spends money)."""
    p = request.POST
    key = _post_key(request)
    model = str(p.get("model_id") or "").strip()
    if not model:
        return _fail(request, _("Give a model id to test."))
    cred = AIProviderCredential.objects.filter(pk=p.get("credential_id") or 0).first()
    if cred is not None:
        provider, base_url, key = cred.provider, cred.base_url, (key or cred.api_key or "")
    else:
        provider, base_url = str(p.get("provider") or ""), str(p.get("base_url") or "").strip()
        if provider not in PROVIDERS:
            return _fail(request, _("Choose a provider."))
    result = gateway.test_connection(provider=provider, model_id=model, api_key=key, base_url=base_url)
    result["error"] = _clean(result.get("error", ""), key)
    ctx["test_result"] = result
    record(request=request, action="ai.credential.test", target=f"ai-provider:{provider}", result="allowed",
           status_code=200, reason=f"ok={result['ok']} model={model}"[:500])
    (messages.success if result["ok"] else messages.error)(
        request, _("Connection works.") if result["ok"] else _("The test call failed."))
    return True


def _run_route_tests(request, ctx):
    task = str(request.POST.get("task") or "")
    if task and task not in TASKS:
        return _fail(request, _("Choose a task."))
    results = gateway.test_routes(task)
    for r in results:
        r["error"] = _clean(r.get("error", ""))
    ctx["route_results"] = results
    record(request=request, action="ai.route.test", target=f"ai-routes:{task or 'all'}", result="allowed",
           status_code=200, reason=f"ok={sum(1 for r in results if r['ok'])}/{len(results)}"[:500])
    return True


def redaction_rows():
    from apps.intelligence.gateway import redaction as red

    rows = []
    for key, label in AIProviderCredential.PROVIDERS:
        on = set(red.policy_for(key))
        rows.append({"provider": key, "label": label,
                     "classes": [{"key": k, "label": _(v), "on": k in on} for k, v in red.CLASSES.items()]})
    return rows


def _save_redaction(request, reason):
    """Spec 11.1: the PII classes stripped before text goes to one provider."""
    from apps.intelligence.gateway import redaction as red
    from apps.intelligence.models import AIRedactionPolicy

    provider = request.POST.get("provider")
    if provider not in dict(AIProviderCredential.PROVIDERS):
        return _fail(request, _("Choose a provider."))
    chosen = [c for c in request.POST.getlist("classes") if c in red.CLASSES]
    with transaction.atomic():
        row = AIRedactionPolicy.objects.filter(provider=provider).first()
        before = list(row.classes) if row else []
        AIRedactionPolicy.objects.update_or_create(provider=provider,
                                                   defaults={"classes": chosen, "updated_by": request.user})
        _audit(request, "ai.redaction.save", f"ai-redaction:{provider}", reason, {"classes": before},
               {"classes": chosen})
    messages.success(request, _("Data-sharing policy saved."))
    return True


WRITE_ACTIONS = {
    "save_redaction": _save_redaction, "toggle_lever": _toggle_lever, "save_max_tokens": _save_max_tokens,
    "toggle_gateway": _toggle_gateway, "toggle_no_pii": _toggle_no_pii, "delete_credential": _delete_credential, "save_route": _save_route,
    "delete_route": _delete_route, "save_budget": _save_budget, "delete_budget": _delete_budget,
    "save_price": _save_price, "save_alert_thresholds": _save_alert_thresholds,
}


# ── views ─────────────────────────────────────────────────────────────────────
def _config_context(request, ctx):
    cfg = AIGatewayConfig.get()
    base = {
        **admin.site.each_context(request), "title": _("AI Model & API Key"),
        "source": active_source(), "credentials": credential_rows(), "routes": route_rows(),
        "budgets": [_budget_row(b) for b in AIBudget.objects.all()], "prices": price_rows(),
        "price_edit": _price_to_edit(request),
        "tasks": AI_TASKS, "providers": AIProviderCredential.PROVIDERS, "cards": status_cards(),
        "redaction": redaction_rows(), "levers": lever_rows(), "gateway_on": cfg.enabled, "alert_cfg": cfg,
        "no_pii_on": cfg.no_pii_mode, "stepup_needed": mfa.mfa_required_setting(),
        "feature_keys": sorted({k for feats in PRODUCT_AREAS.values() for k in feats}),
    }
    return {**base, **ctx}


def ai_config_view(request):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    ctx: dict = {}
    if request.method == "POST":
        action = request.POST.get("action", "")
        reason = _clean(str(request.POST.get("reason") or "").strip(), _post_key(request))
        needs_reason = action != "test_routes" and action != "test_connection"
        if not _step_up_ok(request):
            messages.error(request, _("Confirm with your authenticator code first, then try again."))
        elif needs_reason and not reason:
            messages.error(request, _("A reason is required."))
        else:
            try:
                if action == "save_credential":
                    saved = _save_credential(request, reason, ctx)
                elif action == "test_connection":
                    saved = _run_test(request, ctx)
                elif action == "test_routes":
                    saved = _run_route_tests(request, ctx)
                elif action in WRITE_ACTIONS:
                    saved = WRITE_ACTIONS[action](request, reason)
                else:
                    saved = _fail(request, _("Unknown action."))
            except AuditWriteFailed:
                saved = _fail(request, _("The change was not saved because the audit log could not be written. "
                                         "Try again."))
            if saved and not ctx:
                return redirect(reverse("admin:ai_config"))
        if ctx:  # a test result is shown on the same page (never redirected, so it is not lost)
            return render(request, CONFIG_TEMPLATE, _config_context(request, ctx))
        return redirect(reverse("admin:ai_config"))
    return render(request, CONFIG_TEMPLATE, _config_context(request, ctx))


def _user_label(u):
    return getattr(u, "email", "") or str(u.pk)


def usage_context(request, days: int) -> dict:
    """01b-4.3: usage per feature and per user, with the remaining budget."""
    from django.contrib.auth import get_user_model

    since = timezone.now() - timedelta(days=days)
    qs = AIUsage.objects.filter(created_at__gte=since)
    agg = dict(calls=Count("id"), tokens_in=Sum("tokens_in"), tokens_out=Sum("tokens_out"), cost=Sum("cost_usd"),
               errors=Count("id", filter=Q(ok=False)))
    budgets = {(b.scope, b.feature_key): b for b in AIBudget.objects.all()}
    by_feature = []
    for r in qs.values("feature").annotate(**agg).order_by("-calls"):
        b = budgets.get(("feature", r["feature"]))
        row = {**r, "feature": r["feature"] or "-", "budget": None, "remaining": None}
        if b is not None:
            info = _budget_row(b)
            row["budget"], row["remaining"] = info["monthly_limit_usd"], info["remaining_usd"]
        by_feature.append(row)
    users = {u.pk: u for u in get_user_model().objects.filter(
        pk__in=qs.exclude(user__isnull=True).values("user_id").distinct()[:500])}
    by_user = [{**r, "email": _user_label(users[r["user_id"]]) if r["user_id"] in users else str(r["user_id"])}
               for r in qs.exclude(user__isnull=True).values("user_id").annotate(**agg).order_by("-calls")[:25]]
    glob = budgets.get(("global", ""))
    return {
        **admin.site.each_context(request), "title": _("AI usage and budgets"), "days": days,
        "by_feature": by_feature, "by_user": by_user, "cards": status_cards(),
        "global_budget": _budget_row(glob) if glob else None,
        "month_spend": gw_budget.month_spend(),
        "usage_list_url": reverse("admin:intelligence_aiusage_changelist"),
    }


COSTS_TEMPLATE = "admin/intelligence/ai_costs.html"


def costs_context(request, days: int) -> dict:
    """Spec 13 R2: cost per user (top 20), feature, task, model and plan, from AICostDaily."""
    from django.contrib.auth import get_user_model

    from apps.intelligence.costs import breakdown

    until = timezone.now().date()
    data = breakdown(until - timedelta(days=days - 1), until)
    users = {u.pk: u for u in get_user_model().objects.filter(
        pk__in=[r["user_id"] for r in data["by_user"] if r["user_id"]])}

    def rows(items, key, label=None):
        return [{**r, "name": (label(r) if label else r[key])} for r in items]

    blocks = [
        {"title": _("Top 20 users by cost"), "label": _("User"),
         "rows": rows(data["by_user"], "user_id",
                      lambda r: _user_label(users[r["user_id"]]) if r["user_id"] in users
                      else (_("Staff or system") if not r["user_id"] else str(r["user_id"])))},
        {"title": _("Cost per plan"), "label": _("Plan"),
         "rows": rows(data["by_plan"], "plan", lambda r: r["plan"] or _("No plan"))},
        {"title": _("Cost per feature"), "label": _("Feature"), "rows": rows(data["by_feature"], "feature")},
        {"title": _("Cost per task"), "label": _("Task"), "rows": rows(data["by_task"], "task")},
        {"title": _("Cost per model"), "label": _("Model"), "rows": rows(data["by_model"], "model_id")},
    ]
    from apps.intelligence import costs as ai_costs

    try:
        margins = ai_costs.plan_margin(data["since"], data["until"])
    except Exception:
        logger.warning("ai_cost_margin_failed", exc_info=True)
        margins = []
    return {**admin.site.each_context(request), "title": _("AI cost centre"), "days": days, "data": data,
            "blocks": blocks, "margins": margins}


def ai_costs_view(request):
    try:
        days = max(1, min(int(request.GET.get("days", 30)), 366))
    except ValueError:
        days = 30
    return render(request, COSTS_TEMPLATE, costs_context(request, days))


def ai_usage_view(request):
    try:
        days = max(1, min(int(request.GET.get("days", 30)), 366))
    except ValueError:
        days = 30
    return render(request, USAGE_TEMPLATE, usage_context(request, days))


# Gate (spec 01 req 1.2): the old "ai" module had no flag; probe = the gateway config tables answer.
register_admin_view, register_page = gated(register_admin_view, register_page,
                                           probe=table_probe("intelligence.AIGatewayConfig", "intelligence.AIModelRoute",
                                                             "intelligence.AIUsage"))
register_admin_view("ai-config/", ai_config_view, name="ai_config", permission=PERMISSION)
register_admin_view("ai-usage/", ai_usage_view, name="ai_usage", permission=PERMISSION)
register_admin_view("ai-costs/", ai_costs_view, name="ai_costs", permission=PERMISSION)
register_page("ai", title_en="AI Model & API Key", title_ar="موديل الذكاء الاصطناعي ومفتاح الـAPI",
              icon="key", url_name="admin:ai_config", permission=PERMISSION)
register_page("ai", title_en="AI usage and budgets", title_ar="استهلاك الذكاء الاصطناعي والميزانيات",
              icon="monitoring", url_name="admin:ai_usage", permission=PERMISSION)
register_page("ai", title_en="AI cost centre", title_ar="مركز تكلفة الذكاء الاصطناعي",
              icon="payments", url_name="admin:ai_costs", permission=PERMISSION)

from . import admin_ai2_pages  # noqa: E402,F401  (AI evaluation set and assistant history pages)
