"""
Win-back (spec 08 task 5).

Flow: detect a lapsed group with the Segment rules -> the AI gateway drafts a reminder (draft only) ->
staff submit it to the approvals queue (action `winback.send`) -> a second staff member approves ->
the audience is frozen, a holdout share is set aside, and the send task messages the rest.

Rules that hold everywhere in this module
- Marketing consent: only users `apps.legal.services.can_send_marketing(user, "email")` allows. Every email
  carries an unsubscribe link, and consent is checked again at the moment of sending.
- Send cap: at most WINBACK_MAX_MESSAGES_PER_USER messages per user in WINBACK_CAP_DAYS days, counted over all
  drafts, enforced under a row lock on the user right before sending.
- Holdout: WINBACK_HOLDOUT_SHARE of each audience (chosen by a stable hash of the user id) is never messaged.
  Results compare the return rate of both groups over WINBACK_MEASURE_DAYS days after approval.
- No offers: text that mentions a discount, coupon, price or free offer is refused (pricing is an owner decision).
- Everything is behind the `winback` switch, which is OFF until staff turn it on.
"""
from __future__ import annotations

import html
import json
import logging
import re
import zlib
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.analytics import segments
from apps.analytics.models import WinbackDraft, WinbackTarget

logger = logging.getLogger(__name__)

FLAG = "winback"
ACTION = "winback.send"
MAX_AUDIENCE = 5000  # one draft never reaches more users than this
COUNT_TTL = 300
MIN_GROUP_FOR_READING = 30  # below this, the lift number is shown but labelled as too small to trust

KINDS = ["inactive_candidates", "abandoned_cv", "lapsed_payers", "failed_renewals"]

# Days used by the detection rules. These are the Segment rules of PR 115, so they can be previewed in the
# Segments tab with the same numbers.
INACTIVE_DAYS = 30
ABANDONED_CV_DAYS = 7
FAILED_RENEWAL_DAYS = 14

_AUDIENCE_TEXT = {
    "inactive_candidates": "job seekers who have not signed in for a month",
    "abandoned_cv": "job seekers who started a CV and have not finished or exported it",
    "lapsed_payers": "users whose paid plan ended and who have not come back",
    "failed_renewals": "users whose last plan payment did not go through",
}


class WinbackError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.detail = detail


def _rule(field, op, value):
    return {"field": field, "op": op, "value": value}


def definition(kind: str) -> dict:
    """The Segment definition that finds the group. Staff and employers never receive win-back messages."""
    not_staff = [_rule("role", "is", "employer"), _rule("role", "is", "admin")]
    base = {"match": "all", "exclude": not_staff}
    active = _rule("status", "is", "active")
    if kind == "inactive_candidates":
        return {**base, "rules": [active, _rule("last_login", "older", INACTIVE_DAYS)]}
    if kind == "abandoned_cv":
        return {**base, "rules": [active, _rule("abandoned_cv", "older", ABANDONED_CV_DAYS)]}
    if kind == "lapsed_payers":
        return {**base, "rules": [active, _rule("lapsed_payer", "is", True)]}
    if kind == "failed_renewals":
        return {**base, "rules": [active, _rule("failed_renewal", "within", FAILED_RENEWAL_DAYS)]}
    raise WinbackError("bad_kind")


def cap_settings() -> tuple[int, int]:
    return (max(0, int(settings.WINBACK_MAX_MESSAGES_PER_USER)), max(1, int(settings.WINBACK_CAP_DAYS)))


def holdout_share() -> float:
    return min(0.5, max(0.0, float(settings.WINBACK_HOLDOUT_SHARE)))


def settings_view() -> dict:
    cap, days = cap_settings()
    return {"max_messages_per_user": cap, "cap_days": days, "holdout_share": holdout_share(),
            "measure_days": max(1, int(settings.WINBACK_MEASURE_DAYS)), "max_audience": MAX_AUDIENCE}


# ── detection ─────────────────────────────────────────────────────────────

def _sent_in_window(user_id: int, now) -> int:
    _cap, days = cap_settings()
    return WinbackTarget.objects.filter(user_id=user_id, group="send", status__in=("claimed", "sent"),
                                        sent_at__gte=now - timedelta(days=days)).count()


