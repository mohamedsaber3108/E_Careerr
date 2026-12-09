"""Analytics pages inside the Django admin (spec 08 requirements 4 and 5).

* Four dashboards (candidate, company, scraping, revenue) from apps/analytics/dashboards.py, with the same numbers
  as the old API. Needs `reports.view`.
* Segment builder with a live audience count (apps/analytics/segments.py).
* Data dictionary: every metric, its definition and the table or event it is computed from
  (apps/analytics/dictionary.py, which a test keeps in step with dashboards.py).
* Win-back: detect, AI draft (stays a draft), edit, send to the approvals queue, approve by a second person,
  results against the holdout. Rules are in apps/analytics/winback.py and are not repeated here.
"""
from __future__ import annotations

from functools import partial

from django.contrib import admin, messages
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext_lazy as _

from apps.analytics import dashboards, dictionary, segments, winback
from apps.analytics.models import Segment, WinbackDraft
from apps.core import approvals
from apps.core.admin_gates import gated, table_probe
from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record_strict
from apps.core.flags import is_enabled
from apps.core.models import ApprovalRequest

# Gate (spec 01 req 1.2). Old registry: flag analytics_console (seeded OFF), probe = the dictionary endpoint.
register_admin_view, register_page = gated(register_admin_view, register_page, flag="analytics_console",
                                           probe=table_probe("analytics.Segment", "analytics.WinbackDraft"))


def _ar() -> bool:
    return (translation.get_language() or "en").startswith("ar")


def _ctx(request, title, **extra):
    return {**admin.site.each_context(request), "title": title, **extra}


# ── dashboards ────────────────────────────────────────────────────────────────
def _dashboard(request, name):
    days = dashboards.clamp_days(request.GET.get("days"))
    data = dashboards.build(name, days)
    rows = []
    for key, value in data["metrics"].items():
        m = dictionary.BY_KEY.get(key)
        rows.append({
            "key": key, "value": value,
            "pairs": sorted(value.items()) if isinstance(value, dict) else None,
            "label": (m.label_ar if _ar() else m.label_en) if m else key,
            "definition": (m.definition_ar if _ar() else m.definition_en) if m else "",
            "source": m.source if m else "",
        })
    ctx = _ctx(request, dict(DASHBOARD_TITLES)[name], rows=rows, days=days, name=name, generated_at=data["generated_at"],
               top_events=dashboards.top_events(days) if name == "candidate" else [],
               windows=(7, 30, 90), dictionary_url=reverse("admin:analytics_dictionary"))
    return TemplateResponse(request, "admin/analytics/dashboard.html", ctx)


DASHBOARD_TITLES = [("candidate", _("Candidate dashboard")), ("company", _("Company dashboard")),
                    ("scraping", _("Scraping dashboard")), ("revenue", _("Revenue dashboard"))]
_AR_TITLES = {"candidate": "لوحة المرشحين", "company": "لوحة الشركات", "scraping": "لوحة الجمع", "revenue": "لوحة الإيرادات"}
_AREAS = {"candidate": ("users", "person_search"), "company": ("monitoring", "apartment"),
          "scraping": ("monitoring", "travel_explore"), "revenue": ("monitoring", "monitoring")}
for _name, _title in DASHBOARD_TITLES:
    register_admin_view(f"analytics-{_name}/", partial(_dashboard, name=_name), name=f"analytics_{_name}",
                        permission="reports.view")
    register_page(_AREAS[_name][0], title_en=str(_title), title_ar=_AR_TITLES[_name], icon=_AREAS[_name][1],
                  url_name=f"admin:analytics_{_name}", permission="reports.view")


# ── data dictionary ───────────────────────────────────────────────────────────
def _dictionary(request):
    dash = request.GET.get("dashboard", "")
    rows = [r for r in dictionary.as_rows() if not dash or r["dashboard"] == dash]
    return TemplateResponse(request, "admin/analytics/dictionary.html",
                            _ctx(request, _("Data dictionary"), rows=rows, dashboards=dictionary.DASHBOARDS, dash=dash))


register_admin_view("analytics-dictionary/", _dictionary, name="analytics_dictionary", permission="reports.view")
register_page("monitoring", title_en="Data dictionary", title_ar="قاموس البيانات", icon="menu_book",
              url_name="admin:analytics_dictionary", permission="reports.view")


