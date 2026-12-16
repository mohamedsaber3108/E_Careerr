"""Spec 13 R1: the BLOCKED items on the owner's home page.

Each item is a live check of something only the owner can settle (a key, a rate, a contact, an approval). The list is
built from the real settings and rows on every page load, so an item disappears the moment it is fixed. Nothing here is
typed-in status. An item that has an admin screen links to it; a server setting names where to change it instead.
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


def _item(key, title, why, link_name="", where=""):
    return {"key": key, "title": title, "why": why, "link": _link(link_name) if link_name else "", "where": where}


def _checks():
    """(key, test, title, why, admin url name, where to change it). `test` is True when the item is BLOCKED."""
    from apps.core.flags import is_enabled
    from apps.intelligence.models import AIGatewayConfig
    from apps.monitoring.models import OnCallContact

    cfg = AIGatewayConfig.objects.first()
    return [
        ("ai_gateway", not (cfg and cfg.enabled), _("The AI gateway is off"),
         _("Rashid and every AI feature answer from the knowledge base only. Add and test a key, then turn it on."),
         "admin:ai_config", ""),
        ("egp_rate", float(getattr(settings, "AI_COST_EGP_PER_USD", 0) or 0) <= 0, _("The dollar rate is not set"),
         _("The AI margin for plans priced in EGP shows as unknown until you give the EGP-per-USD rate."),
         "admin:ai_costs", _("Server setting AI_COST_EGP_PER_USD in the .env file")),
        ("oncall", not OnCallContact.objects.filter(is_active=True).exists(), _("Nobody is on call"),
         _("High and critical alerts are e-mailed to the on-call contacts. With none, nobody gets the e-mail."),
         "admin:monitoring_oncallcontact_changelist", ""),
        ("ses_sns", not getattr(settings, "SES_SNS_TOPIC_ARN", ""), _("E-mail bounce topic is not set"),
         _("Bounces and complaints are refused until the SES topic is set. Set it before any e-mail campaign."),
         "", _("Server setting SES_SNS_TOPIC_ARN in the .env file")),
        ("error_tracking", not getattr(settings, "SENTRY_DSN", ""), _("Error tracking is off"),
         _("Crashes are not collected anywhere. Choose a host, then set the address."),
         "", _("Server setting SENTRY_DSN in the .env file")),
        ("payments", not getattr(settings, "PAYMENTS_ENABLED", False), _("Payments are off"),
         _("Nobody can pay yet. Payments need the payment provider's details, approved prices and a sandbox test."),
         "admin:payments_finance", ""),
        ("plan_limits", not is_enabled("entitlements_enforced", default=False), _("Plan limits are not enforced"),
         _("Every plan feature is open to everyone until you approve the prices and turn plan limits on."),
         "admin:core_featureflag_changelist", ""),
    ]


def blocked_items(allowed: set[str]) -> list[dict]:
    """The items that are blocked right now, for a staff member who may see them. Never raises."""
    if PERMISSION not in allowed:
        return []
    try:
        return [_item(key, title, why, link, where)
                for key, blocked, title, why, link, where in _checks() if blocked]
    except Exception:  # the home page must still load
        logger.exception("owner_blockers_failed")
        return []