def audience(kind: str, now=None) -> list[int]:
    """User ids in the lapsed group who may be messaged: consent given, not at the send cap."""
    from apps.legal.services import can_send_marketing

    now = now or timezone.now()
    cap, _days = cap_settings()
    if cap == 0:
        return []
    out: list[int] = []
    qs = segments.queryset(definition(kind), now).exclude(email="").distinct().order_by("pk")
    for user in qs.iterator(chunk_size=500):
        if len(out) >= MAX_AUDIENCE:
            break
        if can_send_marketing(user, "email") and _sent_in_window(user.pk, now) < cap:
            out.append(user.pk)
    return out


def overview_counts() -> dict:
    """Group sizes with a freshness time. Cached for COUNT_TTL seconds."""
    hit = cache.get("analytics:winback:counts:v1")
    if hit:
        return hit
    counts = {k: len(audience(k)) for k in KINDS}
    out = {"counts": counts, "counted_at": timezone.now().isoformat()}
    cache.set("analytics:winback:counts:v1", out, COUNT_TTL)
    return out


# ── AI draft ──────────────────────────────────────────────────────────────

_OFFER = re.compile(
    r"discount|coupon|promo|voucher|%|percent|\bfree\b|\bprice|\bpricing|\bcheap|\bdeal\b|\boffer|\bsale\b|"
    r"\bcost|\bEGP\b|\$|£|€|"
    r"خصم|كوبون|قسيمة|عرض|عروض|مجان|سعر|أسعار|اسعار|تخفيض|توفير|جنيه|ج\.م", re.IGNORECASE)
_LINK = re.compile(r"https?:|www\.|@\w+\.", re.IGNORECASE)
_FIELDS = ("subject_en", "body_en", "subject_ar", "body_ar")
_LIMITS = {"subject_en": 150, "subject_ar": 150, "body_en": 1500, "body_ar": 1500}


def clean_text(fields: dict) -> dict:
    """Validate the four text fields. Refuses offers and links: win-back messages are reminders and help only."""
    out = {}
    for name in _FIELDS:
        value = fields.get(name)
        if not isinstance(value, str) or not value.strip():
            raise WinbackError("missing_text", name)
        value = value.strip()
        if len(value) > _LIMITS[name]:
            raise WinbackError("text_too_long", name)
        if _OFFER.search(value):
            raise WinbackError("offer_not_allowed", name)
        if _LINK.search(value):
            raise WinbackError("link_not_allowed", name)
        out[name] = value
    return out


SYSTEM = (
    "You write short, friendly reminder emails for USAM Career, a job platform in Egypt. "
    "Write for one group of users, not one person: do not use names or personal details. "
    "Remind them what they can do on the platform and how to get help. "
    "NEVER mention discounts, coupons, prices, costs, free offers, deals or any money amount. "
    "No links, no email addresses (the platform adds them). No emojis. Calm, plain words. "
    "Reply with one JSON object with exactly these keys: subject_en, body_en, subject_ar, body_ar. "
    "Subjects are under 80 characters. Bodies are 2 to 4 short sentences. Arabic is natural Arabic, not a translation of word order."
)


def _parse_json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        data = json.loads(text)
    except ValueError:
        raise WinbackError("bad_ai_reply")
    if not isinstance(data, dict):
        raise WinbackError("bad_ai_reply")
    return data


def generate_draft(kind: str, user) -> WinbackDraft:
    """Ask the gateway for a draft. Nothing is sent. The draft is saved with status `draft`."""
    from apps.intelligence import gateway
    from apps.intelligence.llm_plugin import LLMRequest

    if kind not in KINDS:
        raise WinbackError("bad_kind")
    req = LLMRequest(prompt=f"Audience: {_AUDIENCE_TEXT[kind]}.", system_prompt=SYSTEM, json_mode=True,
                     max_tokens=900, temperature=0.4, operation="winback_draft", user_id=getattr(user, "pk", None))
    try:
        resp = gateway.generate(req, feature="winback_draft")
    except gateway.AIGatewayError:
        raise WinbackError("ai_unavailable")
    fields = clean_text(_parse_json(resp.content))
    return WinbackDraft.objects.create(kind=kind, created_by=user, ai_model=(resp.model or "")[:120], **fields)


# ── approval ──────────────────────────────────────────────────────────────

def editable(draft: WinbackDraft, approval) -> bool:
    if draft.status == "draft":
        return True
    return draft.status == "pending" and approval is not None and approval.status in ("rejected", "expired", "failed")