# ── segment builder ───────────────────────────────────────────────────────────
def _segment_builder(request):
    from apps.analytics.admin import SegmentForm

    seg = Segment.objects.filter(pk=request.GET.get("id") or request.POST.get("id") or 0).first()
    preview = None
    if request.method == "POST":
        form = SegmentForm(request.POST, instance=seg)
        if form.is_valid():
            if request.POST.get("action") == "save":
                if not _role_ok(request, "reports.view"):
                    raise PermissionDenied
                try:
                    with transaction.atomic():
                        obj = form.save(commit=False)
                        if obj.created_by_id is None:
                            obj.created_by = request.user
                        obj.save()
                        record_strict(request=request, action="analytics.segment.save", target=f"segment:{obj.pk} {obj.name}",
                                      after={"definition": obj.definition})
                except AuditWriteFailed:
                    messages.error(request, _("The change was not saved because the audit log is unavailable."))
                else:
                    messages.success(request, _("Segment saved."))
                    return HttpResponseRedirect(f"{reverse('admin:analytics_segment_builder')}?id={obj.pk}")
            elif request.POST.get("action") == "refresh" and seg is not None:
                try:
                    with transaction.atomic():
                        seg = Segment.objects.get(pk=seg.pk)  # the saved definition, not unsaved form edits
                        snap = segments.refresh(seg, trigger="manual", user=request.user)
                        record_strict(request=request, action="analytics.segment.refresh",
                                      target=f"segment:{seg.pk} {seg.name}", after={"count": snap.count})
                except AuditWriteFailed:
                    messages.error(request, _("The change was not saved because the audit log is unavailable."))
                else:
                    messages.success(request, _("Segment counted again."))
                    return HttpResponseRedirect(f"{reverse('admin:analytics_segment_builder')}?id={seg.pk}")
            else:
                from apps.core import admin_jobs

                if admin_jobs.segment_is_big():  # M4.4: counting a large audience runs in the background
                    return admin_jobs.started(request, admin_jobs.enqueue(
                        "segment.preview", {"definition": form.definition}, request=request))
                preview = segments.preview(form.definition)
    else:
        form = SegmentForm(instance=seg)
        if seg is not None:
            try:
                preview = segments.preview(seg.definition, cache_key=f"{seg.pk}:{int(seg.updated_at.timestamp())}")
            except segments.SegmentError:
                preview = None
    sample = history = None
    if seg is not None:
        history = list(seg.snapshots.all()[:20])
        if _role_ok(request, "users.view"):  # sample records need the right to look up users
            try:
                sample = segments.sample(seg.definition)
            except segments.SegmentError:
                sample = []
    ctx = _ctx(request, _("Segment builder"), form=form, preview=preview, segment=seg, catalogue=segments.catalogue(),
               sample=sample, history=history, can_see_sample=_role_ok(request, "users.view"),
               saved=Segment.objects.all()[:100], list_url=reverse("admin:analytics_segment_changelist"))
    return TemplateResponse(request, "admin/analytics/segment_builder.html", ctx)


register_admin_view("analytics-segments/", _segment_builder, name="analytics_segment_builder", permission="reports.view")
register_page("users", title_en="Segment builder", title_ar="منشئ الشرائح", icon="filter_alt",
              url_name="admin:analytics_segment_builder", permission="reports.view")


# ── win-back ──────────────────────────────────────────────────────────────────
def _approval(draft):
    return ApprovalRequest.objects.filter(pk=draft.approval_id).first() if draft.approval_id else None


def _flash_error(request, exc):
    texts = {"ai_unavailable": _("The AI service is not available right now. Nothing was drafted."),
             "offer_not_allowed": _("Win-back messages are reminders and help only. Remove any discount, price or offer."),
             "link_not_allowed": _("Do not put links or addresses in the text. The platform adds them."),
             "bad_kind": _("Unknown group.")}
    messages.error(request, texts.get(getattr(exc, "code", ""), _("The message could not be saved.")))


def _winback(request):
    here = reverse("admin:analytics_winback")
    if request.method == "POST":
        action = request.POST.get("action")
        if not _role_ok(request, "notifications.manage"):
            raise PermissionDenied
        if action == "detect":
            cache.delete("analytics:winback:counts:v1")
            winback.overview_counts()
            messages.success(request, _("Groups counted again."))
        elif action == "draft":
            if not is_enabled(winback.FLAG, default=False):
                messages.error(request, _("Win-back is switched off. Turn on the 'winback' switch first."))
            else:
                try:
                    with transaction.atomic():
                        d = winback.generate_draft(request.POST.get("kind", ""), request.user)
                        record_strict(request=request, action="analytics.winback.draft", target=f"winback:{d.pk} {d.kind}")
                except winback.WinbackError as exc:
                    _flash_error(request, exc)
                except AuditWriteFailed:
                    messages.error(request, _("The change was not saved because the audit log is unavailable."))
                else:
                    messages.success(request, _("Draft saved. Nothing is sent until a second person approves it."))
                    return HttpResponseRedirect(reverse("admin:analytics_winback_draft", args=[d.pk]))
        return HttpResponseRedirect(here)
    counts = winback.overview_counts()
    try:
        discount = float(request.GET.get("discount") or 0)
    except ValueError:
        discount = 0.0
    kinds = []
    for k in winback.KINDS:
        size = counts["counts"].get(k, 0)
        est = winback.return_estimate(k)
        m = winback.margin_impact(k, size, est, discount)
        kinds.append({"key": k, "label": dict(WinbackDraft.KINDS)[k], "count": size, "estimate": est, "margin": m,
                      "p_pct": None if est["probability"] is None else round(est["probability"] * 100, 1),
                      "low_pct": None if est["low"] is None else round(est["low"] * 100, 1),
                      "high_pct": None if est["high"] is None else round(est["high"] * 100, 1),
                      "revenue": None if m["revenue_minor"] is None else m["revenue_minor"] / 100,
                      "discount_cost": None if m["discount_minor"] is None else m["discount_minor"] / 100,
                      "net": None if m["net_minor"] is None else m["net_minor"] / 100})
    drafts = []
    for d in WinbackDraft.objects.all()[:30]:
        drafts.append({"d": d, "state": winback.state_of(d, _approval(d)),
                       "url": reverse("admin:analytics_winback_draft", args=[d.pk])})
    ctx = _ctx(request, _("Win-back"), kinds=kinds, discount=min(50.0, max(0.0, discount)), counted_at=counts.get("counted_at"), settings=winback.settings_view(),
               switch_on=is_enabled(winback.FLAG, default=False), drafts=drafts,
               can_manage=_role_ok(request, "notifications.manage"),
               targets_url=reverse("admin:analytics_winbacktarget_changelist"),
               picks_url=reverse("admin:analytics_dailypick_changelist"))
    return TemplateResponse(request, "admin/analytics/winback.html", ctx)


