"""Spec 07 / master spec 8.3: batch-generated coupon codes and the manual referral reward, in the Django admin.

* /admin/payments/coupon-generate/        form: make N unique codes that copy a template coupon's rules (INACTIVE).
* /admin/payments/coupon-batch/<batch>/   one batch: counts, "ask to switch on" (the existing two-person
                                          pricing.promotion_activate approval) and the CSV download.
* /admin/payments/coupon-batch/<batch>/csv/   CSV of the codes: exports.run + step-up (bulk_export), audited.
* /admin/payments/referral-reward/<pk>/   reason form for the manual referral reward.

Redemption is not touched: it stays in promotions.create_order / the coupon service, which already locks and counts.
"""
from __future__ import annotations

import csv
import secrets
from datetime import datetime

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext as _

from apps.core import admin_stepup, approvals
from apps.core.admin_upgrade import _role_ok, register_admin_view, register_page
from apps.core.audit import AuditWriteFailed, record_strict

from . import promotion_margin, promotions
from .models import Coupon, Referral

PERM = "pricing.manage"
MAX_COUNT = 5000
MAX_PREFIX = 12
MIN_LEN, MAX_LEN = 6, 24
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I
CHUNK = 500
RETRIES = 5


def _ctx(request, title, **extra) -> dict:
    return {**admin.site.each_context(request), "title": title, **extra}


def _audit(request, action, target, reason="", before=None, after=None):
    record_strict(request=request, action=action, target=target, result="allowed",
                  reason=(reason or "Django admin")[:500], before=before, after=after)


def new_batch_id() -> str:
    return f"B{datetime.now().strftime('%y%m%d%H%M%S')}-{secrets.token_hex(3).upper()}"


def _candidates(n, prefix, length) -> set[str]:
    head = f"{prefix}-" if prefix else ""
    out: set[str] = set()
    while len(out) < n:
        out.add(head + "".join(secrets.choice(ALPHABET) for _ in range(length)))
    return out


def generate_batch(request, template: Coupon, count: int, prefix: str, length: int, reason: str) -> str:
    """Create `count` unique INACTIVE coupons copying the template's rules. Returns the batch id.

    Uniqueness comes from the DB unique index on code. A clash (with an old code, or a concurrent batch) rolls the
    whole batch back and is retried with new random codes, so a batch is all or nothing."""
    packages = list(template.packages.values_list("pk", flat=True))
    through = Coupon.packages.through
    batch = new_batch_id()
    for attempt in range(RETRIES):
        try:
            with transaction.atomic():
                codes = _candidates(count, prefix, length)
                taken: set[str] = set()
                code_list = list(codes)
                for i in range(0, len(code_list), CHUNK):
                    taken.update(Coupon.objects.filter(code__in=code_list[i:i + CHUNK]).values_list("code", flat=True))
                codes -= taken
                if len(codes) < count:
                    raise IntegrityError("not enough free codes")
                rows = [Coupon(code=c, discount_type=template.discount_type, value=template.value, active=False,
                               max_redemptions=template.max_redemptions, expires_at=template.expires_at,
                               start_at=template.start_at, per_user_limit=template.per_user_limit,
                               audience=template.audience, first_purchase_only=template.first_purchase_only,
                               min_amount=template.min_amount, stackable=template.stackable, batch=batch)
                        for c in sorted(codes)]
                Coupon.objects.bulk_create(rows, batch_size=CHUNK)
                if packages:
                    ids = dict(Coupon.objects.filter(batch=batch).values_list("code", "pk"))
                    through.objects.bulk_create(
                        [through(coupon_id=cid, package_id=p) for cid in ids.values() for p in packages],
                        batch_size=CHUNK)
                _audit(request, "pricing.coupon.batch_generate", f"coupon_batch:{batch}", reason, None,
                       {"count": count, "prefix": prefix, "length": length, "template": template.code,
                        "active": False})
            return batch
        except IntegrityError:
            if attempt == RETRIES - 1:
                raise
    raise IntegrityError("unreachable")  # pragma: no cover