def state_of(draft: WinbackDraft, approval) -> str:
    if draft.status == "pending" and approval is not None and approval.status in ("rejected", "expired", "failed"):
        return approval.status
    return draft.status


def in_holdout(user_id: int, share: float) -> bool:
    """Stable choice: a user is in or out of the holdout for every draft, so the comparison stays clean."""
    return (zlib.crc32(f"winback-holdout:{user_id}".encode()) % 10000) < int(share * 10000)


def _execute(req) -> dict:
    """Runs when a second staff member approves. Freezes the audience and queues the send."""
    from apps.core.flags import is_enabled

    if not is_enabled(FLAG, default=False):
        raise WinbackError("switched_off")
    draft = WinbackDraft.objects.select_for_update().get(pk=req.payload["draft_id"])
    if draft.status != "pending" or draft.approval_id != req.pk:
        raise WinbackError("not_pending")
    share = holdout_share()
    ids = audience(draft.kind)
    WinbackTarget.objects.bulk_create([
        WinbackTarget(draft=draft, user_id=uid, group="holdout" if in_holdout(uid, share) else "send")
        for uid in ids
    ])
    draft.status = "approved"
    draft.approved_at = timezone.now()
    draft.holdout_share = share
    draft.audience_size = len(ids)
    draft.save(update_fields=["status", "approved_at", "holdout_share", "audience_size"])
    from apps.analytics.tasks import send_winback

    transaction.on_commit(lambda: send_winback.delay(draft.pk))
    return {"draft_id": draft.pk, "audience": len(ids)}


def _preview(req) -> dict:
    d = WinbackDraft.objects.get(pk=req.payload["draft_id"])
    return {"kind": "fields", "fields": {"subject_en": d.subject_en, "body_en": d.body_en,
                                         "subject_ar": d.subject_ar, "body_ar": d.body_ar}}


def register() -> None:
    from apps.core import approvals

    approvals.register(approvals.ApprovalAction(
        key=ACTION, request_permission="notifications.manage", approve_permission="notifications.manage",
        execute=_execute, risk="high", ai_draft=True, preview=_preview))


# ── sending ───────────────────────────────────────────────────────────────

def render_email(draft: WinbackDraft, user) -> tuple[str, str, str]:
    """(subject, html, text). English and Arabic in one message, with the unsubscribe links."""
    from apps.emails.service import email_service, site_links
    from apps.emails.views import unsubscribe_token

    links = site_links()
    one_click = f"{email_service.tracking_domain.rstrip('/')}/emails/unsubscribe/{unsubscribe_token(user)}/"

    def paragraphs(text):
        return "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip()) or f"<p>{html.escape(text)}</p>"

    body_html = (
        f"<div style='font-family:sans-serif;max-width:560px'>"
        f"<div dir='ltr' lang='en'>{paragraphs(draft.body_en)}"
        f"<p><a href='{html.escape(links['site_url'])}'>USAM Career</a></p></div><hr>"
        f"<div dir='rtl' lang='ar'>{paragraphs(draft.body_ar)}"
        f"<p><a href='{html.escape(links['site_url'])}'>USAM Career</a></p></div><hr>"
        f"<p style='font-size:12px;color:#666'>You get this because you agreed to receive updates. "
        f"<a href='{html.escape(one_click)}'>Unsubscribe</a> · "
        f"<a href='{html.escape(links['unsubscribe_url'])}'>Notification settings</a><br>"
        f"<span dir='rtl'>وصلتك هذه الرسالة لأنك وافقت على استلام التحديثات. "
        f"<a href='{html.escape(one_click)}'>إلغاء الاشتراك</a></span></p></div>"
    )
    text = (f"{draft.body_en}\n\n{links['site_url']}\n\n---\n{draft.body_ar}\n\n{links['site_url']}\n\n"
            f"Unsubscribe / إلغاء الاشتراك: {one_click}\n")
    return f"{draft.subject_en} | {draft.subject_ar}", body_html, text


