"""
Spec 01b task 3: admin API for "AI Model & API Key". Permission `ai.config` (Super Admin) + MFA + step-up on writes.

GET    /admin-api/ai-config/                    gateway switch, credentials (never a key), routes, budgets, key source
PUT    /admin-api/ai-config/enabled/            {enabled, reason}
POST   /admin-api/ai-config/credentials/        {provider, label, base_url?, api_key?, test_model_id?, save_anyway?, reason}
PUT    /admin-api/ai-config/credentials/<id>/   same fields, all optional; api_key REPLACES the stored key
DELETE /admin-api/ai-config/credentials/<id>/   {reason}
POST   /admin-api/ai-config/credentials/test/   {credential_id | provider+api_key+base_url, model_id}
POST   /admin-api/ai-config/credentials/test/   {routes: true} or {task}: live check per task route (latency, result)
POST   /admin-api/ai-config/routes/             {task, credential_id, model_id, ..., is_active, reason}
PUT    /admin-api/ai-config/routes/<id>/        partial
DELETE /admin-api/ai-config/routes/<id>/        {reason}
PUT    /admin-api/ai-config/budgets/            {scope, feature_key?, monthly_limit_usd, daily_limit_usd?, hard_stop, reason}
DELETE /admin-api/ai-config/budgets/<id>/       {reason}
GET    /admin-api/ai-config/usage/?days=30      per feature, per day, per user, status cards

The key is write-only. No answer, audit row, log line or error contains it (tests_ai_config.py injects a canary).
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac
from apps.core.role_views import _audit_down, _audited, _AuditWriteFailed, _body, _fail, _ok
from apps.intelligence import gateway
from apps.intelligence.gateway import budget as gw_budget
from apps.intelligence.models import (
    AI_TASKS, AIBudget, AIGatewayConfig, AIModelRoute, AIProviderCredential, AIUsage,
)

TASKS = {t for t, _ in AI_TASKS}
PROVIDERS = {p for p, _ in AIProviderCredential.PROVIDERS}


class _Perm:
    read = [rbac.HasAdminPermission("ai.config")]
    write = [rbac.HasAdminPermission("ai.config"), RequiresStepUp]


def _cred_row(c: AIProviderCredential) -> dict:
    return {
        "id": c.pk, "provider": c.provider, "label": c.label, "base_url": c.base_url,
        "has_key": bool(c.key_last4), "key_last4": c.key_last4, "is_active": c.is_active,
        "rotated_at": c.rotated_at.isoformat() if c.rotated_at else None,
        "rotation_history": [{"last4": h.get("last4"), "at": h.get("at")} for h in (c.rotation_history or [])][-10:],
        "updated_at": c.updated_at.isoformat(),
    }


def _route_row(r: AIModelRoute) -> dict:
    return {
        "id": r.pk, "task": r.task, "credential_id": r.credential_id, "provider": r.credential.provider,
        "model_id": r.model_id, "temperature": r.temperature, "max_tokens": r.max_tokens,
        "timeout_s": r.timeout_s, "retries": r.retries, "cost_in_per_1k": str(r.cost_in_per_1k),
        "cost_out_per_1k": str(r.cost_out_per_1k), "fallback_route_id": r.fallback_route_id,
        "is_active": r.is_active,
    }


def _budget_row(b: AIBudget) -> dict:
    from apps.intelligence.gateway import limits

    if b.scope in ("global", "feature"):
        spent = gw_budget.month_spend(None if b.scope == "global" else b.feature_key)
        today = gw_budget.day_spend(None if b.scope == "global" else b.feature_key)
        remaining = str(max(Decimal("0"), b.monthly_limit_usd - spent))
    elif b.scope == "user_daily" and b.feature_key.isdigit():
        spent, today = limits.user_month_spend(int(b.feature_key)), limits.user_day_spend(int(b.feature_key))
        remaining = str(max(Decimal("0"), b.monthly_limit_usd - spent)) if b.monthly_limit_usd else ""
    else:
        # a plan budget is a per-person allowance, so it has no single shared spent figure
        spent = today = remaining = None
    monthly = None if b.scope == "user_daily" and not b.monthly_limit_usd else str(b.monthly_limit_usd)
    return {
        "id": b.pk, "scope": b.scope, "feature_key": b.feature_key, "monthly_limit_usd": monthly,
        "hard_stop": b.hard_stop, "spent_usd": None if spent is None else str(spent),
        "remaining_usd": remaining,
        "daily_limit_usd": None if b.daily_limit_usd is None else f"{Decimal(b.daily_limit_usd):.2f}",
        "spent_today_usd": None if today is None else str(today),
    }


def _key_source() -> dict:
    """Where the platform gets AI access when the gateway is off or no route covers a task."""
    try:
        from apps.intelligence.bedrock_client import credential_source

        env = credential_source()
    except Exception:
        env = "unknown"
    cfg = AIGatewayConfig.get()
    return {"gateway_enabled": cfg.enabled, "legacy_source": "server_bedrock", "legacy_credentials": env}


def _reason(body) -> str:
    return str(body.get("reason") or "").strip()


def _need_reason(body):
    if not _reason(body):
        return _fail("A reason is required.", "reason_required", status.HTTP_400_BAD_REQUEST, "reason")
    return None


def _num(body, field, cast, lo=None, hi=None, allow_none=True):
    v = body.get(field)
    if v in (None, ""):
        return None, None if allow_none else f"{field} is required."
    try:
        n = cast(v)
    except (TypeError, ValueError, InvalidOperation):
        return None, f"{field} must be a number."
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        return None, f"{field} is out of range."
    return n, None


class AIConfigView(APIView):
    permission_classes = _Perm.read

    def get(self, request):
        return _ok({
            "tasks": [{"key": k, "label": v} for k, v in AI_TASKS],
            "providers": [{"key": k, "label": v} for k, v in AIProviderCredential.PROVIDERS],
            "key_source": _key_source(),
            "credentials": [_cred_row(c) for c in AIProviderCredential.objects.all()],
            "routes": [_route_row(r) for r in AIModelRoute.objects.select_related("credential")],
            "budgets": [_budget_row(b) for b in AIBudget.objects.all()],
        })


class AIEnabledView(APIView):
    permission_classes = _Perm.write

    def put(self, request):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        if not isinstance(body.get("enabled"), bool):
            return _fail("enabled must be true or false.", "bad_enabled", status.HTTP_400_BAD_REQUEST, "enabled")
        try:
            with transaction.atomic():
                cfg = AIGatewayConfig.get()
                before = cfg.enabled
                cfg.enabled, cfg.updated_by = body["enabled"], request.user
                cfg.save()
                _audited(request=request, action="ai.gateway.enabled", target="ai-gateway", result="allowed",
                         status_code=200, reason=_reason(body)[:500], before={"enabled": before},
                         after={"enabled": cfg.enabled})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"enabled": cfg.enabled})


def _check_provider_fields(body, partial=False):
    provider = body.get("provider")
    if not partial or provider is not None:
        if provider not in PROVIDERS:
            return "provider is not one of: " + ", ".join(sorted(PROVIDERS))
        if provider == "openai_compat" and not str(body.get("base_url") or "").strip() and not partial:
            return "An OpenAI-compatible provider needs a base URL."
    url = str(body.get("base_url") or "")
    if url and not url.lower().startswith("https://") and not url.lower().startswith("http://localhost"):
        return "base_url must start with https:// (http://localhost is allowed for a local model)."
    return None


class AICredentialListCreateView(APIView):
    permission_classes = _Perm.write

    def post(self, request):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        if (msg := _check_provider_fields(body)):
            return _fail(msg, "bad_provider", status.HTTP_400_BAD_REQUEST, "provider")
        label = str(body.get("label") or "").strip()
        if not label or len(label) > 80:
            return _fail("A label of 1 to 80 characters is required.", "bad_label", status.HTTP_400_BAD_REQUEST, "label")
        api_key = str(body.get("api_key") or "").strip()
        provider = body["provider"]
        if provider != "bedrock" and not api_key and not str(body.get("base_url") or "").startswith("http://localhost"):
            return _fail("An API key is required for this provider.", "key_required", status.HTTP_400_BAD_REQUEST, "api_key")
        test = _maybe_test(body, provider, api_key, str(body.get("base_url") or ""))
        if test is not None:
            return test
        try:
            with transaction.atomic():
                cred = AIProviderCredential(provider=provider, label=label, base_url=str(body.get("base_url") or ""),
                                            created_by=request.user, is_active=bool(body.get("is_active", True)))
                if api_key:
                    cred.set_key(api_key, request.user)
                cred.save()
                _audited(request=request, action="ai.credential.create", target=f"ai-credential:{cred.pk}",
                         result="allowed", status_code=201, reason=_reason(body)[:500], before=None,
                         after={"provider": provider, "label": label, "key_last4": cred.key_last4})
        except IntegrityError:
            return _fail("Try again.", "conflict", status.HTTP_409_CONFLICT)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_cred_row(cred), status.HTTP_201_CREATED)


def _maybe_test(body, provider, api_key, base_url):
    """Test a new key before saving it. A failed test blocks the save unless the admin confirms."""
    if body.get("save_anyway") is True:
        return None
    model = str(body.get("test_model_id") or "").strip()
    if not api_key:
        return None
    if not model:
        return _fail("Give a model id to test the key with, or confirm save anyway.", "test_model_required",
                     status.HTTP_400_BAD_REQUEST, "test_model_id")
    result = gateway.test_connection(provider=provider, model_id=model, api_key=api_key, base_url=base_url)
    if not result["ok"]:
        r = _fail("The test call failed, so the key was not saved. Send save_anyway=true to save it anyway.",
                  "test_failed", status.HTTP_422_UNPROCESSABLE_ENTITY)
        r.data["errors"]["test"] = result
        return r
    return None


class AICredentialDetailView(APIView):
    permission_classes = _Perm.write

    def put(self, request, cred_id: int):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        partial_body = {k: body[k] for k in ("provider", "base_url") if k in body}
        if (msg := _check_provider_fields(partial_body, partial=True)):
            return _fail(msg, "bad_provider", status.HTTP_400_BAD_REQUEST, "provider")
        api_key = str(body.get("api_key") or "").strip()
        try:
            with transaction.atomic():
                cred = AIProviderCredential.objects.select_for_update().filter(pk=cred_id).first()
                if cred is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if api_key:
                    t = _maybe_test(body, cred.provider, api_key, str(body.get("base_url", cred.base_url) or ""))
                    if t is not None:
                        return t
                before = {"label": cred.label, "base_url": cred.base_url, "is_active": cred.is_active,
                          "key_last4": cred.key_last4}
                if "label" in body:
                    cred.label = str(body["label"]).strip()[:80] or cred.label
                if "base_url" in body:
                    cred.base_url = str(body["base_url"] or "")
                if isinstance(body.get("is_active"), bool):
                    cred.is_active = body["is_active"]
                if api_key:
                    cred.set_key(api_key, request.user)
                cred.save()
                _audited(request=request, action="ai.credential.update", target=f"ai-credential:{cred.pk}",
                         result="allowed", status_code=200, reason=_reason(body)[:500], before=before,
                         after={"label": cred.label, "base_url": cred.base_url, "is_active": cred.is_active,
                                "key_last4": cred.key_last4, "key_replaced": bool(api_key)})
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_cred_row(cred))

    def delete(self, request, cred_id: int):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        try:
            with transaction.atomic():
                cred = AIProviderCredential.objects.select_for_update().filter(pk=cred_id).first()
                if cred is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                if cred.routes.exists():
                    return _fail("Remove the routes that use this credential first.", "in_use",
                                 status.HTTP_409_CONFLICT)
                # Spec 6.4: deleting an AI key needs a second person. The key stays until they approve.
                from apps.core import admin_sensitive

                req = admin_sensitive.request_ai_credential_delete(request, cred, _reason(body))
                if req is None:
                    return _fail("You cannot request this action.", "not_allowed", status.HTTP_403_FORBIDDEN)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": cred_id, "approval_required": True, "request": req.pk}, status.HTTP_202_ACCEPTED)


class AICredentialTestView(APIView):
    """A live test is a write-like action (it spends money and uses the key), so it needs step-up too."""

    permission_classes = _Perm.write

    def post(self, request):
        body = _body(request)
        if body.get("routes") or body.get("task"):  # "test the key" for every active task route
            task = str(body.get("task") or "")
            if task and task not in TASKS:
                return _fail("task is not valid.", "bad_task", status.HTTP_400_BAD_REQUEST, "task")
            results = gateway.test_routes(task)
            from apps.core.audit import record

            record(request=request, action="ai.route.test", target=f"ai-routes:{task or 'all'}", result="allowed",
                   status_code=200, reason=f"ok={sum(1 for r in results if r['ok'])}/{len(results)}"[:500])
            return _ok({"results": results})
        model = str(body.get("model_id") or "").strip()
        if not model:
            return _fail("model_id is required.", "bad_model", status.HTTP_400_BAD_REQUEST, "model_id")
        if body.get("credential_id"):
            cred = AIProviderCredential.objects.filter(pk=body["credential_id"]).first()
            if cred is None:
                return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
            provider, base_url, key = cred.provider, cred.base_url, (str(body.get("api_key") or "").strip() or cred.api_key)
        else:
            provider, base_url, key = str(body.get("provider") or ""), str(body.get("base_url") or ""), \
                str(body.get("api_key") or "").strip()
            if provider not in PROVIDERS:
                return _fail("provider is not valid.", "bad_provider", status.HTTP_400_BAD_REQUEST, "provider")
        result = gateway.test_connection(provider=provider, model_id=model, api_key=key, base_url=base_url)
        from apps.core.audit import record

        record(request=request, action="ai.credential.test", target=f"ai-provider:{provider}", result="allowed",
               status_code=200, reason=f"ok={result['ok']} model={model}"[:500])
        return _ok(result)


class AIRouteListCreateView(APIView):
    permission_classes = _Perm.write

    def post(self, request):
        return _save_route(request, None)


class AIRouteDetailView(APIView):
    permission_classes = _Perm.write

    def put(self, request, route_id: int):
        return _save_route(request, route_id)

    def delete(self, request, route_id: int):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        try:
            with transaction.atomic():
                r = AIModelRoute.objects.select_for_update().filter(pk=route_id).first()
                if r is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                info = {"task": r.task, "model_id": r.model_id}
                AIModelRoute.objects.filter(fallback_route_id=r.pk).update(fallback_route=None)
                r.delete()
                _audited(request=request, action="ai.route.delete", target=f"ai-route:{route_id}", result="allowed",
                         status_code=200, reason=_reason(body)[:500], before=info, after=None)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": route_id})


def _save_route(request, route_id):
    body = _body(request)
    if (e := _need_reason(body)):
        return e
    try:
        with transaction.atomic():
            route = AIModelRoute.objects.select_for_update().filter(pk=route_id).first() if route_id else None
            if route_id and route is None:
                return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
            before = _route_row(route) if route else None
            task = body.get("task", route.task if route else None)
            if task not in TASKS:
                return _fail("task is not one of: " + ", ".join(sorted(TASKS)), "bad_task",
                             status.HTTP_400_BAD_REQUEST, "task")
            cred_id = body.get("credential_id", route.credential_id if route else None)
            cred = AIProviderCredential.objects.filter(pk=cred_id).first()
            if cred is None:
                return _fail("credential_id is not valid.", "bad_credential", status.HTTP_400_BAD_REQUEST, "credential_id")
            model_id = str(body.get("model_id", route.model_id if route else "") or "").strip()
            if not model_id or len(model_id) > 200:
                return _fail("model_id is required.", "bad_model", status.HTTP_400_BAD_REQUEST, "model_id")
            fields = {}
            for name, cast, lo, hi in (("temperature", float, 0, 2), ("max_tokens", int, 1, 200000),
                                       ("timeout_s", int, 1, 600), ("retries", int, 0, 5),
                                       ("cost_in_per_1k", Decimal, 0, 1000), ("cost_out_per_1k", Decimal, 0, 1000)):
                if name in body:
                    n, err = _num(body, name, cast, lo, hi)
                    if err:
                        return _fail(err, "bad_number", status.HTTP_400_BAD_REQUEST, name)
                    if n is not None or name in ("temperature", "max_tokens"):
                        fields[name] = n
            fb = None
            if body.get("fallback_route_id"):
                fb = AIModelRoute.objects.filter(pk=body["fallback_route_id"]).first()
                if fb is None or (route and fb.pk == route.pk):
                    return _fail("fallback_route_id is not valid.", "bad_fallback", status.HTTP_400_BAD_REQUEST,
                                 "fallback_route_id")
            active = body.get("is_active", route.is_active if route else False)
            if not isinstance(active, bool):
                return _fail("is_active must be true or false.", "bad_active", status.HTTP_400_BAD_REQUEST, "is_active")
            if route is None:
                route = AIModelRoute(task=task, credential=cred, model_id=model_id, is_active=False)
            route.task, route.credential, route.model_id = task, cred, model_id
            for k, v in fields.items():
                setattr(route, k, v)
            if "fallback_route_id" in body:
                route.fallback_route = fb
            from apps.intelligence import pricing

            if active and not pricing.has_price(cred.provider, model_id, route.cost_in_per_1k, route.cost_out_per_1k):
                # spec 13 R3: no active route without a price (closes the "0 = unknown" gap)
                return _fail(pricing.NO_PRICE_MESSAGE, "no_price", status.HTTP_400_BAD_REQUEST, "is_active")
            if active:  # one active route per task: the new one replaces the old one
                AIModelRoute.objects.filter(task=task, is_active=True).exclude(pk=route.pk).update(is_active=False)
            route.is_active = active
            route.save()
            _audited(request=request, action="ai.route.save", target=f"ai-route:{route.pk} {task}", result="allowed",
                     status_code=200, reason=_reason(body)[:500], before=before, after=_route_row(route))
    except IntegrityError:
        return _fail("Another route for this task is active. Try again.", "conflict", status.HTTP_409_CONFLICT)
    except _AuditWriteFailed:
        return _audit_down()
    return _ok(_route_row(route), status.HTTP_200_OK if route_id else status.HTTP_201_CREATED)


class AIBudgetView(APIView):
    permission_classes = _Perm.write

    def put(self, request):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        scope = body.get("scope")
        if scope not in ("global", "feature", "plan", "user_daily"):
            return _fail("scope must be global, feature, plan or user_daily.", "bad_scope",
                         status.HTTP_400_BAD_REQUEST, "scope")
        key = str(body.get("feature_key") or "").strip() if scope != "global" else ""
        if scope in ("feature", "plan", "user_daily") and not key:
            return _fail("feature_key is required for this scope.", "bad_feature", status.HTTP_400_BAD_REQUEST,
                         "feature_key")
        if scope == "user_daily":
            from django.contrib.auth import get_user_model

            if (not key.isascii() or not key.isdigit() or len(key) > 18
                    or not get_user_model().objects.filter(pk=int(key)).exists()):
                return _fail("feature_key must be an existing user id.", "bad_feature",
                             status.HTTP_400_BAD_REQUEST, "feature_key")
        if scope == "plan":
            from apps.payments.models_catalogue import Plan

            if not Plan.objects.filter(slug=key).exists():
                return _fail("feature_key must be an existing plan slug.", "bad_feature",
                             status.HTTP_400_BAD_REQUEST, "feature_key")
        limit, err = _num(body, "monthly_limit_usd", Decimal, 0, 10_000_000, allow_none=scope == "user_daily")
        if err or (scope != "user_daily" and limit is None):
            return _fail(err or "monthly_limit_usd is required.", "bad_limit", status.HTTP_400_BAD_REQUEST,
                         "monthly_limit_usd")
        daily = None
        if body.get("daily_limit_usd") not in (None, ""):
            daily, err = _num(body, "daily_limit_usd", Decimal, 0, 10_000_000)
            if err:
                return _fail(err, "bad_limit", status.HTTP_400_BAD_REQUEST, "daily_limit_usd")
        if scope == "user_daily" and daily is None:
            return _fail("daily_limit_usd is required for a user daily budget.", "bad_limit",
                         status.HTTP_400_BAD_REQUEST, "daily_limit_usd")
        if limit is None:
            limit = Decimal(0)
        if daily is not None and limit and daily > limit:
            return _fail("The daily limit cannot be above the monthly limit.", "bad_limit",
                         status.HTTP_400_BAD_REQUEST, "daily_limit_usd")
        hard = body.get("hard_stop", True)
        if not isinstance(hard, bool):
            return _fail("hard_stop must be true or false.", "bad_hard_stop", status.HTTP_400_BAD_REQUEST, "hard_stop")
        try:
            with transaction.atomic():
                existing = AIBudget.objects.filter(scope=scope, feature_key=key).first()
                before = _budget_row(existing) if existing else None
                b, _ = AIBudget.objects.update_or_create(scope=scope, feature_key=key,
                                                         defaults={"monthly_limit_usd": limit, "daily_limit_usd": daily,
                                                                   "hard_stop": hard})
                _audited(request=request, action="ai.budget.set", target=f"ai-budget:{scope}:{key}", result="allowed",
                         status_code=200, reason=_reason(body)[:500], before=before, after=_budget_row(b))
        except _AuditWriteFailed:
            return _audit_down()
        return _ok(_budget_row(b))


class AIBudgetDetailView(APIView):
    permission_classes = _Perm.write

    def delete(self, request, budget_id: int):
        body = _body(request)
        if (e := _need_reason(body)):
            return e
        try:
            with transaction.atomic():
                b = AIBudget.objects.select_for_update().filter(pk=budget_id).first()
                if b is None:
                    return _fail("Not found.", "not_found", status.HTTP_404_NOT_FOUND)
                info = {"scope": b.scope, "feature_key": b.feature_key, "monthly_limit_usd": str(b.monthly_limit_usd)}
                b.delete()
                _audited(request=request, action="ai.budget.delete", target=f"ai-budget:{budget_id}",
                         result="allowed", status_code=200, reason=_reason(body)[:500], before=info, after=None)
        except _AuditWriteFailed:
            return _audit_down()
        return _ok({"id": budget_id})


from apps.payments import ai_credits  # noqa: E402

# Product areas for the usage dashboard: AIUsage.feature -> area. Anything not listed shows as "other".
PRODUCT_AREAS = {
    "rashid": {"rashid_agent", "rashid_chat", "rashid_kb", "rashid", "chat", "rashid_proactive"},
    "cv_tailor": {"cv_tailor", "cv_review", "cv_parsing", "job_matching", "tailor_resume", "career_brain",
                  "linkedin_optimizer"},
    "cover_letters": {"cover_letter"},
    "interviews": {"interview_prep", "interview_eval", "assessment_feedback", "voice"},
    "job_summary": {"job_summary"},
    "admin_agent": {"admin_agent"},
}
AREA_OF = {f: a for a, feats in PRODUCT_AREAS.items() for f in feats}


class AIUsageView(APIView):
    permission_classes = _Perm.read

    def get(self, request):
        try:
            days = max(1, min(int(request.query_params.get("days", 30)), 366))
        except ValueError:
            return _fail("days must be a number.", "bad_days", status.HTTP_400_BAD_REQUEST, "days")
        now = timezone.now()
        since = now - timedelta(days=days)
        qs = AIUsage.objects.filter(created_at__gte=since)

        def agg(rows):
            return [{**r, "cost_usd": str(r["cost_usd"] or 0)} for r in rows]

        by_feature = agg(qs.values("feature").annotate(
            calls=Count("id"), tokens_in=Sum("tokens_in"), tokens_out=Sum("tokens_out"), cost_usd=Sum("cost_usd"),
            errors=Count("id", filter=Q(ok=False))).order_by("-calls"))
        by_day = agg(qs.annotate(day=TruncDate("created_at")).values("day").annotate(
            calls=Count("id"), cost_usd=Sum("cost_usd")).order_by("day"))
        for r in by_day:
            r["day"] = r["day"].isoformat()
        by_user = agg(qs.exclude(user__isnull=True).values("user_id").annotate(
            calls=Count("id"), tokens=Sum("tokens_in") + Sum("tokens_out"), cost_usd=Sum("cost_usd")
        ).order_by("-calls")[:20])

        by_task = agg(qs.values("task").annotate(
            calls=Count("id"), cost_usd=Sum("cost_usd"), errors=Count("id", filter=Q(ok=False))).order_by("task"))
        areas: dict[str, dict] = {a: {"area": a, "calls": 0, "cost": Decimal("0"), "errors": 0}
                                  for a in [*PRODUCT_AREAS, "other"]}
        for r in qs.values("feature").annotate(calls=Count("id"), cost=Sum("cost_usd"),
                                               errors=Count("id", filter=Q(ok=False))):
            a = areas[AREA_OF.get(r["feature"], "other")]
            a["calls"] += r["calls"]
            a["cost"] += r["cost"] or 0
            a["errors"] += r["errors"]
        by_area = [{"area": a["area"], "calls": a["calls"], "errors": a["errors"], "cost_usd": str(a["cost"])}
                   for a in areas.values()]
        by_staff = agg(qs.exclude(staff__isnull=True).values("staff_id").annotate(
            calls=Count("id"), cost_usd=Sum("cost_usd")).order_by("-calls")[:20])

        from apps.core.models import FeatureFlag

        day_ago = now - timedelta(hours=24)
        flags = {f.key: f.is_enabled for f in FeatureFlag.objects.all()}
        cards = []
        for f in AIUsage.objects.values("feature").annotate(last=Max("created_at")).order_by("feature"):
            feat = f["feature"]
            last_ok = AIUsage.objects.filter(feature=feat, ok=True).order_by("-created_at").first()
            recent = AIUsage.objects.filter(feature=feat, created_at__gte=day_ago)
            total, bad = recent.count(), recent.filter(ok=False).count()
            cards.append({
                "feature": feat, "enabled": flags.get(feat),
                "model": last_ok.model_id if last_ok else "", "provider": last_ok.provider if last_ok else "",
                "last_success": last_ok.created_at.isoformat() if last_ok else None,
                "calls_24h": total, "error_rate_24h": round(bad / total, 4) if total else None,
            })
        return _ok({
            "days": days, "by_feature": by_feature, "by_day": by_day, "by_user": by_user, "status": cards,
            "by_task": by_task, "by_area": by_area, "by_staff": by_staff,
            "month_spend_usd": str(gw_budget.month_spend()),
            "credits": ai_credits.summary(),
        })