def _clean(post) -> tuple[dict, dict]:
    errors: dict[str, str] = {}
    template = Coupon.objects.filter(uuid=post.get("template") or None).first() if post.get("template") else None
    if template is None:
        errors["template"] = _("Choose the template coupon.")
    try:
        count = int(post.get("count", ""))
        if not 1 <= count <= MAX_COUNT:
            raise ValueError
    except ValueError:
        count = 0
        errors["count"] = _("A whole number from 1 to %(max)s.") % {"max": MAX_COUNT}
    prefix = (post.get("prefix") or "").strip().upper()
    if len(prefix) > MAX_PREFIX or (prefix and not prefix.isalnum()):
        errors["prefix"] = _("Up to %(n)s letters or digits.") % {"n": MAX_PREFIX}
    try:
        length = int(post.get("length", ""))
        if not MIN_LEN <= length <= MAX_LEN:
            raise ValueError
    except ValueError:
        length = 0
        errors["length"] = _("A whole number from %(a)s to %(b)s.") % {"a": MIN_LEN, "b": MAX_LEN}
    if not errors and len(ALPHABET) ** length < count * 20:
        errors["length"] = _("Too short for this many codes. Use a longer code.")
    reason = (post.get("reason") or "").strip()
    if not reason:
        errors["reason"] = _("A reason is required.")
    if template is not None and template.discount_type == "percent" and template.value:
        problem = promotion_margin.activation_problem("percent", template.value)
        if problem:
            errors["template"] = problem
    return ({"template": template, "count": count, "prefix": prefix, "length": length, "reason": reason[:300]},
            errors)


def coupon_generate(request):
    if not _role_ok(request, PERM):
        raise PermissionDenied
    values = {"count": 100, "prefix": "", "length": 10, "reason": "", "template": request.GET.get("template", "")}
    errors: dict = {}
    if request.method == "POST":
        data, errors = _clean(request.POST)
        values = {**values, **{k: request.POST.get(k, "") for k in ("count", "prefix", "length", "reason", "template")}}
        if not errors:
            try:
                batch = generate_batch(request, data["template"], data["count"], data["prefix"], data["length"],
                                       data["reason"])
            except AuditWriteFailed:
                messages.error(request, _("The audit log is not available, so nothing was changed."))
            except IntegrityError:
                messages.error(request, _("Could not find enough free codes. Try a longer code."))
            else:
                messages.success(request, _("%(n)s codes created, all switched off.") % {"n": data["count"]})
                return redirect(reverse("admin:payments_coupon_batch", args=[batch]))
    templates = Coupon.objects.order_by("-created_at")[:500]
    return TemplateResponse(request, "admin/payments/coupon_generate.html", _ctx(
        request, _("Generate coupon codes"), values=values, errors=errors, templates=templates,
        max_count=MAX_COUNT, min_len=MIN_LEN, max_len=MAX_LEN, max_prefix=MAX_PREFIX))


def coupon_batch(request, batch):
    if not _role_ok(request, PERM):
        raise PermissionDenied
    qs = Coupon.objects.filter(batch=batch)
    total = qs.count()
    if not total:
        raise Http404
    if request.method == "POST" and request.POST.get("action") == "request_activation":
        off = qs.filter(active=False).first()
        if off is None:
            messages.info(request, _("The whole batch is already on."))
        else:
            problem = (promotion_margin.activation_problem("percent", off.value)
                       if off.discount_type == "percent" else None)
            if problem:
                messages.error(request, problem)
            else:
                try:
                    with transaction.atomic():
                        req = approvals.create_request(
                            user=request.user, action="pricing.promotion_activate",
                            payload={"model": "coupon_batch", "batch": batch},
                            summary=f"Switch on coupon batch {batch} ({total} codes). Requested in the admin",
                            request=request)
                except (approvals.ApprovalError, AuditWriteFailed) as e:
                    messages.error(request, str(e) or _("The audit log is not available."))
                else:
                    messages.success(request, _("Approval request #%(id)s created. A second approver switches the "
                                                "batch on.") % {"id": req.pk})
        return redirect(reverse("admin:payments_coupon_batch", args=[batch]))
    sample = qs.order_by("code").first()
    return TemplateResponse(request, "admin/payments/coupon_batch.html", _ctx(
        request, _("Coupon batch %(b)s") % {"b": batch}, batch=batch, total=total,
        active=qs.filter(active=True).count(), sample=sample,
        redeemed=sum(promotions.coupon_uses(c) for c in qs.filter(times_redeemed__gt=0)[:5000]),
        can_export=_role_ok(request, "exports.run"),
        csv_url=reverse("admin:payments_coupon_batch_csv", args=[batch]),
        list_url=reverse("admin:payments_coupon_changelist") + f"?q={batch}"))


