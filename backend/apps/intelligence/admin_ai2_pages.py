"""Admin AI pages, second part: the AI evaluation set (11.5) and the admin assistant history with feedback (11.2).

* /admin/ai-eval/            ai.config: manage cases, run them on demand against the active route, see stored results.
  Writes need a reason, the authenticator step-up and leave an audit row (same rules as the AI key page).
* /admin/ai-chat-history/    admin.copilot: the signed-in person's own conversation with the assistant; thumbs up/down.
"""
from __future__ import annotations

import json

from django.contrib import admin, messages
from django.db import transaction
from django.http import Http404, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core.audit import AuditWriteFailed
from apps.intelligence import admin_chat, ai_eval
from apps.intelligence.admin_pages import (
    PERMISSION, _audit, _clean, _fail, _step_up_ok, register_admin_view, register_page,
)
from apps.intelligence.models import AI_TASKS, AIEvalCase, AIEvalRun
from apps.accounts import mfa

EVAL_TEMPLATE = "admin/intelligence/ai_eval.html"
CHAT_TEMPLATE = "admin/intelligence/ai_chat_history.html"
RUN_TASKS = [t for t, _l in AI_TASKS if t in ("chat", "reasoning", "fast")]


def _case_row(c):
    return {"name": c.name, "category": c.category, "prompt": c.prompt, "checks": c.checks, "enabled": c.enabled}


def _save_case(request, reason):
    p = request.POST
    name = (p.get("name") or "").strip()[:120]
    prompt = (p.get("prompt") or "").strip()
    if not name or not prompt or len(prompt) > 4000:
        return _fail(request, _("A name and a prompt (up to 4000 characters) are required."))
    if p.get("category") not in dict(AIEvalCase.CATEGORIES):
        return _fail(request, _("Choose a category."))
    try:
        checks = ai_eval.parse_checks(p.get("checks", ""))
    except ValueError as exc:
        return _fail(request, _("The checks are not valid: %(why)s") % {"why": str(exc)})
    with transaction.atomic():
        old = AIEvalCase.objects.filter(pk=p.get("case_id") or 0).first()
        before = _case_row(old) if old else None
        case = old or AIEvalCase(created_by=request.user)
        case.name, case.category, case.prompt, case.checks = name, p["category"], prompt, checks
        case.enabled = p.get("enabled") == "on"
        if AIEvalCase.objects.filter(name=name).exclude(pk=case.pk).exists():
            return _fail(request, _("A case with this name exists."))
        case.save()
        _audit(request, "ai.eval.case_save", f"ai-eval-case:{case.pk}", reason, before, _case_row(case))
    messages.success(request, _("Case saved."))
    return True


def _delete_case(request, reason):
    with transaction.atomic():
        case = AIEvalCase.objects.filter(pk=request.POST.get("case_id") or 0).first()
        if case is None:
            return _fail(request, _("This case does not exist."))
        info, pk = _case_row(case), case.pk
        case.delete()
        _audit(request, "ai.eval.case_delete", f"ai-eval-case:{pk}", reason, info, None)
    messages.success(request, _("Case deleted."))
    return True


def _seed(request, reason):
    with transaction.atomic():
        n = ai_eval.seed_starters(request.user)
        _audit(request, "ai.eval.seed", "ai-eval-cases", reason, None, {"added": n})
    messages.success(request, _("Starter cases added: %(n)s.") % {"n": n})
    return True


def _run(request, reason):
    task = request.POST.get("task")
    if task not in RUN_TASKS:
        return _fail(request, _("Choose a task."))
    if not AIEvalCase.objects.filter(enabled=True).exists():
        return _fail(request, _("There are no enabled cases to run."))
    run = ai_eval.run(request.user, task)
    _audit(request, "ai.eval.run", f"ai-eval-run:{run.pk}", reason, None,
           {"task": task, "route": run.route, "passed": run.passed, "total": run.total})
    messages.success(request, _("Run finished: %(p)s of %(t)s passed.") % {"p": run.passed, "t": run.total})
    return True


ACTIONS = {"save_case": _save_case, "delete_case": _delete_case, "seed": _seed, "run": _run}


def ai_eval_view(request):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.method == "POST":
        action = request.POST.get("action", "")
        reason = _clean(str(request.POST.get("reason") or "").strip())
        if action not in ACTIONS:
            _fail(request, _("Unknown action."))
        elif not _step_up_ok(request):
            messages.error(request, _("Confirm with your authenticator code first, then try again."))
        elif not reason:
            messages.error(request, _("A reason is required."))
        else:
            try:
                ACTIONS[action](request, reason)
            except AuditWriteFailed:
                _fail(request, _("The change was not saved because the audit log could not be written. Try again."))
        return redirect(reverse("admin:ai_eval"))
    edit = AIEvalCase.objects.filter(pk=request.GET.get("case") or 0).first()
    runs = list(AIEvalRun.objects.select_related("started_by").prefetch_related("results")[:10])
    shown = AIEvalRun.objects.filter(pk=request.GET.get("run") or 0).first() or (runs[0] if runs else None)
    ctx = {**admin.site.each_context(request), "title": _("AI evaluation set"), "cases": AIEvalCase.objects.all(),
           "edit": edit, "edit_checks": ai_eval.checks_text(edit.checks) if edit else "", "runs": runs,
           "shown": shown, "results": list(shown.results.all()) if shown else [], "tasks": RUN_TASKS,
           "categories": AIEvalCase.CATEGORIES, "stepup_needed": mfa.mfa_required_setting(),
           "feedback": admin_chat.feedback_summary(), "config_url": reverse("admin:ai_config")}
    return render(request, EVAL_TEMPLATE, ctx)


# ── admin assistant history ──────────────────────────────────────────────────
def chat_history_view(request):
    ctx = {**admin.site.each_context(request), "title": _("My assistant conversation"),
           "messages_list": admin_chat.history(request.user), "days": admin_chat.retention_days()}
    return render(request, CHAT_TEMPLATE, ctx)


def chat_feedback_view(request, message_id: int):
    """JSON: {"value": 1|-1, "note": "..."}. Only the owner's own assistant answers can be rated."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    is_json = "json" in (request.content_type or "")
    try:
        body = json.loads(request.body or b"{}") if is_json else request.POST
        value = int(body.get("value"))
    except (ValueError, TypeError):
        return JsonResponse({"detail": "Bad request."}, status=400)
    if not admin_chat.set_feedback(request.user, message_id, value, str(body.get("note") or "")):
        raise Http404
    if not is_json:  # the plain form on the history page
        messages.success(request, _("Thank you. Your rating was saved."))
        return redirect(reverse("admin:ai_chat_history"))
    return JsonResponse({"ok": True, "value": value})


register_admin_view("ai-eval/", ai_eval_view, name="ai_eval", permission=PERMISSION)
register_admin_view("ai-chat-history/", chat_history_view, name="ai_chat_history", permission="admin.copilot")
register_admin_view("ai-chat-feedback/<int:message_id>/", chat_feedback_view, name="ai_chat_feedback",
                    permission="admin.copilot")
register_page("ai", title_en="AI evaluation set", title_ar="مجموعة تقييم الذكاء الاصطناعي",
              icon="fact_check", url_name="admin:ai_eval", permission=PERMISSION)
register_page("ai", title_en="Assistant conversation", title_ar="محادثة المساعد",
              icon="forum", url_name="admin:ai_chat_history", permission="admin.copilot")
