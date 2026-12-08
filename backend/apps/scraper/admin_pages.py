"""
Django admin pages for jobs, scraping and company administration (admin-cp jobs task, master spec 13.2).

* A reason form for every sensitive write (`jobs_action`, `source_action`, `company_action`). Changelist actions
  redirect here with the selected ids; the form asks for a reason, then the write goes through the SAME code the
  old console API used (apps/core/admin_api_sources.py, admin_api_blocklist.py, admin_api_companies.py,
  jobs/admin_bulk.py, jobs/company_claim.py). Those views are called as plain functions through `call_view`, so the
  compliance guard (assert_can_activate), the audit row (record_strict, same transaction) and every business rule
  stay in one place. Nothing here flips a field with `.update()`.
* Scraper operations page, aggregation analytics page and the employer verification queue.

Step-up codes: the old API asked for a step-up code on some writes. The Django admin already needs a 2-step
sign-in for every staff member (apps/accounts/mfa.py), so the class-level permission checks are replaced by
`_role_ok(request, <code>)` on each action.
"""
from __future__ import annotations

import io
import json
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpRequest, HttpResponseRedirect
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _

from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page

logger = logging.getLogger(__name__)

MAX_IDS = 100


# ── Call an existing API view as a plain function ────────────────────────────
@dataclass
class Outcome:
    ok: bool
    message: str = ""
    code: str = ""
    data: object = None


def call_view(view_cls, request, *, method: str = "post", data: dict | None = None, query: dict | None = None,
              **kwargs) -> Outcome:
    """Run `view_cls().<method>()` for the signed-in admin. Class-level permission checks do not run (the caller
    checks the role code); the view's own rules, compliance guard and audit write do."""
    from django.http import QueryDict
    from rest_framework.exceptions import APIException
    from rest_framework.parsers import JSONParser
    from rest_framework.request import Request

    fake = HttpRequest()
    fake.method = method.upper()
    fake.path, fake.path_info = request.path, request.path_info
    fake.META = dict(request.META)
    fake.user = request.user
    fake.session = getattr(request, "session", None)
    fake.resolver_match = getattr(request, "resolver_match", None)
    qd = QueryDict(mutable=True)
    for k, v in (query or {}).items():
        qd[k] = v
    fake.GET = qd
    raw = json.dumps(data or {}).encode()
    fake.META["CONTENT_TYPE"] = "application/json"
    fake.META["CONTENT_LENGTH"] = str(len(raw))
    fake._body = raw
    fake._stream = io.BytesIO(raw)
    fake._read_started = False
    drf = Request(fake, parsers=[JSONParser()])
    drf.user = request.user
    view = view_cls()
    view.request, view.args, view.kwargs, view.format_kwarg, view.headers = drf, (), kwargs, None, {}
    try:
        resp = getattr(view, method.lower())(drf, **kwargs)
    except APIException as exc:
        return Outcome(False, str(exc.detail), "api_error")
    body = resp.data if isinstance(resp.data, dict) else {}
    errors = body.get("errors") or {}
    return Outcome(resp.status_code < 400, str(body.get("message") or ""), str(errors.get("code") or ""),
                   body.get("data"))


# ── Reason-form actions ──────────────────────────────────────────────────────
@dataclass
class AdminAction:
    key: str
    area: str  # jobs | source | company
    title: object
    permission: str
    load: Callable  # (ids: list[str]) -> list of objects, [None] for an action without a target
    label: Callable  # object -> text
    run: Callable  # (request, obj, reason, extra: dict) -> Outcome
    fields: tuple = ()  # (name, label, required, choices or None)
    needs_ids: bool = True
    danger: bool = False
    stepup: str = ""  # an apps.core.admin_stepup.ACTIONS key: ask for a fresh password or code before running


ACTIONS: dict[str, AdminAction] = {}


def _reg(**kw):
    a = AdminAction(**kw)
    ACTIONS[a.key] = a
    return a


def _pks(model, ids):
    return list(model._default_manager.filter(pk__in=[i for i in ids if str(i).isdigit()]))


def _uuid(obj):
    return str(obj.uuid)


def _source_loader(ids):
    from apps.jobs.models import Source

    return _pks(Source, ids)


def _src(label_attr="name"):
    return lambda o: f"{o.name} ({o.slug})"


