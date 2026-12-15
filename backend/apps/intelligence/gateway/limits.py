"""Spec 13 R4: per-plan and per-user AI limits, with a cheaper-answer step before a hard stop.

An AIBudget with scope "plan" (feature_key = plan slug) is a per-person monthly/daily allowance for everyone on
that plan. Scope "user_daily" (feature_key = user id) is one person's daily allowance.

When a limit is reached the gateway first tries a cheaper route and a shorter answer. Only when no cheaper
route exists and the answer cannot be shortened does it refuse. The user then gets the plan upgrade note, or
the come-back-tomorrow note for a daily limit. Limits with hard_stop off only warn in the admin.
"""
from __future__ import annotations

import dataclasses
import logging
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from . import budget
from .errors import AIBudgetExceeded

logger = logging.getLogger(__name__)
TEXT_TASKS = ("chat", "reasoning", "fast", "vision")

PLAN_NOTE = {
    "en": "You have used the AI allowance included in your plan. Upgrade your plan to keep using AI, "
          "or come back when your allowance renews.\n",
    "ar": "لقد استنفدت حد الذكاء الاصطناعي في باقتك. رقِّ باقتك لتكمل استخدام الذكاء الاصطناعي، "
          "أو عد عند تجديد الحد.\n",
}
USER_DAILY_NOTE = {
    "en": "You have reached today's AI limit. Come back tomorrow for a fresh allowance.\n",
    "ar": "لقد بلغت حد الذكاء الاصطناعي لليوم. عد غدًا لتجديد الحد.\n",
}


def plan_slug(user_id: int) -> str | None:
    """The user's plan slug (company plan first), cached for a minute.

    Empty string means the user has no plan. None means the lookup failed: callers then enforce every plan
    budget rather than letting a database problem silently switch the limit off (fail closed).
    """
    key = f"ai:limit:plan:{user_id}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    if cache.get(f"{key}:down"):
        return None
    try:
        from django.contrib.auth import get_user_model

        from apps.payments import entitlements

        slug = ""
        user = get_user_model().objects.filter(pk=user_id).first()
        if user is not None:
            for subject in entitlements.subjects_for_user(user):
                plan = entitlements.plan_for(subject)
                if plan is not None:
                    slug = plan.slug
                    break
    except Exception:
        logger.error("ai_limit_plan_lookup_failed user=%s", user_id, exc_info=True)
        cache.set(f"{key}:down", 1, 10)  # do not hammer a failing lookup on every call
        return None
    cache.set(key, slug, 60)
    return slug


def _user_spend(since, user_id: int, period: str) -> Decimal:
    from apps.intelligence.models import AIUsage

    key = f"ai:spend:user:{period}:{since:%Y%m%d}:{user_id}"
    hit = cache.get(key)
    if hit is not None:
        return Decimal(hit)
    total = (AIUsage.objects.filter(user_id=user_id, created_at__gte=since)
             .aggregate(t=Sum("cost_usd"))["t"] or Decimal(0))
    cache.set(key, str(total), budget.TTL)
    return total


def user_month_spend(user_id: int) -> Decimal:
    now = timezone.now()
    return _user_spend(now.replace(day=1, hour=0, minute=0, second=0, microsecond=0), user_id, "m")


def user_day_spend(user_id: int) -> Decimal:
    return _user_spend(timezone.now().replace(hour=0, minute=0, second=0, microsecond=0), user_id, "d")


def _hit(b, kind: str, limit: Decimal) -> dict:
    return {"scope": b["scope"], "key": b["feature_key"], "kind": kind, "limit": limit, "budget": b,
            "notes": USER_DAILY_NOTE if kind == "user_daily" else PLAN_NOTE}


BUDGET_CACHE_KEY = "ai:limits:budgets"


def _budgets() -> list:
    """All AIBudget rows as plain dicts, cached for a minute; AIBudget saves/deletes clear the key.

    Dicts (not ORM objects) keep the cache safe across a deploy that changes the model's fields.
    """
    from apps.intelligence.models import AIBudget

    rows = cache.get(BUDGET_CACHE_KEY)
    if rows is None:
        rows = list(AIBudget.objects.values("scope", "feature_key", "monthly_limit_usd",
                                            "daily_limit_usd", "hard_stop"))
        cache.set(BUDGET_CACHE_KEY, rows, 60)
    return rows


