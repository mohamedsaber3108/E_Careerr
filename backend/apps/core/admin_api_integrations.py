"""Super Admin integrations registry (control-plane spec section 24): one read-only endpoint.

Lists every external integration the code uses with: configured yes/no, the env NAMES that are
missing (never a value, never a key tail), the last success and last error time where the code
records one (ScraperRun, PromptUsage, PaymentAttempt, WebhookEvent), and a status colour.

No probe is sent to any third party. "Configured" is a presence check on the process environment
and Django settings only. Colours: green = configured and the latest record is a success,
amber = configured but the latest record is an error, red = required credential missing or a recent
failure with no later success, grey = configured but nothing recorded yet.
"""
from __future__ import annotations

import os

from django.conf import settings
from django.db.models import Max, Q
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.role_views import _ok

GREEN, AMBER, RED, GREY = "green", "amber", "red", "grey"


def _present(name: str) -> bool:
    """True when the env var or Django setting is non-empty. The value is never read out."""
    return bool(os.environ.get(name)) or bool(getattr(settings, name, ""))


def _colour(configured: bool, last_ok, last_err, required: bool = True) -> str:
    if not configured:
        return RED if required else GREY
    if last_err and (not last_ok or last_err > last_ok):
        return AMBER
    return GREEN if last_ok else GREY


def _entry(key: str, category: str, name: str, env: list[str], *, optional: list[str] | None = None,
           last_ok=None, last_err=None, configured: bool | None = None, required: bool = True,
           note: str = "") -> dict:
    missing = [n for n in env if not _present(n)]
    ok = (not missing) if configured is None else configured
    return {
        "key": key, "category": category, "name": name, "configured": ok,
        "missing_env": missing,
        "optional_env_missing": [n for n in (optional or []) if not _present(n)],
        "last_success_at": last_ok, "last_error_at": last_err,
        "status": _colour(ok, last_ok, last_err, required), "note": note,
    }


def _ats_entries() -> list[dict]:
    from apps.scraper.models import ScraperRun
    from apps.scraper.strategy_router import STRUCTURED_ATS

    agg = {
        r["source__ats_platform"]: r
        for r in ScraperRun.objects.order_by().values("source__ats_platform").annotate(
            ok=Max("started_at", filter=Q(errors=0)), err=Max("started_at", filter=Q(errors__gt=0)))
    }
    out = []
    for platform in sorted(STRUCTURED_ATS):
        r = agg.get(platform, {})
        out.append(_entry(f"ats:{platform}", "ats", platform, [], last_ok=r.get("ok"), last_err=r.get("err"),
                          required=False, note="public_feed_no_credential"))
    return out


def _ai_entries() -> list[dict]:
    from apps.intelligence.models import AIProviderCredential, PromptUsage

    usage = PromptUsage.objects.order_by().aggregate(
        ok=Max("created_at", filter=Q(success=True)), err=Max("created_at", filter=Q(success=False)))
    out = [_entry("ai:gateway", "ai", "AI gateway", [], last_ok=usage["ok"], last_err=usage["err"],
                  configured=AIProviderCredential.objects.filter(is_active=True).exists()
                  or _present("BEDROCK_MODEL_ID"),
                  note="usage_log_of_all_providers")]
    for c in AIProviderCredential.objects.order_by("provider", "label")[:50]:
        has_key = bool(c.key_last4) or c.provider == "bedrock"
        e = _entry(f"ai:{c.provider}:{c.pk}", "ai", f"{c.provider}: {c.label}", [], configured=has_key,
                   required=c.is_active, note="active" if c.is_active else "inactive")
        e["active"] = c.is_active
        out.append(e)
    return out


def _payment_entries() -> list[dict]:
    from apps.payments.models import PaymentAttempt
    from apps.payments.providers.alexbank_provider import REQUIRED_SECRETS as ALEX_REQUIRED

    out = []
    for key, name, needle, env, optional in (
        ("pay:mpgs", "MPGS", "mpgs",
         ["MPGS_MERCHANT_ID", "MPGS_API_PASSWORD", "MPGS_BASE_URL"], ["MPGS_WEBHOOK_SECRET"]),
        ("pay:alexbank", "AlexBank", "alex", list(ALEX_REQUIRED), ["ALEXBANK_WEBHOOK_SECRET"]),
    ):
        a = PaymentAttempt.objects.filter(provider__icontains=needle).aggregate(
            ok=Max("created_at", filter=Q(succeeded=True)), err=Max("created_at", filter=Q(succeeded=False)))
        out.append(_entry(key, "payments", name, env, optional=optional, last_ok=a["ok"], last_err=a["err"],
                          required=False, note="payments_off_until_owner_decision"))
    return out


def _infra_entries() -> list[dict]:
    backend = str(getattr(settings, "EMAIL_BACKEND", ""))
    smtp = "smtp" in backend.lower()
    return [
        _entry("email", "email", "Email delivery", ["EMAIL_HOST", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD"],
               configured=(not smtp) or all(_present(n) for n in ("EMAIL_HOST", "EMAIL_HOST_USER",
                                                                    "EMAIL_HOST_PASSWORD")),
               required=smtp, note="smtp" if smtp else "non_smtp_backend"),
        _entry("redis", "infra", "Redis (cache and broker)", ["REDIS_CACHE_URL", "CELERY_BROKER_URL"]),
        _entry("typesense", "search", "Typesense", ["TYPESENSE_HOST", "TYPESENSE_API_KEY"]),
        _entry("qdrant", "search", "Qdrant", ["QDRANT_HOST"], optional=["QDRANT_API_KEY"]),
        _entry("storage", "storage", "S3 / media storage", ["AWS_STORAGE_BUCKET_NAME"]),
        _entry("polly", "voice", "Amazon Polly", ["AWS_REGION"], required=False),
        _entry("transcribe", "voice", "Amazon Transcribe", ["AWS_REGION", "AWS_STORAGE_BUCKET_NAME"], required=False),
        _entry("sentry", "monitoring", "Error tracking (Sentry-compatible DSN)", ["SENTRY_DSN"], required=False),
    ]


def build_registry() -> list[dict]:
    return _ats_entries() + _ai_entries() + _payment_entries() + _infra_entries()


class IntegrationsView(APIView):
    """GET: the registry, read-only. Needs `system.health`."""

    permission_classes = [rbac.HasAdminPermission("system.health")]

    def get(self, request):
        rows = build_registry()
        summary = {c: sum(1 for r in rows if r["status"] == c) for c in (GREEN, AMBER, RED, GREY)}
        return _ok({"summary": summary, "results": rows})
