"""User 360 and Company 360 pages, saved views (spec 01 req 7, spec 04 req 2-3, master spec 5.3, steering 12).

  /admin/user-360/<id>/       users.view       one person: profile, CVs, applications, timeline, plan, payments, ...
  /admin/company-360/<id>/    employers.view   one company: verification, team, jobs, applicants, usage, quality
  /admin/saved-views/save/    django_admin.access   save the current changelist filters under a name
  /admin/saved-views/<uuid>/delete/

Every number comes from a query on the real tables. Writes go through the services the old console API used
(admin_user_views, admin_api_*, payments.admin_pricing) with the signed-in admin as the actor, so the audit row,
the staff protection rule and the approval rules stay in one place. A sensitive write asks for the authenticator
code (step-up) exactly like the API does.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponseRedirect, QueryDict
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.html import format_html
from django.utils.translation import gettext as _

from apps.core.admin_upgrade import _role_ok, register_admin_view

logger = logging.getLogger(__name__)
User = get_user_model()

FLAG_LABELS = {
    "no_cv_3d": "No CV after 3 days",
    "no_apply_14d": "No application after 14 days",
    "inactive_30d": "Inactive for 30 days",
}


# ── helpers ──────────────────────────────────────────────────────────────────
def _safe(name, fn, default=None):
    """One broken section must not hide the page: log it and show the section as empty."""
    try:
        return fn()
    except Exception:
        logger.exception("admin_360_section_failed section=%s", name)
        return default


def _sec(id_, title, *, headers=None, rows=None, facts=None, empty=None, note=None):
    return {"id": id_, "title": title, "headers": headers or [], "rows": rows or [], "facts": facts or [],
            "empty": empty, "note": note}


def _locked(id_, title, code):
    return _sec(id_, title, note=_("You do not have the permission for this section (%(code)s).") % {"code": code})


def _flat(prefix, value, out):
    """Turn nested profile data into label/value rows."""
    if isinstance(value, dict):
        for k, v in value.items():
            _flat(f"{prefix}{k}.", v, out)
    else:
        out.append((prefix.rstrip("."), _text(value)))


def _text(v):
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) if not isinstance(x, dict) else ", ".join(f"{a}: {b}" for a, b in x.items())
                         for x in v[:40])
    return "" if v is None else str(v)


def _dt(v):
    return v.isoformat(timespec="minutes") if v else ""


# ── step-up and calling the existing API views ───────────────────────────────
def _step_up_error(request) -> str | None:
    from apps.core.admin_exports import _step_up_error as impl

    return impl(request)


def _api(request, view_cls, method: str, payload: dict, **kwargs):
    """Run an existing admin API view as the signed-in admin. Returns (ok, message, data)."""
    from rest_framework.test import APIRequestFactory, force_authenticate

    req = getattr(APIRequestFactory(), method)(request.path, payload, format="json")
    for key in ("REMOTE_ADDR", "HTTP_USER_AGENT", "HTTP_X_FORWARDED_FOR", "HTTP_X_REQUEST_ID"):
        if key in request.META:
            req.META[key] = request.META[key]
    req.session = getattr(request, "session", None)
    # The admin route already passed the MFA gate (_guarded -> django_block_reason), so the API gate gets the same claim.
    force_authenticate(req, user=request.user, token={"mfa": True})
    resp = view_cls.as_view()(req, **kwargs)
    data = getattr(resp, "data", None)
    data = data if isinstance(data, dict) else {}
    ok = 200 <= resp.status_code < 300 and data.get("success", True)
    message = data.get("message") or ""
    detail = data.get("detail")
    if not message and isinstance(detail, str):
        message = detail
    if not message and isinstance(detail, dict):
        message = str(detail.get("detail") or detail.get("code") or "")
    errors = data.get("errors") or {}
    if not ok and errors.get("code") == "step_up_required":
        message = _("Confirm with your authenticator code first.")
    return ok, message or (_("Done.") if ok else _("The action was refused.")), data.get("data")


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _iso_expiry(post):
    value = (post.get("expires_at") or "").strip()
    return value or None


def _user_action(request, u, action: str, post):
    """Map a form to the existing service call. Returns (ok, message)."""
    from apps.core import admin_user_views as uv
    from apps.payments import admin_pricing as pricing

    reason = (post.get("reason") or "").strip()
    pk = u.pk
    if action == "suspend":
        return _api(request, uv.AdminUserSuspendView, "post", {"reason": reason}, user_id=pk)[:2]
    if action == "reactivate":
        return _api(request, uv.AdminUserReactivateView, "post", {"reason": reason}, user_id=pk)[:2]
    if action == "password_reset":
        return _api(request, uv.AdminUserPasswordResetView, "post", {"reason": reason}, user_id=pk)[:2]
    if action == "note":
        return _api(request, uv.AdminUserNoteView, "post", {"text": post.get("text", "")}, user_id=pk)[:2]
    if action == "subscription_grant":
        return _api(request, uv.AdminUserPlanView, "post",
                    {"plan_uuid": post.get("plan_uuid", ""), "reason": reason}, user_id=pk)[:2]
    if action in ("subscription_end", "entitlement_revoke") and not _is_uuid(post.get("sub_uuid" if action == "subscription_end" else "grant_uuid")):
        return False, _("The grant was not found.")
    if action == "subscription_end":
        return _api(request, uv.AdminUserPlanEndView, "delete", {"reason": reason}, user_id=pk,
                    sub_uuid=post.get("sub_uuid", ""))[:2]
    if action == "feature_grant":
        body = {"feature_key": post.get("feature_key", ""), "enabled": post.get("enabled") == "true", "reason": reason}
        if _iso_expiry(post):
            body["expires_at"] = _iso_expiry(post)
        return _api(request, uv.AdminUserFeatureGrantView, "post", body, user_id=pk)[:2]
    if action == "feature_grant_remove":
        try:
            override_id = int(post.get("override_id", ""))
        except ValueError:
            return False, _("The grant was not found.")
        return _api(request, uv.AdminUserFeatureGrantEndView, "delete", {"reason": reason}, user_id=pk,
                    override_id=override_id)[:2]
    if action == "entitlement_grant":
        kind = post.get("kind", "")
        body = {"target_type": "user", "target_id": str(pk), "kind": kind, "reason": reason}
        if _iso_expiry(post):
            body["expires_at"] = _iso_expiry(post)
        if kind == "plan":
            body["plan"] = post.get("plan", "")
        else:
            body["feature"] = post.get("feature", "")
        if kind in ("extra_limit", "ai_credits"):
            try:
                body["payload"] = {"amount": int(post.get("amount", ""))}
            except ValueError:
                return False, _("Enter a whole number for the amount.")
        elif kind == "feature_override":
            raw = (post.get("value") or "").strip()
            low = raw.lower()
            value = True if low == "true" else False if low == "false" else int(raw) if raw.lstrip("-").isdigit() else raw
            body["payload"] = {"value": value}
        return _api(request, pricing.GrantListCreateView, "post", body)[:2]
    if action == "entitlement_revoke":
        return _api(request, pricing.GrantRevokeView, "delete", {"reason": reason}, uuid=post.get("grant_uuid", ""))[:2]
    return False, _("Unknown action.")


SENSITIVE_ACTIONS = {"suspend", "reactivate", "password_reset", "subscription_grant", "subscription_end",
                     "feature_grant", "feature_grant_remove", "entitlement_grant", "entitlement_revoke"}
NEEDS_REASON = SENSITIVE_ACTIONS


# ── User 360 ─────────────────────────────────────────────────────────────────
def link_for_user(user_id):
    """HTML link for the user change page (Lead: add as a read-only field)."""
    return format_html('<a href="{}">{}</a>', reverse("admin:user_360", args=[user_id]), _("Open 360 view"))


def _user_sections(request, u):
    from apps.core import admin_api_candidates as cand
    from apps.core import rbac
    from apps.core.models import ActivityLog, AdminUserNote, AuditEvent

    can = lambda code: _role_ok(request, code)  # noqa: E731
    sections: list[dict] = []
    is_candidate = u.role in cand.CANDIDATE_ROLES and not getattr(u, "is_deleted", False)
    candidate_ok = can("candidates.view")

    # overview
    from apps.accounts import mfa

    device = _safe("mfa", lambda: mfa.get_device(u))
    flags_found = _safe("flags", lambda: cand._user_flags(u), []) if (is_candidate and candidate_ok) else []
    joined = getattr(u, "created_at", None) or getattr(u, "date_joined", None)
    sections.append(_sec("overview", _("Overview"), facts=[
        (_("Email"), u.email), (_("Name"), f"{u.first_name} {u.last_name}".strip()), (_("Role"), u.role),
        (_("Status"), _("Active") if u.is_active else _("Suspended")),
        (_("Joined"), _dt(joined)), (_("Last sign-in"), _dt(u.last_login)),
        (_("Staff roles"), ", ".join(sorted(rbac.user_roles(u))) or "-"),
        (_("Two-step sign-in"), _("Confirmed") if device and device.confirmed else _("Not set up")),
    ]))

    # 04-2.2 drop-off flags
    if is_candidate and candidate_ok:
        sections.append(_sec("flags", _("Activation and drop-off flags"), facts=[
            (_(FLAG_LABELS[f]), _("Yes") if f in flags_found else _("No")) for f in cand._DROP_FLAGS]))

    # profile and CVs (candidate data: candidates.view)
    if not candidate_ok:
        sections.append(_locked("profile", _("Profile and CVs"), "candidates.view"))
    else:
        prof = _safe("profile", lambda: cand._profile(u))
        career = _safe("career", lambda: cand._career(u))
        rows: list = []
        if prof:
            _flat("", {k: v for k, v in prof.items() if k != "cv"}, rows)
        if career:
            _flat("career.", {k: v for k, v in career.items() if k != "cv"}, rows)
        sections.append(_sec("profile", _("Profile"), headers=[_("Field"), _("Value")], rows=[list(r) for r in rows],
                             empty=_("This account has no profile yet.")))
        cv_rows = []
        for source, cv in (("profile", (prof or {}).get("cv")), ("career", (career or {}).get("cv"))):
            if cv:
                cv_rows.append([source, _("Yes") if cv.get("has_file") else _("No"), cv.get("parse_status") or "-",
                                cv.get("parsed_at") or "-"])
        for r in _safe("resumes", lambda: cand._resumes(u), []):
            cv_rows.append([r["title"] or "resume", _("Built in app"), "-", r["updated_at"] or "-"])
        sections.append(_sec("cvs", _("CVs and parsing status"),
                             headers=[_("Source"), _("File uploaded"), _("Parsing status"), _("Parsed at / updated")],
                             rows=cv_rows, empty=_("No CV on this account.")))

        def _apps():
            from apps.employers.models import JobApplication

            qs = JobApplication.objects.filter(user=u).select_related("job")
            return [[_dt(a.applied_at), a.job.title if a.job_id else "-", a.status] for a in qs[:25]], qs.count()

        app_rows, app_total = _safe("applications", _apps, ([], 0))
        sections.append(_sec("applications", _("Applications"), headers=[_("Applied"), _("Job"), _("Status")],
                             rows=app_rows, empty=_("No applications."),
                             note=_("%(n)s application(s) in total.") % {"n": app_total}))

    # timeline
    def _timeline():
        events = []
        for log in ActivityLog.objects.filter(user=u).order_by("-created_at")[:40]:
            events.append((log.created_at, "activity", f"{log.action} {log.target_type} {log.target_id}".strip()))
        try:
            from apps.events.models import EventLog

            for e in EventLog.objects.filter(user_id=u.pk).order_by("-created_at")[:40]:
                events.append((e.created_at, "event", str(e.event_type)))
        except Exception:
            pass
        from apps.employers.models import JobApplication

        for a in JobApplication.objects.filter(user=u).select_related("job").order_by("-applied_at")[:20]:
            events.append((a.applied_at, "application", f"{a.job.title} ({a.status})" if a.job_id else a.status))
        for n in AdminUserNote.objects.filter(user=u).order_by("-created_at")[:10]:
            events.append((n.created_at, "note", "Staff note added"))
        events.sort(key=lambda e: e[0], reverse=True)
        return [[_dt(t), kind, text[:200]] for t, kind, text in events[:60]]

    sections.append(_sec("timeline", _("Activity timeline"), headers=[_("When"), _("Type"), _("What")],
                         rows=_safe("timeline", _timeline, [])))

    # payments
    if can("finance.view"):
        def _orders():
            from apps.payments.models import Order

            return [[_dt(o.created_at), o.reference, f"{o.total} {o.currency}", o.status]
                    for o in Order.objects.filter(user=u).order_by("-created_at")[:20]]

        sections.append(_sec("payments", _("Payments"), headers=[_("Date"), _("Reference"), _("Total"), _("Status")],
                             rows=_safe("payments", _orders, []), empty=_("No orders.")))
    else:
        sections.append(_locked("payments", _("Payments"), "finance.view"))

    # Rashid usage: metadata only
    def _rashid():
        from apps.rashid.models import RashidUsage

        return [[r.date.isoformat(), r.tokens_used] for r in RashidUsage.objects.filter(user=u).order_by("-date")[:14]]

    sections.append(_sec("rashid", _("Rashid usage (counts only, no messages)"), headers=[_("Day"), _("Tokens used")],
                         rows=_safe("rashid", _rashid, []), empty=_("No Rashid usage.")))

    # consents
    def _consents():
        from apps.legal.models import ConsentRecord

        out = []
        for c in ConsentRecord.objects.filter(user=u).select_related("purpose").order_by("-created_at")[:20]:
            purpose = getattr(c.purpose, "code", None) or str(c.purpose)
            out.append([_dt(c.created_at), purpose, c.status, c.method or "-"])
        return out

    sections.append(_sec("consents", _("Consents"), headers=[_("When"), _("Purpose"), _("Status"), _("Method")],
                         rows=_safe("consents", _consents, []), empty=_("No consent records.")))

    # sessions (token ids are never shown)
    def _sessions():
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

        qs = OutstandingToken.objects.filter(user=u, expires_at__gt=timezone.now()).exclude(
            blacklistedtoken__isnull=False).order_by("-created_at")
        return [[_dt(t.created_at), _dt(t.expires_at)] for t in qs[:20]]

    sections.append(_sec("sessions", _("Sessions"), headers=[_("Signed in"), _("Expires")],
                         rows=_safe("sessions", _sessions, []), empty=_("No active sessions.")))

    # notes
    notes = _safe("notes", lambda: [[_dt(n.created_at), n.author.email if n.author_id else "-", n.text]
                                    for n in AdminUserNote.objects.filter(user=u).select_related("author")[:50]], [])
    sections.append(_sec("notes", _("Notes"), headers=[_("When"), _("By"), _("Note")], rows=notes,
                         empty=_("No notes.")))

    # audit (01-4.2)
    if can("audit.view"):
        audit = _safe("audit", lambda: [
            [_dt(e.created_at), e.actor_email or "-", e.action, e.result, e.reason or "-"]
            for e in AuditEvent.objects.filter(Q(target=f"user:{u.pk}") | Q(target__startswith=f"user:{u.pk} "))
            .order_by("-created_at")[:40]], [])
        sections.append(_sec("audit", _("Audit entries"),
                             headers=[_("When"), _("Actor"), _("Action"), _("Result"), _("Reason")], rows=audit,
                             empty=_("No audit entries for this user.")))
    else:
        sections.append(_locked("audit", _("Audit entries"), "audit.view"))
    return sections


def _user_plan_data(u):
    """Plan, entitlements and grants for the plan card (the forms live in the template)."""
    from apps.core.models import FeatureFlag, FeatureOverride, SubscriptionPlan, UserSubscription
    from apps.payments import entitlements as ent
    from apps.payments.models import Feature, Grant, Plan

    subs = list(UserSubscription.objects.filter(user=u).select_related("plan")[:10])
    snapshot = _safe("entitlements", lambda: ent.snapshot(u), {"features": [], "plan": None, "enforced": False})
    overrides = list(FeatureOverride.objects.filter(scope_type="user", scope_id=str(u.pk)).select_related("flag"))
    grants = list(Grant.objects.filter(target_type="user", target_id=str(u.pk)).select_related(
        "feature", "plan", "granted_by").order_by("-created_at")[:30])
    now = timezone.now()
    return {
        "subs": subs, "snapshot": snapshot, "overrides": overrides,
        "grants": [{"g": g, "live": g.revoked_at is None and not (g.expires_at and g.expires_at <= now)} for g in grants],
        "plans": list(SubscriptionPlan.objects.order_by("name")),
        "flag_keys": list(FeatureFlag.objects.order_by("key").values_list("key", flat=True)),
        "features": list(Feature.objects.filter(is_active=True).order_by("key").values_list("key", flat=True)),
        "pricing_plans": list(Plan.objects.filter(is_active=True).order_by("slug").values_list("slug", flat=True)),
    }


def user_360_view(request, user_id: int):
    u = User.objects.filter(pk=user_id).first()
    if u is None:
        raise Http404
    can_manage = _role_ok(request, "users.manage")
    if request.method == "POST":
        if not can_manage:
            raise PermissionDenied
        post = request.POST
        action = post.get("action", "")
        error = None
        if action in NEEDS_REASON and not (post.get("reason") or "").strip():
            error = _("A reason is required.")
        elif action in SENSITIVE_ACTIONS:
            error = _step_up_error(request)
        if error:
            ok, message = False, error
        else:
            ok, message = _user_action(request, u, action, post)
        (messages.success if ok else messages.error)(request, message)
        return HttpResponseRedirect(reverse("admin:user_360", args=[u.pk]))
    from apps.accounts import mfa
    from apps.core.admin_exports import needs_code

    sections = _user_sections(request, u)
    context = {
        **admin.site.each_context(request),
        "title": _("User 360: %(email)s") % {"email": u.email}, "target": u, "sections": sections,
        "can_manage": can_manage, "needs_code": needs_code(request),
        "can_pricing": _role_ok(request, "pricing.manage") or _role_ok(request, "finance.manage"),
        "plan": _safe("plan", lambda: _user_plan_data(u), {}),
        "change_url": _safe("change_url", lambda: reverse("admin:accounts_user_change", args=[u.pk]), ""),
    }
    return TemplateResponse(request, "admin/core/u360_user.html", context)


# ── Company 360 ──────────────────────────────────────────────────────────────
def company_360_view(request, company_id: int):
    from apps.core.admin_api_companies import _domain_match, _median, _state, listing_quality
    from apps.core.models import CompanySubscription
    from apps.employers.models import (
        EmployerProfile, EmployerTeamMember, JobApplication, JobPosting, TalentPool,
    )
    from apps.jobs.models import Company

    c = Company.objects.filter(pk=company_id).first()
    if c is None:
        raise Http404
    now = timezone.now()
    sections: list[dict] = []

    owners = list(EmployerProfile.objects.filter(company=c).select_related("user", "verified_by"))
    sections.append(_sec("profile", _("Company profile"), facts=[
        (_("Name"), c.name), (_("Domain"), c.domain), (_("Website"), getattr(c, "website", "")),
        (_("Status"), _("Active") if c.is_active else _("Suspended")),
        (_("Type"), getattr(c, "org_type", "")), (_("Industry"), getattr(c, "industry", "")),
    ]))
    sections.append(_sec("verification", _("Verification"),
                         headers=[_("Employer"), _("Job title"), _("State"), _("Domain e-mail match"), _("Requested"),
                                  _("Decided by"), _("Decision note")],
                         rows=[[p.user.email, p.job_title, _state(p),
                                {None: "-", True: _("Yes"), False: _("No")}[_domain_match(p)],
                                _dt(p.verification_requested_at), p.verified_by.email if p.verified_by_id else "-",
                                p.verification_decision_note or "-"] for p in owners],
                         empty=_("No employer has asked for verification.")))

    members = list(EmployerTeamMember.objects.filter(company=c).select_related("user"))
    team_rows = [[p.user.email, _("Employer"), p.job_title, _("Active")] for p in owners]
    team_rows += [[m.user.email if m.user_id else m.invite_email, m.get_role_display(), "-",
                   _("Pending invite") if m.accepted_at is None else (_("Active") if m.is_active else _("Disabled"))]
                  for m in members]
    sections.append(_sec("team", _("Team and roles"), headers=[_("Person"), _("Role"), _("Job title"), _("State")],
                         rows=team_rows, empty=_("No team members.")))

    posts = JobPosting.objects.filter(company=c)
    by_status = list(posts.values("status").annotate(n=Count("pk")).order_by("status"))
    expired = posts.filter(status="published", expires_at__lt=now).count()
    sections.append(_sec("jobs", _("Jobs by state"), headers=[_("State"), _("Count")],
                         rows=[[r["status"], r["n"]] for r in by_status] + ([[_("published but past expiry"), expired]]
                                                                             if expired else []),
                         empty=_("No jobs yet.")))
    live = posts.filter(status__in=("published", "pending_review")).order_by("-created_at")[:200]
    scored = [(p, *listing_quality(p)) for p in live]
    avg = round(sum(s for _p, s, _m in scored) / len(scored)) if scored else None
    sections.append(_sec("quality", _("Listing quality score"), headers=[_("Job"), _("State"), _("Score"),
                                                                        _("Missing")],
                         rows=[[p.title, p.status, s, ", ".join(m) or "-"] for p, s, m in scored[:25]],
                         empty=_("No live listings to score."),
                         note=(_("Average score: %(n)s of 100") % {"n": avg}) if avg is not None else None))

    apps_qs = JobApplication.objects.filter(job__employer_posting__company=c)
    stages = {r["status"]: r["n"] for r in apps_qs.values("status").annotate(n=Count("pk"))}
    total = sum(stages.values())
    sections.append(_sec("applicants", _("Applicants and stages"), headers=[_("Stage"), _("Applicants")],
                         rows=[[k, v] for k, v in sorted(stages.items())], empty=_("No applicants yet."),
                         note=_("Counts only. No candidate identity is shown here.")))
    responded = apps_qs.filter(first_response_at__isnull=False)
    hours = [(a - b).total_seconds() / 3600 for a, b in responded.values_list("first_response_at", "applied_at")[:5000]]
    med = _median(hours)
    sections.append(_sec("response", _("Response time"), facts=[
        (_("Median hours to first response"), round(med, 1) if med is not None else _("not enough data")),
        (_("Applications answered"), f"{responded.count()} / {total}")]))
    sections.append(_sec("funnel", _("Hiring funnel"), headers=[_("Step"), _("Applicants")], rows=[
        [_("Applied"), total], [_("Viewed or further"), total - stages.get("applied", 0)],
        [_("Shortlisted"), stages.get("shortlisted", 0)], [_("Rejected"), stages.get("rejected", 0)]]))

    pools = TalentPool.objects.filter(employer__company=c).annotate(n=Count("candidates")).order_by("name")
    sections.append(_sec("pools", _("Talent pools"), headers=[_("Pool"), _("Candidates"), _("Active")],
                         rows=[[p.name, p.n, _("Yes") if p.is_active else _("No")] for p in pools[:50]],
                         empty=_("No talent pools.")))

    sub = CompanySubscription.objects.filter(company=c).select_related("plan").first()
    totals = posts.aggregate(views=Sum("views_count"), clicks=Sum("clicks_count"))
    active_seats = EmployerTeamMember.objects.filter(company=c, is_active=True, accepted_at__isnull=False).count()
    facts = [
        (_("Plan"), sub.plan.name if sub else _("No plan")), (_("Plan status"), sub.status if sub else "-"),
        (_("Job posting limit"), sub.plan.job_posting_limit if sub else "-"),
        (_("Active postings"), posts.filter(status="published").count()),
        (_("Seat limit"), sub.plan.seat_limit if sub else "-"), (_("Active seats"), active_seats),
        (_("Views"), totals["views"] or 0), (_("Clicks"), totals["clicks"] or 0),
        (_("Applications, last 30 days"), apps_qs.filter(applied_at__gte=now - timedelta(days=30)).count()),
    ]
    sections.append(_sec("plan", _("Plan and usage"), facts=facts))
    if _role_ok(request, "finance.view"):
        def _orders():
            from apps.payments.models import Order

            return [[_dt(o.created_at), o.reference, f"{o.total} {o.currency}", o.status]
                    for o in Order.objects.filter(company=c).order_by("-created_at")[:20]]

        sections.append(_sec("billing", _("Billing"), headers=[_("Date"), _("Reference"), _("Total"), _("Status")],
                             rows=_safe("billing", _orders, []), empty=_("No orders.")))
    else:
        sections.append(_locked("billing", _("Billing"), "finance.view"))

    context = {
        **admin.site.each_context(request), "title": _("Company 360: %(name)s") % {"name": c.name},
        "company": c, "sections": sections,
        "queue_url": _safe("queue", lambda: reverse("admin:employers_employerprofile_changelist"), ""),
    }
    return TemplateResponse(request, "admin/core/u360_company.html", context)


# ── Saved views (steering 12) ────────────────────────────────────────────────
SKIP_PARAMS = {"p", "e", "_changelist_filters", "_popup", "_to_field"}


def _module_for(model) -> str:
    return f"{model._meta.app_label}-{model._meta.model_name}"[:40]


def _model_for(module: str):
    for model in admin.site._registry:
        if _module_for(model) == module:
            return model
    return None


def saved_views_enabled() -> bool:
    from apps.core import flags
    from apps.core.saved_views import FLAG

    return flags.is_enabled(FLAG, default=False)


def saved_views_context(request, model) -> dict:
    """Extra context for the changelist: the Saved views dropdown (Lead: add to changelist_view)."""
    from apps.core.models import SavedView

    if not saved_views_enabled() or not getattr(request.user, "is_authenticated", False):
        return {"u360_saved_views": None}
    module = _module_for(model)
    base = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
    views = [{"uuid": str(v.uuid), "name": v.name,
              "url": base + ("?" + urlencode({k: x for k, x in v.params.items() if x not in (None, "")})
                             if v.params else ""),
              "delete_url": reverse("admin:saved_view_delete", args=[v.uuid])}
             for v in SavedView.objects.filter(owner=request.user, module=module)[:60]]
    return {"u360_saved_views": {
        "module": module, "views": views, "save_url": reverse("admin:saved_view_save"),
        "next": request.get_full_path(), "query": request.META.get("QUERY_STRING", ""),
        "has_filters": any(k not in SKIP_PARAMS for k in request.GET)}}


def _back(request):
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return HttpResponseRedirect(nxt)
    return HttpResponseRedirect(reverse("admin:index"))


def saved_view_save(request):
    from django.db import IntegrityError, transaction

    from apps.core import saved_views as sv
    from apps.core.audit import AuditWriteFailed, record_strict
    from apps.core.models import SavedView

    if request.method != "POST":
        return HttpResponseRedirect(reverse("admin:index"))
    if not saved_views_enabled():
        messages.error(request, _("Saved views are switched off."))
        return _back(request)
    model = _model_for(request.POST.get("module", ""))
    ma = admin.site._registry.get(model) if model else None
    if ma is None or not ma.has_view_permission(request):
        raise PermissionDenied
    try:
        module = sv.clean_module(request.POST.get("module"))
        name = sv.clean_name(request.POST.get("name"))
        query = QueryDict(request.POST.get("query", ""), mutable=False)
        params = sv.clean_params({k: query.get(k) for k in query if k not in SKIP_PARAMS})
        with transaction.atomic():
            if SavedView.objects.filter(owner=request.user, module=module).count() >= sv.MAX_PER_MODULE:
                raise sv.ViewError(_("You can keep up to 30 saved views per module."), "limit_reached")
            v = SavedView.objects.create(owner=request.user, module=module, name=name, params=params)
            record_strict(request=request, action="admin.saved_view.save", target=f"saved_view:{v.uuid} {module}",
                          result="allowed", reason=name[:200], after={"params": sorted(params)})
    except sv.ViewError as exc:
        messages.error(request, exc.message)
    except IntegrityError:
        messages.error(request, _("You already have a view with this name."))
    except AuditWriteFailed:
        messages.error(request, _("The view was not saved because the audit log could not be written."))
    else:
        messages.success(request, _("View saved."))
    return _back(request)


def saved_view_delete(request, view_uuid):
    from django.db import transaction

    from apps.core.audit import AuditWriteFailed, record_strict
    from apps.core.models import SavedView

    if request.method != "POST":
        return HttpResponseRedirect(reverse("admin:index"))
    v = SavedView.objects.filter(owner=request.user, uuid=view_uuid).first()  # only your own views
    if v is None:
        raise Http404
    try:
        with transaction.atomic():
            record_strict(request=request, action="admin.saved_view.delete", target=f"saved_view:{v.uuid} {v.module}",
                          result="allowed", reason=v.name[:200])
            v.delete()
    except AuditWriteFailed:
        messages.error(request, _("The change was not saved because the audit log could not be written."))
    else:
        messages.success(request, _("View deleted."))
    return _back(request)


register_admin_view("user-360/<int:user_id>/", user_360_view, name="user_360", permission="users.view")
register_admin_view("company-360/<int:company_id>/", company_360_view, name="company_360", permission="employers.view")
register_admin_view("saved-views/save/", saved_view_save, name="saved_view_save", permission="django_admin.access")
register_admin_view("saved-views/<uuid:view_uuid>/delete/", saved_view_delete, name="saved_view_delete",
                    permission="django_admin.access")