def _register_source_actions():
    from apps.core import admin_api_sources as api
    from apps.scraper.models import ScraperDeadLetter, SourceProposal

    def src_call(view):
        return lambda request, obj, reason, extra: call_view(view, request, data={"reason": reason},
                                                             source_uuid=_uuid(obj))

    for key, title, perm, view, danger in (
        ("source_enable", _("Enable (resume) sources"), "sources.manage", api.SourceResumeView, False),
        ("source_disable", _("Disable (pause) sources"), "sources.manage", api.SourcePauseView, True),
        ("source_archive", _("Archive sources"), "sources.manage", api.SourceArchiveView, True),
        ("source_run_now", _("Run sources now"), "sources.run", api.SourceRunNowView, False),
    ):
        _reg(key=key, area="source", title=title, permission=perm, load=_source_loader, label=_src(),
             run=src_call(view), danger=danger)

    def test_run(request, obj, reason, extra):
        out = call_view(api.SourceTestView, request, data={"reason": reason}, source_uuid=_uuid(obj))
        if out.ok and isinstance(out.data, dict):
            d = out.data
            out.message = str(_("Test: robots allowed=%(r)s, jobs found=%(n)s %(e)s")) % {
                "r": d.get("robots_allowed"), "n": d.get("jobs_found"), "e": d.get("error") or ""}
        return out

    _reg(key="source_test", area="source", title=_("Test sources (robots check and one dry fetch)"),
         permission="sources.manage", load=_source_loader, label=_src(), run=test_run)

    def dl_load(ids):
        return list(ScraperDeadLetter.objects.select_related("source").filter(pk__in=[i for i in ids if i.isdigit()]))

    def dl_call(view):
        return lambda request, obj, reason, extra: call_view(view, request, data={"reason": reason},
                                                             dl_uuid=_uuid(obj))

    dl_label = lambda o: f"{o.source.name}: {o.error[:80]}"  # noqa: E731
    _reg(key="dead_letter_retry", area="source", title=_("Retry dead letters"), permission="sources.run",
         load=dl_load, label=dl_label, run=dl_call(api.DeadLetterRetryView))
    _reg(key="dead_letter_dismiss", area="source", title=_("Dismiss dead letters"), permission="sources.run",
         load=dl_load, label=dl_label, run=dl_call(api.DeadLetterDismissView), danger=True)

    def prop_load(ids):
        return _pks(SourceProposal, ids)

    _reg(key="proposal_dismiss", area="source", title=_("Reject source proposals"), permission="sources.manage",
         load=prop_load, label=lambda o: f"{o.name} ({o.origin})",
         run=lambda request, obj, reason, extra: call_view(api.ProposalDismissView, request,
                                                           data={"reason": reason}, proposal_uuid=_uuid(obj)),
         danger=True)

    def prop_approve(request, obj, reason, extra):
        from apps.scraper.source_proposal import SLUG_RULES

        platform = obj.platform if obj.platform in SLUG_RULES else ""
        url = (obj.board_url if platform else obj.careers_url) or obj.board_url or obj.careers_url
        if not url:
            return Outcome(False, str(_("This proposal has no careers address to create a source from.")))
        return call_view(api.SourceFromUrlView, request, data={
            "reason": reason, "url": url, "name": obj.name, "platform": platform, "slug": obj.slug,
            "compliance_note": extra.get("compliance_note", ""), "proposal": str(obj.uuid)})

    _reg(key="proposal_approve", area="source", title=_("Approve source proposals (creates a paused source)"),
         permission="sources.manage", load=prop_load, label=lambda o: f"{o.name} ({o.origin})", run=prop_approve,
         fields=(("compliance_note", _("Compliance note (robots, terms review)"), True, None),))

    def backfill(request, obj, reason, extra):
        """M13.2d: one bounded backfill run through the normal run service (scrape_single_source)."""
        from datetime import date

        from apps.core.audit import AuditWriteFailed, record_strict
        from apps.core.flags import is_enabled
        from apps.scraper import run_limits
        from apps.scraper.compliance import SourceNotCompliant, assert_can_activate
        from apps.scraper.tasks import scrape_single_source

        try:
            start, end = date.fromisoformat(extra["backfill_from"]), date.fromisoformat(extra["backfill_to"])
            run_limits.parse_window(start, end)
        except ValueError as exc:
            return Outcome(False, str(exc))
        if obj.archived_at:
            return Outcome(False, str(_("The source is archived.")), "archived")
        if not is_enabled("scraping"):
            return Outcome(False, str(_("Scraping is stopped. Switch `scraping` back on first.")), "scraping_stopped")
        try:
            assert_can_activate(obj)
        except SourceNotCompliant as exc:
            return Outcome(False, exc.reason, exc.code)
        try:
            with transaction.atomic():
                record_strict(request=request, action="sources.backfill", target=f"source:{obj.uuid}",
                              status_code=202, reason=reason[:500],
                              after={"from": start.isoformat(), "to": end.isoformat()})
        except AuditWriteFailed:
            return Outcome(False, str(_("The change was not saved because the audit log could not be written.")))
        scrape_single_source.delay(str(obj.id), start.isoformat(), end.isoformat())
        return Outcome(True, str(_("Backfill queued for %(a)s to %(b)s.")) % {"a": start, "b": end})

    _reg(key="source_backfill", area="source", title=_("Backfill sources (bounded date range)"),
         permission="sources.backfill", load=lambda ids: _source_loader(ids)[:api.MAX_BACKFILL], label=_src(),
         run=backfill, stepup="scraping_config",
         fields=(("backfill_from", _("Posted from (date)"), True, "date"),
                 ("backfill_to", _("Posted to (date)"), True, "date")))

    def conflict_load(ids):
        from apps.jobs.models import CompanyIdentityConflict

        return list(CompanyIdentityConflict.objects.select_related("company", "other_company")
                    .filter(pk__in=[i for i in ids if i.isdigit()]))

    conflict_label = lambda o: f"{o.company.name} / {o.other_company.name} ({o.reason})"  # noqa: E731
    for act, title, danger in (("link", _("Merge: link the rival company into the kept one"), True),
                               ("reassign", _("Re-point the ATS tenant at the rival company"), True),
                               ("dismiss", _("Dismiss conflict (no change)"), False),
                               ("unlink", _("Undo a link"), True)):
        _reg(key=f"conflict_{act}", area="source", title=title, permission="sources.manage", load=conflict_load,
             label=conflict_label, danger=danger,
             run=(lambda a: lambda request, obj, reason, extra: call_view(
                 api.IdentityConflictResolveView, request, data={"reason": reason, "action": a},
                 conflict_uuid=_uuid(obj)))(act))

    def stop_all(request, obj, reason, extra):
        return call_view(api.StopAllView, request, data={"reason": reason,
                                                         "terminate": extra.get("terminate") == "1"})

    _reg(key="stop_all", area="source", title=_("Pause ALL scraping now"), permission="sources.stop_all",
         load=lambda ids: [None], label=lambda o: str(_("All scraping (global switch)")), run=stop_all,
         needs_ids=False, danger=True, stepup="scraping_config",
         fields=(("terminate", _("Also stop tasks that are running now (emergency)"), False,
                  (("0", _("No, let running tasks finish")), ("1", _("Yes, terminate them")))),))

    def resume_all(request, obj, reason, extra):
        """Turn the global `scraping` switch back on. Mirrors StopAllView: the FeatureFlag row is saved (its
        post_save signal clears the flag cache) and the audit row is written in the same transaction."""
        from apps.core.audit import AuditWriteFailed, record_strict
        from apps.core.models import FeatureFlag

        try:
            with transaction.atomic():
                flag, _created = FeatureFlag.objects.select_for_update().get_or_create(
                    key="scraping", defaults={"label": "Scraping", "category": "scraping", "is_enabled": True})
                before = {"scraping_enabled": flag.is_enabled}
                flag.is_enabled = True
                flag.save(update_fields=["is_enabled"])
                record_strict(request=request, action="sources.resume_all", target="scraping", status_code=200,
                              reason=reason[:500], before=before, after={"scraping_enabled": True})
        except AuditWriteFailed:
            return Outcome(False, str(_("The change was not saved because the audit log could not be written.")))
        return Outcome(True)

    _reg(key="resume_all", area="source", title=_("Resume all scraping"), permission="sources.stop_all",
         load=lambda ids: [None], label=lambda o: str(_("All scraping (global switch)")), run=resume_all,
         needs_ids=False, stepup="scraping_config")


