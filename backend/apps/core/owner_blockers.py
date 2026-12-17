"""Spec 13 R1: the BLOCKED items on the owner's home page.

Each item is a live check of something only the owner can settle (a key, a rate, a contact, an approval). The list is
built from the real settings and rows on every page load, so an item disappears the moment it is fixed. Nothing here is
typed-in status. An item that has an admin screen links to it, but only for a person who may open that screen; a server
setting names where to change it instead. A check that fails to run shows as "Could not check", never as "fine".
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)

PERMISSION = "system.health"  # the same permission as the alerts tile: the people who run the platform


def _link(name: str) -> str:
    try:
        return reverse(name)
    except NoReverseMatch:
        return ""


def _egp_rate_unset() -> bool:
    try:
        return float(getattr(settings, "AI_COST_EGP_PER_USD", 0) or 0) <= 0
    except (TypeError, ValueError):
        return True  # a value that is not a number is as good as unset


def _gateway_off() -> bool:
    from apps.intelligence.models import AIGatewayConfig

    cfg = AIGatewayConfig.objects.first()
    return not (cfg and cfg.enabled)


def _nobody_on_call() -> bool:
    from apps.monitoring.models import OnCallContact

    return not OnCallContact.objects.filter(is_active=True).exists()


def _plan_limits_off() -> bool:
    from apps.core.flags import is_enabled

    return not is_enabled("entitlements_enforced", default=False)


# key, "is it blocked?" test, title, why, admin url name, where to change it, permission the linked screen needs
CHECKS = [
    ("ai_gateway", _gateway_off, _("The AI gateway is off"),
     _("Rashid and every AI feature answer from the knowledge base only. Add and test a key, then turn it on."),
     "admin:ai_config", "", "ai.config"),
    ("egp_rate", _egp_rate_unset, _("The dollar rate is not set"),
     _("The AI margin for plans priced in EGP shows as unknown until you give the EGP-per-USD rate."),
     "admin:ai_costs", _("Server setting AI_COST_EGP_PER_USD in the .env file"), "ai.config"),
    ("oncall", _nobody_on_call, _("Nobody is on call"),
     _("High and critical alerts are e-mailed to the on-call contacts. With none, nobody gets the e-mail."),
     "admin:monitoring_oncallcontact_changelist", "", "system.flags"),
    ("ses_sns", lambda: not getattr(settings, "SES_SNS_TOPIC_ARN", ""), _("E-mail bounce topic is not set"),
     _("Bounces and complaints are refused until the SES topic is set. Set it before any e-mail campaign."),
     "", _("Server setting SES_SNS_TOPIC_ARN in the .env file"), ""),
    ("error_tracking", lambda: not getattr(settings, "SENTRY_DSN", ""), _("Error tracking is off"),
     _("Crashes are not collected anywhere. Choose a host, then set the address."),
     "", _("Server setting SENTRY_DSN in the .env file"), ""),
    ("payments", lambda: not getattr(settings, "PAYMENTS_ENABLED", False), _("Payments are off"),
     _("Nobody can pay yet. Payments need the payment provider's details, approved prices and a sandbox test."),
     "admin:payments_finance", "", "finance.view"),
    ("plan_limits", _plan_limits_off, _("Plan limits are not enforced"),
     _("Every plan feature is open to everyone until you approve the prices and turn plan limits on."),
     "admin:core_featureflag_changelist", "", "system.flags"),
]


def blocked_items(allowed: set[str]) -> list[dict]:
    """The items that are blocked right now, for a staff member who may see them. Never raises.

    A check that fails is listed as "Could not check", so a broken check can never read as "nothing is blocked".
    The link is given only to someone who holds the permission of the screen it opens.
    """
    if PERMISSION not in allowed:
        return []
    items = []
    for key, test, title, why, link_name, where, permission in CHECKS:
        try:
            blocked = bool(test())
        except Exception:
            logger.exception("owner_blocker_check_failed key=%s", key)
            items.append({"key": key, "title": _("Could not check: %(item)s") % {"item": title},
                          "why": _("The check failed. Look in the server log."), "link": "", "where": ""})
            continue
        if blocked:
            can_open = bool(link_name) and (not permission or permission in allowed)
            items.append({"key": key, "title": title, "why": why,
                          "link": _link(link_name) if can_open else "", "where": where})
    return items