def coupon_batch_csv(request, batch):
    if not (_role_ok(request, PERM) and _role_ok(request, "exports.run")):
        raise PermissionDenied
    qs = Coupon.objects.filter(batch=batch).order_by("code")
    if not qs.exists():
        raise Http404
    gate = admin_stepup.require(request, "bulk_export")
    if gate is not None:
        return gate
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="coupon-batch-{batch}.csv"'
    resp["Cache-Control"] = "private, no-store"
    w = csv.writer(resp)
    w.writerow(["code", "state", "discount_type", "value", "max_redemptions", "times_redeemed", "expires_at"])
    n = 0
    for c in qs.iterator():
        w.writerow([c.code, "on" if c.active else "off", c.discount_type, c.value, c.max_redemptions,
                    c.times_redeemed, c.expires_at.isoformat() if c.expires_at else ""])
        n += 1
    try:
        _audit(request, "admin.export", f"coupon_batch:{batch}", "coupon codes CSV", None, {"rows": n})
    except AuditWriteFailed:
        return HttpResponse(_("The audit log is not available, so the export was not given."), status=503)
    return resp


# ── manual referral reward ────────────────────────────────────────────────────

def referral_reward(request, pk):
    if not _role_ok(request, PERM):
        raise PermissionDenied
    ref = Referral.objects.select_related("referrer", "referee").filter(pk=pk).first()
    if ref is None:
        raise Http404
    error = ""
    if request.method == "POST":
        reason = (request.POST.get("reason") or "").strip()[:300]
        if not reason:
            error = _("A reason is required.")
        else:
            error = _give_reward(request, ref, reason)
            if not error:
                return redirect(reverse("admin:payments_referral_changelist"))
    return TemplateResponse(request, "admin/payments/referral_reward.html", _ctx(
        request, _("Reward a referral"), ref=ref, error=error,
        cfg=promotions.referral_settings(), back=reverse("admin:payments_referral_changelist")))


def _give_reward(request, ref, reason) -> str:
    """Returns an error text, or "" when done (reward given, or an approval request opened)."""
    try:
        with transaction.atomic():
            outcome, ref = promotions.manual_reward_referral(ref.pk)
            if outcome == "rewarded":
                _audit(request, "pricing.referral.manual_reward", f"referral:{ref.pk}", reason, None,
                       {"referrer": ref.referrer_id, "referee": ref.referee_id})
                messages.success(request, _("The reward was given."))
            else:
                req = approvals.create_request(
                    user=request.user, action="pricing.referral_reward",
                    payload={"referral": str(ref.pk), "reason": reason},
                    summary=f"Reward referral {ref.pk} above the yearly cap. {reason}", request=request)
                messages.info(request, _("The reward is above the yearly cap, so it needs a second approver "
                                         "(request #%(id)s).") % {"id": req.pk})
    except promotions.PromotionError as e:
        return {"already_rewarded": _("This referral was already rewarded."),
                "not_eligible": _("This referral cannot be rewarded."),
                "reward_plan_missing": _("The reward plan is missing or off.")}.get(e.reason, e.reason)
    except (approvals.ApprovalError, AuditWriteFailed):
        return _("The audit log is not available, so nothing was changed.")
    return ""


register_admin_view("payments/coupon-generate/", coupon_generate, name="payments_coupon_generate", permission=PERM)
register_admin_view("payments/coupon-batch/<str:batch>/", coupon_batch, name="payments_coupon_batch", permission=PERM)
register_admin_view("payments/coupon-batch/<str:batch>/csv/", coupon_batch_csv, name="payments_coupon_batch_csv",
                    permission=PERM)
register_admin_view("payments/referral-reward/<int:pk>/", referral_reward, name="payments_referral_reward",
                    permission=PERM)
register_page("payments", title_en="Generate coupon codes", title_ar="توليد رموز الكوبونات", icon="confirmation_number",
              url_name="admin:payments_coupon_generate", permission=PERM)
