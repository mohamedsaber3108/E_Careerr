"""Spec 14 E11: upgrade moments. When a plan limit is hit, Rashid explains the limit and the plan that removes it.

The wording is fixed text filled with the server's own numbers (what the plan allows, what was used, which public plan
gives more and its live price). No model is called, so it works with no AI key and costs nothing. Nothing here
changes what a plan allows or refuses: the refusal itself is `apps/payments/entitlements.py`, and this module only
READS the same numbers to explain them. The client sends only the feature key; it never supplies a number.

Never blocks safety or account features, in two ways:
  * EXEMPT_FEATURES (paying, cancelling, notifications) never get an upgrade moment, whatever the plan says;
  * no data-protection, sign-in or account route is gated by a plan (a test scans the account, legal and privacy
    apps for any entitlement decorator).

Behind the `rashid_upgrade_moments` switch (OFF by default; the view reads it with default=False). With it off the
normal upgrade dialog shows as before.
"""
from __future__ import annotations

from apps.payments.fx import to_major

FLAG = "rashid_upgrade_moments"
# Account and safety areas that must never be turned into a sales moment.
EXEMPT_FEATURES = frozenset({"billing_checkout", "notification_center"})

_PERIOD = {
    "month": ("this month", "هذا الشهر"),
    "day": ("today", "اليوم"),
    "week": ("this week", "هذا الأسبوع"),
}
_REASSURE = ("Your account, your data and your privacy settings are never limited.",
             "حسابك وبياناتك وإعدادات الخصوصية لا تتقيّد أبدًا.")


def _plan_phrase(option: dict, ar: bool) -> str:
    """The plan name and, when the plan has a live price, its first price exactly as the price list states it."""
    name = (option.get("name_ar") if ar else option.get("name_en")) or option.get("name_en") or option["plan"]
    prices = option.get("prices") or []
    if not prices:
        return name
    p = prices[0]
    return f"{name} ({to_major(p['amount'], p['currency']).normalize():f} {p['currency']})"


def _value_word(value, ar: bool) -> str:
    if value == -1:
        return "بلا حد" if ar else "no limit"
    if value is True:
        return "مشمولة" if ar else "included"
    return str(value)


def build(user, feature_key: str, lang: str = "en") -> dict:
    """The moment for one feature: {"needed": False} when the plan allows it, else the text and the plan options.

    Returns {"exempt": True} for an account or safety feature, and {"unknown": True} for a key outside the catalogue.
    """
    from apps.payments import entitlements
    from apps.payments.models import Feature

    ar = lang == "ar"
    if feature_key in EXEMPT_FEATURES:
        return {"exempt": True, "needed": False}
    feature = Feature.objects.filter(key=feature_key, is_active=True).first()
    if feature is None:
        return {"unknown": True, "needed": False}
    subject = entitlements.pick_subject(user, feature_key)
    resolved = entitlements.resolve(subject, feature_key)
    if resolved.switched_off:
        return {"needed": False, "switched_off": True}  # a switched-off feature is not a plan problem
    used = entitlements.used(subject, feature_key) if resolved.period != "none" else 0
    reason = entitlements._allowed(resolved, 1, used)
    if reason is None:
        return {"needed": False}
    options = entitlements.upgrade_options(subject, feature_key, resolved.value)
    label = (feature.label_ar if ar and feature.label_ar else feature.label_en) or feature_key
    period_en, period_ar = _PERIOD.get(resolved.period, ("", ""))
    when = f" {period_ar if ar else period_en}".rstrip()

    if reason == "limit_reached":
        first = (f"توقفتُ هنا: استخدمتَ {used} من {resolved.value} من «{label}»{when}." if ar
                 else f"I stopped here: you have used {used} of {resolved.value} {label}{when}.")
    else:
        first = (f"«{label}» ليست ضمن باقتك الحالية." if ar else f"{label} is not part of your current plan.")

    if options:
        best = options[0]
        plan = _plan_phrase(best, ar)
        value_word = _value_word(best.get("value"), ar)
        second = (f"باقة {plan} تمنحك {value_word}." if ar else f"The {plan} plan gives you {value_word}.")
    else:
        second = ("لا أرى باقة تضيف المزيد الآن، ولا شيء مفقود: يمكنك متابعة كل ما عداه." if ar
                  else "I do not see a plan that adds more right now. Nothing is lost: you can keep using everything else.")
    text = f"{first} {second} {_REASSURE[1] if ar else _REASSURE[0]}"
    return {"needed": True, "reason": reason, "feature": feature_key, "text": text, "used": used,
            "limit": resolved.value, "upgrade_options": options}