def deliver_one(target_id: int, now=None) -> str:
    """Send to one target, or record why not. Returns the resulting status. Safe to call twice."""
    from apps.emails.service import email_service
    from apps.legal.services import can_send_marketing

    now = now or timezone.now()
    User = get_user_model()
    cap, _days = cap_settings()
    with transaction.atomic():
        target = WinbackTarget.objects.select_for_update().select_related("draft").get(pk=target_id)
        if target.status != "selected" or target.group != "send":
            return target.status
        user = User.objects.select_for_update().get(pk=target.user_id)
        reason = ""
        if not user.is_active or getattr(user, "is_deleted", False) or not user.email:
            reason = "inactive_account"
        elif not can_send_marketing(user, "email"):
            reason = "opted_out"
        elif _sent_in_window(user.pk, now) >= cap:
            reason = "cap"
        elif not segments.queryset(definition(target.draft.kind), now).filter(pk=user.pk).exists():
            reason = "no_longer_lapsed"
        if reason:
            target.status, target.reason = "skipped", reason
            target.save(update_fields=["status", "reason"])
            return "skipped"
        target.status, target.sent_at = "claimed", now  # counts against the cap from this moment
        target.save(update_fields=["status", "sent_at"])
    subject, body_html, text = render_email(target.draft, user)
    ok, _tracking = email_service.send_email(user.email, subject, body_html, text_content=text,
                                             template_type="winback", user=user)
    target.status = "sent" if ok else "failed"
    target.reason = "" if ok else "send_failed"
    if not ok:
        target.sent_at = None
    target.save(update_fields=["status", "reason", "sent_at"])
    return target.status


def send_draft(draft_id: int) -> dict:
    """Send every selected target of an approved draft. Stops early when no mail account has room."""
    from apps.core.flags import is_enabled
    from apps.emails.service import email_service

    if not is_enabled(FLAG, default=False):
        return {"sent": 0, "stopped": "switched_off"}
    draft = WinbackDraft.objects.filter(pk=draft_id, status="approved").first()
    if draft is None:
        return {"sent": 0, "stopped": "not_approved"}
    sent, stopped = 0, ""
    for tid in list(draft.targets.filter(group="send", status="selected").values_list("pk", flat=True)):
        if email_service.get_available_account() is None:
            stopped = "no_mail_account_room"
            break
        if deliver_one(tid) == "sent":
            sent += 1
    if not draft.targets.filter(group="send", status="selected").exists():
        draft.status = "done"
        draft.save(update_fields=["status"])
    return {"sent": sent, "stopped": stopped}


# ── return estimate and margin impact (spec 10.5) ─────────────────────────

PAYER_KINDS = ("lapsed_payers", "failed_renewals")  # a "return" here is a successful payment
MAX_DISCOUNT_PERCENT = 50


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def return_estimate(kind: str, now=None) -> dict:
    """An ESTIMATE of the share of a group that comes back, from what past win-back runs of the same kind measured.

    Model (kept simple on purpose so it can be explained): pooled return rate of the messaged users of every
    measured past draft of this kind, with a 95% Wilson interval. The holdout rate (what happens with no message)
    is shown beside it. Confidence is by sample size: under 30 low, under 200 medium, else high. With no past run
    there is no estimate and none is invented.
    """
    now = now or timezone.now()
    sent_n = sent_k = hold_n = hold_k = runs = 0
    for d in WinbackDraft.objects.filter(kind=kind, approved_at__isnull=False).order_by("-approved_at")[:20]:
        r = results(d, now)
        if not r.get("measured"):
            continue
        runs += 1
        sent_n += r["send"]["users"]
        sent_k += r["send"]["returned"]
        hold_n += r["holdout"]["users"]
        hold_k += r["holdout"]["returned"]
    out = {"kind": kind, "label": "estimate", "runs": runs, "sample": sent_n, "probability": None,
           "low": None, "high": None, "holdout_rate": round(hold_k / hold_n, 4) if hold_n else None,
           "confidence": "none"}
    if sent_n == 0:
        out["explanation"] = "No measured past win-back run of this kind yet, so there is no estimate."
        return out
    low, high = _wilson(sent_k, sent_n)
    out.update(probability=round(sent_k / sent_n, 4), low=round(low, 4), high=round(high, 4),
               confidence="low" if sent_n < MIN_GROUP_FOR_READING else "medium" if sent_n < 200 else "high")
    out["explanation"] = (f"{sent_k} of {sent_n} messaged users came back within "
                          f"{max(1, int(settings.WINBACK_MEASURE_DAYS))} days in {runs} past run(s) of this group. "
                          f"This is an estimate from past runs, not a promise for the next one.")
    return out


