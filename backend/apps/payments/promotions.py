"""
Spec 07 task 7: coupon and promotion rules, price preview, race-safe redemption, trials,
student verification and referral rewards.

Everything here is off until the `promotions` switch (default OFF) is turned on: the user-facing
routes and the checkout coupon field check it, and every Promotion and every new coupon is created
INACTIVE. Nothing here changes a list price, VAT or what a plan shows. A discount is only ever
subtracted from the order subtotal.

Counting rules (so a customer who abandons a checkout does not use up a code forever):
a redemption counts when its order is paid, or is still created/pending and younger than
RESERVE_HOURS, or when it has no order (a trial). Rows are created while the coupon or promotion
row is locked (select_for_update), so two requests at the limit cannot both pass.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core import flags

from .models import (Coupon, CouponRedemption, Grant, Order, Package, Plan, PlanPrice, PricingSetting, Promotion,
                     PromotionRedemption, Referral, ReferralCode, StudentVerification, Subscription)

FLAG = "promotions"
RESERVE_HOURS = 24
STUDENT_VALID_DAYS = 365
REFERRAL_CLAIM_WINDOW_DAYS = 14
REFERRAL_DEFAULTS = {"enabled": False, "reward_plan": "individual-pro", "reward_months": 1,
                     "both_sides": True, "yearly_cap_months": 12}
PRICED_KINDS = (Promotion.Kind.PERCENT, Promotion.Kind.FIXED)


class PromotionError(Exception):
    def __init__(self, reason: str, message: str = ""):
        super().__init__(message or reason)
        self.reason = reason


def enabled(user=None) -> bool:
    return flags.is_enabled(FLAG, user=user, default=False)


def _now():
    return timezone.now()


# ── counting ────────────────────────────────────────────────────────────────

def _live(prefix: str = "") -> Q:
    """Redemption rows that still count: paid, trial (no order), or a fresh unpaid order."""
    p = f"{prefix}order__"
    fresh = _now() - timedelta(hours=RESERVE_HOURS)
    return (Q(**{f"{prefix}order__isnull": True}) | Q(**{f"{p}status": Order.Status.PAID})
            | (Q(**{f"{p}status__in": (Order.Status.CREATED, Order.Status.PENDING)}) & Q(**{f"{p}created_at__gt": fresh})))


def coupon_uses(coupon: Coupon, user=None) -> int:
    qs = CouponRedemption.objects.filter(_live(), coupon=coupon)
    return (qs.filter(user=user) if user is not None else qs).count()


def promotion_uses(promo: Promotion, user=None) -> int:
    qs = PromotionRedemption.objects.filter(_live(), promotion=promo)
    return (qs.filter(user=user) if user is not None else qs).count()


def promotion_spend(promo: Promotion) -> int:
    return PromotionRedemption.objects.filter(_live(), promotion=promo).aggregate(s=Sum("discount_amount"))["s"] or 0


# ── eligibility ─────────────────────────────────────────────────────────────

def has_paid_order(user) -> bool:
    return Order.objects.filter(user=user, status=Order.Status.PAID).exists()


def student_ok(user) -> bool:
    now = _now()
    return StudentVerification.objects.filter(user=user, status="approved").filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)).exists()


def _lapsed_30_days(user) -> bool:
    now = _now()
    subs = Subscription.objects.filter(subject_type="user", subject_id=str(user.pk))
    if subs.filter(status__in=("active", "trial", "past_due")).filter(
            Q(current_period_end__isnull=True) | Q(current_period_end__gt=now)).exists():
        return False
    return subs.filter(current_period_end__lt=now - timedelta(days=30)).exists()


def _company_verified(user) -> bool:
    from apps.jobs.models import Company

    cid = flags.company_of(user)
    return bool(cid and Company.objects.filter(pk=cid, is_verified=True).exists())


REQUIREMENTS = {"student_verification": student_ok, "lapsed_30_days": _lapsed_30_days,
                "company_verified": _company_verified}


def _window_problem(obj_start, obj_end, now) -> str | None:
    if obj_start and obj_start > now:
        return "not_started"
    if obj_end and obj_end < now:
        return "expired"
    return None


def assignment_ok(coupon: Coupon, user) -> bool:
    """A code with a live assignment (admin voucher) can only be used by the user, or a member of the company,
    it was assigned to. A code with no live assignment is open to everyone, as before."""
    live = coupon.assignments.filter(revoked_at__isnull=True)
    if not live.exists():
        return True
    cid = flags.company_of(user)
    return live.filter(Q(user=user) | Q(company_id=cid) if cid else Q(user=user)).exists()


def coupon_problem(coupon: Coupon, user, package: Package, subtotal: int) -> str | None:
    now = _now()
    if not coupon.active:
        return "inactive"
    w = _window_problem(coupon.start_at, coupon.expires_at, now)
    if w:
        return w
    if not assignment_ok(coupon, user):
        return "not_assigned"
    if coupon.max_redemptions and coupon_uses(coupon) >= coupon.max_redemptions:
        return "exhausted"
    if coupon.per_user_limit and coupon_uses(coupon, user) >= coupon.per_user_limit:
        return "per_user_limit"
    if coupon.audience and coupon.audience != package.audience:
        return "audience"
    if coupon.packages.exists() and not coupon.packages.filter(pk=package.pk).exists():
        return "package"
    if coupon.first_purchase_only and has_paid_order(user):
        return "first_purchase_only"
    if coupon.min_amount and subtotal < coupon.min_amount:
        return "min_amount"
    return None


def promotion_problem(promo: Promotion, user, package: Package, subtotal: int) -> str | None:
    now = _now()
    if not promo.is_active:
        return "inactive"
    if promo.kind not in PRICED_KINDS:
        return "not_a_discount"
    w = _window_problem(promo.start_at, promo.end_at, now)
    if w:
        return w
    if promo.audience and promo.audience != package.audience:
        return "audience"
    if promo.plan_id and not PlanPrice.objects.filter(plan_id=promo.plan_id, package=package).exists():
        return "package"
    if promo.requires:
        check = REQUIREMENTS.get(promo.requires)
        if check is None or not check(user):  # an unknown requirement never passes
            return "requirement_not_met"
    if promo.max_redemptions and promotion_uses(promo) >= promo.max_redemptions:
        return "exhausted"
    if promo.per_user_limit and promotion_uses(promo, user) >= promo.per_user_limit:
        return "per_user_limit"
    if promo.budget_cap and promotion_spend(promo) >= promo.budget_cap:
        return "budget_exhausted"
    return None


def promotion_discount(promo: Promotion, subtotal: int) -> int:
    if promo.kind == Promotion.Kind.PERCENT:
        return max(0, min(subtotal, subtotal * int(promo.value) // 100))
    return max(0, min(subtotal, int(promo.value)))


# ── quote ───────────────────────────────────────────────────────────────────

@dataclass
class Quote:
    ok: bool
    reason: str = ""
    subtotal: int = 0
    coupon: Coupon | None = None
    coupon_discount: int = 0
    promotion: Promotion | None = None
    promotion_discount: int = 0
    notes: list = field(default_factory=list)

    @property
    def discount(self) -> int:
        return self.coupon_discount + self.promotion_discount

    @property
    def total(self) -> int:
        return max(0, self.subtotal - self.discount)

    def as_dict(self, currency: str = "EGP") -> dict:
        return {"ok": self.ok, "reason": self.reason, "subtotal": self.subtotal, "discount": self.discount,
                "total": self.total, "currency": currency,
                "coupon": self.coupon.code if self.coupon else None, "coupon_discount": self.coupon_discount,
                "promotion": self.promotion.code if self.promotion else None,
                "promotion_discount": self.promotion_discount, "notes": self.notes}


def quote(user, package: Package, coupon_code: str = "", *, auto_promotions: bool = True) -> Quote:
    """Final-price preview. Writes nothing. Stacking rule: the single best discount applies,
    unless the coupon is marked stackable, in which case it applies on top of the promotion."""
    from .price_schedule import checkout_price

    subtotal = checkout_price(user, package)  # a renewing subscriber keeps a grandfathered price
    q = Quote(ok=True, subtotal=subtotal)

    best_promo, best_amount = None, 0
    if auto_promotions:
        for promo in Promotion.objects.filter(is_active=True):
            if promotion_problem(promo, user, package, subtotal):
                continue
            amount = promotion_discount(promo, subtotal)
            if amount > best_amount:
                best_promo, best_amount = promo, amount
        if best_promo and best_promo.budget_cap:
            best_amount = min(best_amount, best_promo.budget_cap - promotion_spend(best_promo))

    coupon, coupon_amount = None, 0
    code = (coupon_code or "").strip()
    if code:
        coupon = Coupon.objects.filter(code__iexact=code).first()
        if coupon is None:
            return Quote(ok=False, reason="unknown", subtotal=subtotal)
        problem = coupon_problem(coupon, user, package, subtotal)
        if problem:
            return Quote(ok=False, reason=problem, subtotal=subtotal)
        base = subtotal - best_amount if coupon.stackable else subtotal
        coupon_amount = coupon.discount_for(base)

    if coupon and best_promo and not coupon.stackable:
        if coupon_amount >= best_amount:
            best_promo, best_amount = None, 0
            q.notes.append("promotion_replaced_by_coupon")
        else:
            coupon, coupon_amount = None, 0
            q.notes.append("coupon_not_applied_better_promotion")
    q.coupon, q.coupon_discount = coupon, coupon_amount
    q.promotion, q.promotion_discount = best_promo, best_amount
    return q


# ── order with redemption ───────────────────────────────────────────────────

def create_order(*, user, package: Package, company=None, coupon_code: str = "", product_code: str = "") -> Order:
    """Price a package with the rules above and reserve the redemptions, in one transaction.

    Raises PromotionError(reason) when a typed coupon is refused. Re-checks under row locks.
    """
    from .services import clean_source_code

    with transaction.atomic():
        pre = quote(user, package, coupon_code)
        if not pre.ok:
            raise PromotionError(pre.reason)
        if pre.coupon:
            Coupon.objects.select_for_update().get(pk=pre.coupon.pk)
        if pre.promotion:
            Promotion.objects.select_for_update().get(pk=pre.promotion.pk)
        q = quote(user, package, coupon_code)  # again, now that the rows are locked
        if not q.ok:
            raise PromotionError(q.reason)
        order = Order.objects.create(
            platform_code=package.platform_code, user=user, company=company, package=package, coupon=q.coupon,
            subtotal=q.subtotal, discount=q.discount, total=q.total, currency=package.currency,
            status=Order.Status.CREATED, product_code=clean_source_code(product_code))
        if q.coupon:
            CouponRedemption.objects.create(coupon=q.coupon, user=user, order=order,
                                            discount_amount=q.coupon_discount)
        if q.promotion:
            PromotionRedemption.objects.create(promotion=q.promotion, user=user, order=order,
                                               discount_amount=q.promotion_discount)
        return order


def on_order_paid(order: Order) -> None:
    """Report counters (paid uses only), then the referral reward. Idempotent: recomputed from the rows.

    Called from services.mark_order_paid after the order is marked paid.
    """
    paid = Q(order__status=Order.Status.PAID)
    for coupon_id in CouponRedemption.objects.filter(order=order).values_list("coupon_id", flat=True):
        Coupon.objects.filter(pk=coupon_id).update(
            times_redeemed=CouponRedemption.objects.filter(paid, coupon_id=coupon_id).count())
    for promo_id in PromotionRedemption.objects.filter(order=order).values_list("promotion_id", flat=True):
        spent = PromotionRedemption.objects.filter(paid, promotion_id=promo_id).aggregate(
            s=Sum("discount_amount"))["s"] or 0
        Promotion.objects.filter(pk=promo_id).update(budget_used=spent)
    qualify_referral(order)


# ── trials ──────────────────────────────────────────────────────────────────

def _trial_subject(user, promo: Promotion):
    cid = flags.company_of(user)
    if promo.audience == "employer" and cid:
        return "company", str(cid)
    return "user", str(user.pk)


def trial_problem(user, promo: Promotion, now=None) -> str | None:
    """Why this user cannot start this trial right now, or None. Reads only."""
    now = now or _now()
    if not promo.is_active:
        return "inactive"
    if promo.needs_payment_method:
        return "needs_payment_method"
    if promo.plan_id is None or promo.value <= 0:
        return "misconfigured"
    w = _window_problem(promo.start_at, promo.end_at, now)
    if w:
        return w
    if promo.requires and not (REQUIREMENTS.get(promo.requires) or (lambda u: False))(user):
        return "requirement_not_met"
    if promo.max_redemptions and promotion_uses(promo) >= promo.max_redemptions:
        return "exhausted"
    if promo.per_user_limit and promotion_uses(promo, user) >= promo.per_user_limit:
        return "per_user_limit"
    stype, sid = _trial_subject(user, promo)
    if Subscription.objects.filter(subject_type=stype, subject_id=sid, status__in=("active", "trial", "past_due")
                                   ).filter(Q(current_period_end__isnull=True) | Q(current_period_end__gt=now)
                                            ).exists():
        return "already_subscribed"
    return None


def trial_offers(user) -> list[Promotion]:
    """Trials this user could start now with no card. Used to show the start button only when it will work."""
    now = _now()
    promos = Promotion.objects.filter(kind=Promotion.Kind.TRIAL, is_active=True).select_related("plan")
    return [p for p in promos if trial_problem(user, p, now) is None]


def start_trial(user, code: str) -> Subscription:
    """Start a no-card trial of the promotion's plan. Downgrade is automatic: when the period ends the
    subscription no longer counts (entitlements.plan_for) and `expire_trials` marks it expired."""
    now = _now()
    with transaction.atomic():
        promo = Promotion.objects.select_for_update().filter(code__iexact=(code or "").strip(),
                                                              kind=Promotion.Kind.TRIAL).first()
        if promo is None:
            raise PromotionError("unknown")
        problem = trial_problem(user, promo, now)
        if problem == "needs_payment_method":
            raise PromotionError("needs_payment_method", "Trials that ask for a payment method start at checkout.")
        if problem:
            raise PromotionError(problem)
        stype, sid = _trial_subject(user, promo)
        sub = Subscription.objects.create(
            subject_type=stype, subject_id=sid, plan=promo.plan, status=Subscription.Status.TRIAL,
            current_period_start=now, current_period_end=now + timedelta(days=int(promo.value)))
        PromotionRedemption.objects.create(promotion=promo, user=user, discount_amount=0)
        return sub


def expire_trials() -> int:
    """Mark trials past their end as expired. Safe to run any number of times."""
    return Subscription.objects.filter(status=Subscription.Status.TRIAL, current_period_end__lte=_now()
                                       ).update(status=Subscription.Status.EXPIRED)


# ── student verification ────────────────────────────────────────────────────

def submit_student_verification(user, institution: str, evidence_ref: str = "") -> StudentVerification:
    institution = (institution or "").strip()
    if not institution:
        raise PromotionError("institution_required")
    with transaction.atomic():
        if StudentVerification.objects.select_for_update().filter(user=user, status="pending").exists():
            raise PromotionError("already_pending")
        if student_ok(user):
            raise PromotionError("already_verified")
        return StudentVerification.objects.create(user=user, institution=institution[:200],
                                                  evidence_ref=(evidence_ref or "")[:300])


def decide_student_verification(verification: StudentVerification, approve: bool, decided_by, note: str = ""):
    """Approve or reject a pending request. The evidence itself is read by the human, never by code."""
    with transaction.atomic():
        row = StudentVerification.objects.select_for_update().get(pk=verification.pk)
        if row.status != "pending":
            raise PromotionError("already_decided")
        now = _now()
        row.status = "approved" if approve else "rejected"
        row.decided_by, row.decided_at, row.decision_note = decided_by, now, (note or "")[:300]
        row.expires_at = now + timedelta(days=STUDENT_VALID_DAYS) if approve else None
        row.save()
        return row


# ── referrals ───────────────────────────────────────────────────────────────

def referral_settings() -> dict:
    row = PricingSetting.objects.filter(key="referral_program").first()
    return {**REFERRAL_DEFAULTS, **((row.value_json if row else None) or {})}


def code_for(user) -> ReferralCode:
    existing = ReferralCode.objects.filter(user=user).first()
    if existing:
        return existing
    for _ in range(10):
        try:
            with transaction.atomic():
                return ReferralCode.objects.create(user=user, code=secrets.token_hex(4).upper())
        except Exception:  # a clash on the unique code or a race on the user: look again
            again = ReferralCode.objects.filter(user=user).first()
            if again:
                return again
    raise PromotionError("code_unavailable")


def _months_rewarded_to(referrer, cfg) -> int:
    since = _now() - timedelta(days=365)
    return Referral.objects.filter(referrer=referrer, status=Referral.Status.REWARDED,
                                   rewarded_at__gte=since).count() * int(cfg["reward_months"])


def claim_referral(referee, code: str) -> Referral:
    cfg = referral_settings()
    if not cfg["enabled"]:
        raise PromotionError("program_off")
    ref_code = ReferralCode.objects.select_related("user").filter(code__iexact=(code or "").strip()).first()
    if ref_code is None:
        raise PromotionError("unknown")
    if ref_code.user_id == referee.pk:
        raise PromotionError("self_referral")
    if Referral.objects.filter(referee=referee).exists():
        raise PromotionError("already_referred")
    if has_paid_order(referee) or (_now() - referee.date_joined) > timedelta(days=REFERRAL_CLAIM_WINDOW_DAYS):
        raise PromotionError("not_a_new_account")
    if _months_rewarded_to(ref_code.user, cfg) >= int(cfg["yearly_cap_months"]):
        raise PromotionError("referrer_cap_reached")
    return Referral.objects.create(referrer=ref_code.user, referee=referee)


def _reward(user, plan: Plan, months: int, reason: str):
    Grant.objects.create(target_type="user", target_id=str(user.pk), kind=Grant.Kind.PLAN, plan=plan,
                         reason=reason[:300], expires_at=_now() + timedelta(days=30 * months))


def qualify_referral(order: Order) -> Referral | None:
    """The referee's first paid order rewards both sides, once, within the referrer's yearly cap."""
    cfg = referral_settings()
    if not cfg["enabled"] or order.total <= 0:
        return None
    with transaction.atomic():
        ref = Referral.objects.select_for_update().filter(referee=order.user, status=Referral.Status.PENDING).first()
        if ref is None:
            return None
        plan = Plan.objects.filter(slug=cfg["reward_plan"], is_active=True).first()
        if plan is None:
            return None
        months = int(cfg["reward_months"])
        if _months_rewarded_to(ref.referrer, cfg) + months > int(cfg["yearly_cap_months"]):
            ref.status, ref.note = Referral.Status.REJECTED, "referrer yearly cap reached"
            ref.save(update_fields=["status", "note", "updated_at"])
            return ref
        _grant_referral_reward(ref, cfg, plan, order)
        return ref


def _grant_referral_reward(ref: Referral, cfg: dict, plan: Plan, order: Order | None) -> None:
    """The one place a referral reward is given: grants for both sides, then the referral is marked rewarded.

    Callers hold the row lock on `ref` and have checked it is not yet rewarded."""
    months = int(cfg["reward_months"])
    _reward(ref.referrer, plan, months, f"Referral reward for {ref.referee_id}")
    if cfg["both_sides"]:
        _reward(ref.referee, plan, months, "Referral welcome reward")
    ref.status, ref.rewarded_at, ref.qualifying_order = Referral.Status.REWARDED, _now(), order
    ref.save(update_fields=["status", "rewarded_at", "qualifying_order", "updated_at"])


def manual_reward_referral(referral_id, *, approved: bool = False) -> tuple[str, Referral]:
    """Give a reward the automatic first-paid-order path missed. Never twice: a rewarded referral is refused.

    Returns ("rewarded", ref), or ("needs_approval", ref) when the reward would pass the referrer's yearly cap and
    `approved` is False (the caller then opens a two-person approval)."""
    cfg = referral_settings()
    with transaction.atomic():
        ref = Referral.objects.select_for_update().get(pk=referral_id)
        if ref.status == Referral.Status.REWARDED:
            raise PromotionError("already_rewarded")
        if ref.status == Referral.Status.REJECTED and not ref.note.startswith("referrer yearly cap"):
            raise PromotionError("not_eligible")
        plan = Plan.objects.filter(slug=cfg["reward_plan"], is_active=True).first()
        if plan is None:
            raise PromotionError("reward_plan_missing")
        over_cap = _months_rewarded_to(ref.referrer, cfg) + int(cfg["reward_months"]) > int(cfg["yearly_cap_months"])
        if over_cap and not approved:
            return "needs_approval", ref
        order = Order.objects.filter(user=ref.referee, status=Order.Status.PAID).order_by("created_at").first()
        _grant_referral_reward(ref, cfg, plan, order)
        return "rewarded", ref