def _winback_draft(request, draft_id):
    d = WinbackDraft.objects.filter(pk=draft_id).first()
    if d is None:
        raise Http404
    here = reverse("admin:analytics_winback_draft", args=[d.pk])
    if request.method == "POST":
        action = request.POST.get("action")
        if not _role_ok(request, "notifications.manage"):
            raise PermissionDenied
        try:
            with transaction.atomic():
                d = WinbackDraft.objects.select_for_update().get(pk=d.pk)
                appr = _approval(d)
                if action == "save":
                    if not winback.editable(d, appr):
                        messages.error(request, _("Only a draft can be edited."))
                    else:
                        fields = winback.clean_text({k: request.POST.get(k, "") for k in
                                                     ("subject_en", "body_en", "subject_ar", "body_ar")})
                        for k, v in fields.items():
                            setattr(d, k, v)
                        d.status, d.approval_id = "draft", None
                        d.save()
                        record_strict(request=request, action="analytics.winback.edit", target=f"winback:{d.pk}")
                        messages.success(request, _("Draft saved."))
                elif action == "submit":
                    if not winback.editable(d, appr):
                        messages.error(request, _("This draft was already submitted."))
                    else:
                        size = len(winback.audience(d.kind))
                        if size == 0:
                            messages.error(request, _("Nobody can be messaged in this group right now."))
                        else:
                            req = approvals.create_request(
                                user=request.user, action=winback.ACTION, payload={"draft_id": d.pk}, request=request,
                                summary=f"Win-back reminder ({d.kind}): about {size} users, "
                                        f"{int(winback.holdout_share() * 100)}% held out")
                            d.status, d.approval_id = "pending", req.pk
                            d.save(update_fields=["status", "approval_id"])
                            messages.success(request, _("Sent to the approvals queue. A second person must approve it."))
                elif action in ("approve", "reject"):
                    if appr is None or d.status != "pending":
                        messages.error(request, _("This draft is not waiting for approval."))
                    else:
                        approvals.decide(approval_id=appr.pk, approver=request.user, approve=action == "approve",
                                         note=request.POST.get("note", ""), request=request)
                        messages.success(request, _("Decision recorded."))
        except winback.WinbackError as exc:
            _flash_error(request, exc)
        except approvals.ApprovalError as exc:
            messages.error(request, str(exc))
        except AuditWriteFailed:
            messages.error(request, _("The change was not saved because the audit log is unavailable."))
        return HttpResponseRedirect(here)
    appr = _approval(d)
    draft_title = _("Win-back draft")
    ctx = _ctx(request, f"{draft_title} #{d.pk}", d=d, state=winback.state_of(d, appr),
               editable=winback.editable(d, appr), approval=appr, results=winback.results(d) if d.approved_at else None,
               settings=winback.settings_view(), can_manage=_role_ok(request, "notifications.manage"),
               can_decide=_role_ok(request, "approvals.decide"), mine=bool(appr and appr.requested_by_id == request.user.pk),
               back_url=reverse("admin:analytics_winback"))
    return TemplateResponse(request, "admin/analytics/winback_draft.html", ctx)


register_admin_view("analytics-winback/", _winback, name="analytics_winback", permission="reports.view")
register_admin_view("analytics-winback/<int:draft_id>/", _winback_draft, name="analytics_winback_draft",
                    permission="reports.view")
register_page("users", title_en="Win-back", title_ar="استعادة المستخدمين", icon="campaign",
              url_name="admin:analytics_winback", permission="reports.view")

from . import admin_reports  # noqa: E402,F401  (report builder page, spec 10.6)
from . import admin_forecasts  # noqa: E402,F401  (forecast page, ADM-23)