def _register_company_actions():
    from apps.core import admin_api_blocklist as bl
    from apps.core import admin_api_companies as co

    def bd_load(ids):
        from apps.verification.models import BlockedDomain

        return _pks(BlockedDomain, ids)

    bd_label = lambda o: f"{o.domain} ({'on' if o.is_active else 'off'})"  # noqa: E731
    _reg(key="blocklist_activate", area="company", title=_("Activate blocked domains"),
         permission="employers.verify", load=bd_load, label=bd_label,
         run=lambda request, obj, reason, extra: call_view(bl.BlockedDomainActivateView, request,
                                                           data={"reason": reason}, entry_uuid=_uuid(obj)))
    _reg(key="blocklist_deactivate", area="company", title=_("Deactivate blocked domains (rows are never deleted)"),
         permission="employers.verify", load=bd_load, label=bd_label, danger=True,
         run=lambda request, obj, reason, extra: call_view(bl.BlockedDomainDeactivateView, request,
                                                           data={"reason": reason}, entry_uuid=_uuid(obj)))

    def ep_load(ids):
        from apps.employers.models import EmployerProfile

        return list(EmployerProfile.objects.select_related("user", "company")
                    .filter(pk__in=[i for i in ids if i.isdigit()]))

    for decision, title, danger in (("approve", _("Approve company verification"), False),
                                    ("reject", _("Reject company verification"), True),
                                    ("revoke", _("Revoke company verification"), True)):
        _reg(key=f"verification_{decision}", area="company", title=title, permission="employers.verify",
             load=ep_load, label=lambda o: f"{o.company.name} / {o.user.email}", danger=danger,
             run=(lambda d: lambda request, obj, reason, extra: call_view(
                 co.AdminCompanyVerificationDecisionView, request, data={"decision": d, "reason": reason},
                 profile_id=obj.pk))(decision))

    def claim_load(ids):
        from apps.jobs.models import CompanyClaim

        return list(CompanyClaim.objects.select_related("company", "claimant")
                    .filter(pk__in=[i for i in ids if i.isdigit()]))

    def claim_run(verb):
        def run(request, obj, reason, extra):
            from apps.core.audit import AuditWriteFailed, record_strict
            from apps.core.models import ActivityLog
            from apps.jobs.company_claim import company_claim_service

            try:
                with transaction.atomic():
                    before = {"status": obj.status}
                    getattr(company_claim_service, verb)(obj, reviewed_by=request.user, note=reason)
                    ActivityLog.objects.create(user=request.user, action=f"{verb}_company_claim",
                                               target_type="CompanyClaim", target_id=str(obj.pk),
                                               metadata={"company": obj.company.name,
                                                         "claimant": obj.claimant.email})
                    record_strict(request=request, action=f"employers.claim.{verb}",
                                  target=f"company_claim:{obj.pk}", status_code=200, reason=reason[:500],
                                  before=before, after={"status": obj.status, "company": obj.company_id})
            except ValueError as exc:
                return Outcome(False, str(exc))
            except AuditWriteFailed:
                return Outcome(False, str(_("The change was not saved because the audit log could not be written.")))
            return Outcome(True)

        return run

    for verb, title, danger in (("approve", _("Approve company claims"), False),
                                ("reject", _("Reject company claims"), True),
                                ("revoke", _("Revoke company claims"), True)):
        _reg(key=f"claim_{verb}", area="company", title=title, permission="employers.verify", load=claim_load,
             label=lambda o: f"{o.company.name} / {o.claimant.email} ({o.status})", run=claim_run(verb),
             danger=danger)