def average_payment_minor(now=None) -> int | None:
    """Average successful EGP payment of the last 365 days, in minor units (real payments, no assumed price)."""
    from django.db.models import Avg

    from apps.payments.models import Payment

    now = now or timezone.now()
    avg = Payment.objects.filter(status="succeeded", currency="EGP",
                                 created_at__gte=now - timedelta(days=365)).aggregate(a=Avg("amount"))["a"]
    return int(avg) if avg else None


def margin_impact(kind: str, audience_size: int, estimate: dict, discount_percent: float = 0.0) -> dict:
    """Expected revenue and discount cost per group. A discount here is a what-if: win-back messages carry no
    offer (see clean_text) and any offer needs a person's approval. Revenue is shown only for the groups whose
    return is a payment; for the others a return is a visit and no revenue is claimed."""
    pct = min(float(MAX_DISCOUNT_PERCENT), max(0.0, float(discount_percent or 0)))
    out = {"discount_percent": pct, "expected_returns": None, "revenue_minor": None, "discount_minor": None,
           "net_minor": None, "average_payment_minor": None, "note": ""}
    p = estimate.get("probability")
    if p is None:
        out["note"] = "No estimate yet, so no figure is shown."
        return out
    out["expected_returns"] = round(audience_size * p, 1)
    if kind not in PAYER_KINDS:
        out["note"] = "A return in this group is a visit, not a payment, so no revenue figure is claimed."
        return out
    avg = average_payment_minor()
    if avg is None:
        out["note"] = "There are no successful payments in the last 365 days to take an average from."
        return out
    gross = out["expected_returns"] * avg
    out.update(average_payment_minor=avg, revenue_minor=int(gross), discount_minor=int(gross * pct / 100),
               net_minor=int(gross * (1 - pct / 100)),
               note="Revenue before costs: the platform keeps no cost data per plan.")
    return out


# ── results ───────────────────────────────────────────────────────────────

def _returned(kind: str, ids: list[int], since, until) -> int:
    """How many of these users came back after `since` (and, for payments, before `until`)."""
    from apps.core.models import UserSubscription

    User = get_user_model()
    if not ids:
        return 0
    if kind == "inactive_candidates":
        return User.objects.filter(pk__in=ids, last_login__gte=since).count()
    if kind == "abandoned_cv":
        from apps.resume.models import Resume

        return Resume.objects.filter(user_id__in=ids, updated_at__gte=since).values("user_id").distinct().count()
    from apps.payments.models import Payment

    paid = set(Payment.objects.filter(status="succeeded", order__user_id__in=ids, created_at__gte=since,
                                      created_at__lte=until).values_list("order__user_id", flat=True))
    if kind == "lapsed_payers":
        paid |= set(UserSubscription.objects.filter(user_id__in=ids, status__in=("active", "trial"),
                                                    started_at__gte=since, started_at__lte=until)
                    .values_list("user_id", flat=True))
    return len(paid)


def results(draft: WinbackDraft, now=None) -> dict:
    """Return rate of the messaged group against the holdout group. Both groups count everyone chosen
    (a user skipped at send time stays in the messaged group), so the comparison is fair."""
    now = now or timezone.now()
    if draft.approved_at is None:
        return {"measured": False}
    since = draft.approved_at
    until = min(now, since + timedelta(days=max(1, int(settings.WINBACK_MEASURE_DAYS))))
    out = {"measured": True, "since": since.isoformat(), "until": until.isoformat()}
    rows = {}
    for group in ("send", "holdout"):
        ids = list(draft.targets.filter(group=group).values_list("user_id", flat=True))
        back = _returned(draft.kind, ids, since, until)
        rows[group] = {"users": len(ids), "returned": back, "rate": round(back / len(ids), 4) if ids else None}
    rows["send"]["delivered"] = draft.targets.filter(group="send", status="sent").count()
    rows["send"]["skipped"] = draft.targets.filter(group="send", status="skipped").count()
    rows["send"]["failed"] = draft.targets.filter(group="send", status="failed").count()
    s, h = rows["send"]["rate"], rows["holdout"]["rate"]
    out.update(send=rows["send"], holdout=rows["holdout"],
               lift_points=round((s - h) * 100, 2) if s is not None and h is not None else None,
               enough_data=min(rows["send"]["users"], rows["holdout"]["users"]) >= MIN_GROUP_FOR_READING)
    return out