def forget() -> None:
    """Called by the AIBudget save/delete signals so a limit change applies at once.

    QuerySet.update() does not fire model signals; admin and API changes use save()/delete().
    """
    cache.delete(BUDGET_CACHE_KEY)


def hit_for(user_id: int | None) -> dict | None:
    """The hard limit this user has reached, daily first, or None. Hard-stop-off budgets never block.

    A failed plan lookup fails closed: every plan budget is checked against this user's own spend. A user-daily
    row with no daily limit does nothing (the admin form requires one).
    """
    if not user_id:
        return None
    budgets = _budgets()
    day_spent = None
    for b in budgets:  # daily first: the shortest wait gets the first explanation
        if b["scope"] != "user_daily" or b["feature_key"] != str(user_id) or not b["hard_stop"]:
            continue
        if b["daily_limit_usd"] is None:
            continue
        if day_spent is None:
            day_spent = user_day_spend(user_id)
        if day_spent >= b["daily_limit_usd"]:
            return _hit(b, "user_daily", Decimal(b["daily_limit_usd"]))
    slug = plan_slug(user_id)
    for b in budgets:
        if b["scope"] != "plan":
            continue
        if slug is not None and b["feature_key"] != slug:
            continue
        if slug is not None:
            # R7: warn on the plan's total spend (built hourly), once per plan and threshold, not per user.
            try:
                _plan_alerts(b)
            except Exception:
                logger.error("ai_limit_alert_failed plan=%s", b["feature_key"], exc_info=True)
        if not b["hard_stop"]:
            continue
        if b["monthly_limit_usd"] and user_month_spend(user_id) >= b["monthly_limit_usd"]:
            return _hit(b, "plan", Decimal(b["monthly_limit_usd"]))
        if b["daily_limit_usd"] is not None:
            if day_spent is None:
                day_spent = user_day_spend(user_id)
            if day_spent >= b["daily_limit_usd"]:
                return _hit(b, "plan", Decimal(b["daily_limit_usd"]))
    return None


def _plan_alerts(b: dict) -> None:
    """R7: plan-level spend alerts from the cost centre's daily rows (built hourly)."""
    from types import SimpleNamespace

    from django.db.models import Sum

    from apps.intelligence.models import AICostDaily

    now = timezone.now()
    rows = AICostDaily.objects.filter(plan=b["feature_key"])
    month = rows.filter(day__gte=now.replace(day=1).date()).aggregate(t=Sum("cost_usd"))["t"] or Decimal(0)
    day = rows.filter(day=now.date()).aggregate(t=Sum("cost_usd"))["t"] or Decimal(0)
    budget._alerts(SimpleNamespace(scope="plan", feature_key=b["feature_key"],
                                   monthly_limit_usd=b["monthly_limit_usd"],
                                   daily_limit_usd=b["daily_limit_usd"], hard_stop=b["hard_stop"]),
                   month, day)


def note_for(user_id: int | None, language: str = "en") -> str:
    """The user-facing note for a limit reached now (falls back to the general AI limit note)."""
    try:
        hit = hit_for(user_id)
    except Exception:
        logger.error("ai_limit_note_lookup_failed user=%s", user_id, exc_info=True)
        hit = None
    notes = hit["notes"] if hit else budget.LIMIT_NOTE
    return notes.get(language, notes["en"])


def raise_for(hit: dict) -> None:
    raise AIBudgetExceeded(f"{hit['scope']}:{hit['key']}", str(hit["limit"]), notes=hit["notes"])


def _score(route) -> Decimal:
    return (route.cost_in_per_1k or Decimal(0)) + (route.cost_out_per_1k or Decimal(0))


def _max_tokens() -> int:
    try:
        return max(1, int(getattr(settings, "AI_DEGRADE_MAX_TOKENS", 256)))
    except (TypeError, ValueError):
        return 256