def _register_job_actions():
    from apps.jobs import admin_bulk

    def job_load(ids):
        from apps.jobs.models import Job

        return _pks(Job, ids)

    label = lambda o: f"{o.title} @ {o.company.name}"  # noqa: E731

    def bulk(action):
        def run(request, obj, reason, extra):
            from apps.core.flags import is_enabled

            if not is_enabled("bulk_job_moderation", default=True):
                return Outcome(False, str(_("Bulk job changes are switched off (flag bulk_job_moderation).")))
            return call_view(admin_bulk.BulkModerateView, request,
                             data={"action": action, "reason": reason, "job_ids": [obj.pk]})

        return run

    _reg(key="job_publish", area="jobs", title=_("Publish jobs"), permission="jobs.moderate", load=job_load,
         label=label, run=bulk("approve"))
    _reg(key="job_archive", area="jobs", title=_("Archive jobs"), permission="jobs.moderate", load=job_load,
         label=label, run=bulk("reject"), danger=True)

    def scam(request, obj, reason, extra):
        from apps.core.audit import AuditWriteFailed, record_strict
        from apps.jobs.models import Job

        try:
            with transaction.atomic():
                job = Job.objects.select_for_update().get(pk=obj.pk)
                before = {"status": job.status, "quality_state": job.quality_state,
                          "legitimacy_score": job.legitimacy_score}
                flags = list(job.legitimacy_flags or [])
                if "marked_scam_by_admin" not in flags:
                    flags.append("marked_scam_by_admin")
                job.status, job.quality_state, job.legitimacy_score, job.legitimacy_flags = \
                    "archived", "rejected", 0.0, flags
                job.save(update_fields=["status", "quality_state", "legitimacy_score", "legitimacy_flags",
                                        "updated_at"])
                record_strict(request=request, action="job.mark_scam", target=f"job:{job.pk}", status_code=200,
                              reason=reason[:500], before=before,
                              after={"status": "archived", "quality_state": "rejected", "legitimacy_score": 0.0})
        except AuditWriteFailed:
            return Outcome(False, str(_("The change was not saved because the audit log could not be written.")))
        return Outcome(True)

    _reg(key="job_scam", area="jobs", title=_("Mark jobs as scam"), permission="jobs.moderate", load=job_load,
         label=label, run=scam, danger=True)