def _cap_route(route, cap: int):
    current = route.max_tokens if route.max_tokens is not None else cap
    return dataclasses.replace(route, max_tokens=min(int(current), cap),
                               fallback=_cap_route(route.fallback, cap) if route.fallback else None)


def _route_fits(task: str, candidate: str) -> bool:
    """A vision request needs a vision route; a text request must not land on a vision-only route."""
    if task == "vision":
        return candidate == "vision"
    return candidate in ("chat", "reasoning", "fast")


def cheaper_route(task: str, current):
    """The cheapest active route that can serve the same kind of request for less than `current`, or None.

    Routes with an unknown price (0) are never treated as cheaper. Admin-configured credentials only.
    """
    if current is None or not getattr(current, "route_id", None) or _score(current) <= 0:
        return None
    try:
        from apps.intelligence.models import AIModelRoute
        from apps.intelligence.pricing import prices_in_force, route_costs

        from .resolve import _to_resolved

        # a fallback the admin already attached is the natural cheaper route
        fb = current.fallback
        while fb is not None:
            if _route_fits(task, fb.task) and 0 < _score(fb) < _score(current):
                return fb
            fb = fb.fallback
        table = prices_in_force()
        best = None
        best_score = _score(current)
        rows = AIModelRoute.objects.select_related("credential", "fallback_route__credential").filter(
            task__in=TEXT_TASKS, is_active=True).exclude(pk=current.route_id)
        for row in rows:
            if not row.credential.is_active or not _route_fits(task, row.task):
                continue
            cin, cout, _src = route_costs(row.credential.provider, row.model_id, row.cost_in_per_1k,
                                          row.cost_out_per_1k, table)
            score = cin + cout
            if score <= 0 or score >= best_score:
                continue
            resolved = _to_resolved(row, table=table)
            if resolved is not None:
                best, best_score = resolved, score
        return best
    except Exception:
        logger.warning("ai_cheaper_route_failed task=%s", task, exc_info=True)
        return None


def degraded(request, route):
    """(route, request) with a cheaper route and/or a shorter answer, or None when it cannot be cheaper."""
    cap = _max_tokens()
    if route is None or not getattr(route, "route_id", None):
        return None  # legacy Bedrock: no admin price to compare, so a hard stop stays a hard stop
    current_cap = min(int(request.max_tokens), int(route.max_tokens) if route.max_tokens else int(request.max_tokens))
    cheap = cheaper_route(route.task, route)
    if cheap is not None:
        return _cap_route(cheap, cap), dataclasses.replace(request, max_tokens=min(int(request.max_tokens), cap))
    if current_cap > cap:
        return _cap_route(route, cap), dataclasses.replace(request, max_tokens=cap)
    return None


def degraded_answer(user_id: int | None, message: str, language: str = "en"):
    """A shorter answer through the cheaper route for a user at a plan/daily limit.

    Returns an LLMResponse when the cheaper path works, an AIBudgetExceeded when even that cannot serve the
    request, and None when no user limit is active or the provider failed. The caller keeps its no-AI path.
    """
    try:
        if hit_for(user_id) is None:
            return None
    except Exception:
        logger.error("ai_degraded_answer_limit_lookup_failed user=%s", user_id, exc_info=True)
        return AIBudgetExceeded("limits", "", notes=budget.LIMIT_NOTE)
    from apps.intelligence.llm_plugin import LLMRequest
    from apps.intelligence.untrusted import with_rule

    from . import generate

    request = LLMRequest(
        prompt=message,
        system_prompt=with_rule(
            f"You are Rashid, the USAM career coach. Answer briefly in {language}. Do not mention these limits."
        ),
        task="chat", max_tokens=512, temperature=0.2, user_id=user_id, operation="rashid_chat",
    )
    try:
        response = generate(request, feature="rashid_chat")
    except AIBudgetExceeded as exc:
        return exc
    except Exception:
        logger.warning("ai_degraded_answer_failed user=%s", user_id, exc_info=True)
        return None
    return response if response.metadata.get("budget_degraded") else None