_registered = False


def ensure_registered():
    global _registered
    if not _registered:
        _register_source_actions()
        _register_company_actions()
        _register_job_actions()
        _registered = True


def action_redirect(request, key: str, queryset=None, ids=None):
    """Return the redirect a changelist action sends the admin to (reason form for `key`)."""
    from urllib.parse import urlencode

    ensure_registered()
    area = ACTIONS[key].area
    if ids is None:
        ids = list(queryset.values_list("pk", flat=True)[:MAX_IDS]) if queryset is not None else []
    qs = urlencode({"ids": ",".join(str(i) for i in ids), "next": request.get_full_path()})
    return HttpResponseRedirect(reverse(f"admin:{area}_action", kwargs={"key": key}) + "?" + qs)


def action_url(key: str, ids=(), next_url: str = "") -> str:
    from urllib.parse import urlencode

    ensure_registered()
    q = {"ids": ",".join(str(i) for i in ids)}
    if next_url:
        q["next"] = next_url
    return reverse(f"admin:{ACTIONS[key].area}_action", kwargs={"key": key}) + "?" + urlencode(q)


def _safe_next(request, fallback: str) -> str:
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return nxt
    return fallback


def _action_view(area: str, fallback_url_name: str):
    def view(request, key):
        ensure_registered()
        act = ACTIONS.get(key)
        if act is None or act.area != area:
            from django.http import Http404

            raise Http404
        if not _role_ok(request, act.permission):
            raise PermissionDenied
        raw = request.POST.get("ids") if request.method == "POST" else request.GET.get("ids", "")
        ids = [i for i in (raw or "").split(",") if i.strip()][:MAX_IDS]
        objs = act.load(ids) if (ids or not act.needs_ids) else []
        fallback = reverse(fallback_url_name)
        nxt = _safe_next(request, fallback)
        if not objs:
            messages.warning(request, _("Nothing selected."))
            return HttpResponseRedirect(nxt)
        errors: dict[str, str] = {}
        if request.method == "POST":
            reason = (request.POST.get("reason") or "").strip()
            extra = {}
            for name, _label, required, choices in act.fields:
                extra[name] = (request.POST.get(name) or "").strip()
                if required and not extra[name]:
                    errors[name] = str(_("This field is required."))
            if len(reason) < 3:
                errors["reason"] = str(_("A reason of at least 3 characters is required."))
            if not errors and act.stepup:
                from apps.core import admin_stepup

                gate = admin_stepup.require(request, act.stepup)
                if gate is not None:
                    return gate
            if not errors:
                done, failed = 0, 0
                for obj in objs:
                    try:
                        out = act.run(request, obj, reason, extra)
                    except Exception:  # noqa: BLE001 - one bad row must not stop the others
                        logger.exception("admin_action_failed key=%s", key)
                        out = Outcome(False, str(_("Unexpected error. The change was not saved.")))
                    if out.ok:
                        done += 1
                        if out.message:
                            messages.info(request, f"{act.label(obj)}: {out.message}")
                    else:
                        failed += 1
                        messages.error(request, f"{act.label(obj)}: {out.message or out.code}")
                if done:
                    messages.success(request, _("%(n)s item(s) updated: %(title)s") % {"n": done, "title": act.title})
                return HttpResponseRedirect(nxt)
        ctx = {**admin.site.each_context(request), "title": act.title, "action": act,
               "items": [act.label(o) for o in objs], "ids": ",".join(str(getattr(o, "pk", "")) for o in objs if o),
               "next": nxt, "errors": errors, "posted": request.POST,
               "fields": [{"name": n, "label": lbl, "required": req, "choices": None if ch == "date" else ch,
                          "is_date": ch == "date"} for n, lbl, req, ch in act.fields]}
        return render(request, "admin/scraper/action_form.html", ctx, status=400 if errors else 200)

    return view


jobs_action_view = _action_view("jobs", "admin:jobs_job_changelist")
source_action_view = _action_view("source", "admin:scraper_operations")
company_action_view = _action_view("company", "admin:employer_verification_queue")


# ── Pages ────────────────────────────────────────────────────────────────────
def _model_url(name: str, pk) -> str:
    try:
        return reverse(name, args=[pk])
    except NoReverseMatch:
        return ""


def scraper_operations(request):
    from django.db.models import Q

    from apps.core import admin_api_sources as api
    from apps.jobs.models import Source
    from apps.scraper import ops
    from apps.scraper.models import ScraperDeadLetter, ScraperRun

    ensure_registered()
    queue = call_view(api.QueueView, request, method="get")
    qdata = queue.data if isinstance(queue.data, dict) else {}
    week = timezone.now() - timedelta(days=7)
    here = request.get_full_path()
    runs = list(ScraperRun.objects.select_related("source").order_by("-started_at")[:25])
    anomalies = list(ScraperRun.objects.select_related("source").filter(started_at__gte=week)
                     .filter(Q(degraded=True) | Q(zero_yield_anomaly=True)).order_by("-started_at")[:25])
    zero_sources = list(Source.objects.filter(archived_at__isnull=True, consecutive_zero_yield_runs__gt=0)
                        .order_by("-consecutive_zero_yield_runs")[:25])
    dead = list(ScraperDeadLetter.objects.select_related("source").filter(status="pending")[:50])
    cap = ops.global_daily_cap()
    ctx = {
        **admin.site.each_context(request), "title": _("Scraper operations"),
        "scraping_enabled": qdata.get("scraping_enabled"), "workers": qdata.get("workers") or {},
        "counts": qdata.get("counts") or {}, "running": qdata.get("running") or [],
        "retrying": qdata.get("retrying") or [],
        "global_cap": cap, "global_used": ops.global_used_today() if cap else None,
        "runs": [{"run": r, "source_url": _model_url("admin:jobs_source_change", r.source_id),
                  "rate": f"{r.direct_apply_resolution_rate:.0%}"} for r in runs],
        "anomalies": [{"run": r, "source_url": _model_url("admin:jobs_source_change", r.source_id)} for r in anomalies],
        "zero_sources": [{"s": s, "url": _model_url("admin:jobs_source_change", s.pk),
                          "run_url": action_url("source_run_now", [s.pk], here)} for s in zero_sources],
        "dead": [{"d": d, "url": _model_url("admin:jobs_source_change", d.source_id),
                  "retry_url": action_url("dead_letter_retry", [d.pk], here),
                  "dismiss_url": action_url("dead_letter_dismiss", [d.pk], here)} for d in dead],
        "can_run": _role_ok(request, "sources.run"), "can_stop": _role_ok(request, "sources.stop_all"),
        "stop_url": action_url("stop_all", [], here), "resume_url": action_url("resume_all", [], here),
        "sources_url": _model_url_list("admin:jobs_source_changelist"),
        "dead_letters_url": _model_url_list("admin:scraper_scraperdeadletter_changelist"),
    }
    return render(request, "admin/scraper/operations.html", ctx)


def _model_url_list(name: str) -> str:
    try:
        return reverse(name)
    except NoReverseMatch:
        return ""


def aggregation_analytics(request):
    from apps.core import admin_api_sources as api

    try:
        days = min(max(int(request.GET.get("days", 7)), 1), 90)
    except ValueError:
        days = 7
    analytics = call_view(api.AnalyticsView, request, method="get", query={"days": str(days)})
    health = call_view(api.SourceHealthView, request, method="get", query={"days": str(days)})
    a = analytics.data if isinstance(analytics.data, dict) else {}
    h = (health.data or {}).get("results", []) if isinstance(health.data, dict) else []
    link = a.get("direct_link_validity")
    ctx = {
        **admin.site.each_context(request), "title": _("Job aggregation analytics"), "days": days,
        "day_options": (1, 7, 30, 90), "a": a, "health": h,
        "runs": a.get("runs") or {}, "jobs": a.get("jobs") or {},
        "link_rate": f"{link:.1%}" if link is not None else None,
        "failure_rate": (f"{(a.get('runs') or {}).get('failed', 0) / (a.get('runs') or {}).get('total'):.1%}"
                         if (a.get("runs") or {}).get("total") else None),
        "error": "" if analytics.ok else (analytics.message or analytics.code),
    }
    return render(request, "admin/scraper/analytics.html", ctx)


STATES = ("pending", "verified", "rejected", "all")


def employer_verification_queue(request):
    from apps.core import admin_api_companies as co

    ensure_registered()
    state = request.GET.get("state", "pending")
    if state not in STATES:
        state = "pending"
    query = {"state": state, "page": request.GET.get("page", "1")}
    if request.GET.get("q"):
        query["search"] = request.GET["q"][:100]
    res = call_view(co.AdminCompanyVerificationListView, request, method="get", query=query)
    body = res.data if isinstance(res.data, dict) else {}
    here = request.get_full_path()
    rows = []
    for r in body.get("results", []) if isinstance(body, dict) else []:
        rows.append({**r, "company_url": _model_url("admin:jobs_company_change", r["company"]["id"]),
                     "approve_url": action_url("verification_approve", [r["id"]], here),
                     "reject_url": action_url("verification_reject", [r["id"]], here),
                     "revoke_url": action_url("verification_revoke", [r["id"]], here)})
    ctx = {**admin.site.each_context(request), "title": _("Company verification queue"), "rows": rows,
           "state": state, "states": STATES, "q": request.GET.get("q", ""), "meta": body,
           "error": "" if res.ok else (res.message or res.code),
           "can_decide": _role_ok(request, "employers.verify")}
    return render(request, "admin/scraper/verification_queue.html", ctx)


def _register():
    register_admin_view("jobs-action/<slug:key>/", jobs_action_view, name="jobs_action", permission="jobs.moderate")
    register_admin_view("source-action/<slug:key>/", source_action_view, name="source_action",
                        permission="sources.view")
    register_admin_view("company-action/<slug:key>/", company_action_view, name="company_action",
                        permission="employers.verify")
    register_admin_view("scraper-operations/", scraper_operations, name="scraper_operations",
                        permission="sources.view")
    register_admin_view("aggregation-analytics/", aggregation_analytics, name="aggregation_analytics",
                        permission="sources.view")
    register_admin_view("employer-verification/", employer_verification_queue, name="employer_verification_queue",
                        permission="employers.verify")
    register_page("jobs", title_en="Scraper operations", title_ar="عمليات الجمع", icon="conveyor_belt",
                  url_name="admin:scraper_operations", permission="sources.view")
    register_page("jobs", title_en="Aggregation analytics", title_ar="تحليلات تجميع الوظائف", icon="insights",
                  url_name="admin:aggregation_analytics", permission="sources.view")
    register_page("companies", title_en="Verification queue", title_ar="طابور التوثيق", icon="verified",
                  url_name="admin:employer_verification_queue", permission="employers.verify")


_register()
