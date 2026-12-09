"""Single catalogue of consent purposes (SHC-15). Names only: no stored data is renamed.

Two stores exist today and keep their own keys:
  * cookie categories (CookieCategory.Key, CookieConsent.categories JSON): necessary, functional, analytics, marketing
  * ConsentPurpose.key rows (seed_legal): marketing_emails, marketing_sms, talent_pool, ai_processing, cookie_*
CONSENT_PURPOSES gives each one a stable id; ALIASES maps every name the code uses to that id.
Use purpose_for(name) to normalise. Keep this module free of model imports.
"""
from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

# Stable ids. Values equal the cookie-category keys already stored in CookieConsent.categories.
NECESSARY = "necessary"
FUNCTIONAL = "functional"
ANALYTICS = "analytics"
MARKETING = "marketing"
MARKETING_EMAIL = "marketing_email"
MARKETING_SMS = "marketing_sms"
TALENT_POOL = "talent_pool"
AI_PROCESSING = "ai_processing"


@dataclass(frozen=True)
class ConsentPurposeDef:
    id: str
    label: object  # lazy English label (Arabic via the .po catalogue)
    legal_basis: object
    read_by: tuple  # code paths that read this purpose
    default: bool  # state when the user has made no choice
    required: bool = False


CONSENT_PURPOSES = {p.id: p for p in (
    ConsentPurposeDef(
        NECESSARY, _("Strictly necessary"),
        _("Legitimate interest: session, security and login state. Cannot be declined."),
        ("apps.legal.views.cookie_consent_record",), True, required=True),
    ConsentPurposeDef(
        FUNCTIONAL, _("Functional"),
        _("Consent: remembers preferences such as language and theme."),
        ("apps.legal.models.CookieConsent",), False),
    ConsentPurposeDef(
        ANALYTICS, _("Analytics"),
        _("Consent: product analytics events and the checkout funnel."),
        ("apps.analytics.views_events.has_consent", "apps.analytics.product_events",
         "apps.payments.funnel", "apps.analytics.taxonomy"), False),
    ConsentPurposeDef(
        MARKETING, _("Marketing"),
        _("Consent: marketing cookies. Not currently in active use."),
        ("apps.legal.models.CookieConsent",), False),
    ConsentPurposeDef(
        MARKETING_EMAIL, _("Marketing emails"),
        _("Consent: promotional email, withdrawable at any time."),
        ("apps.legal.services.can_send_marketing", "apps.emails.policy", "apps.emails.tasks",
         "apps.emails.center_service", "apps.notifications.campaigns", "apps.analytics.winback"), False),
    ConsentPurposeDef(
        MARKETING_SMS, _("Marketing SMS"),
        _("Consent: promotional text messages, withdrawable at any time."),
        ("apps.legal.services.can_send_marketing",), False),
    ConsentPurposeDef(
        TALENT_POOL, _("Talent Pool visibility"),
        _("Consent: lets verified employers discover your profile."),
        ("apps.legal.services.current_consent_status",), False),
    ConsentPurposeDef(
        AI_PROCESSING, _("AI-assisted processing"),
        _("Consent: AI features process your profile and CV data."),
        ("apps.legal.services.current_consent_status",), False),
)}

# Every name used in code or stored data -> catalogue id.
ALIASES = {
    **{pid: pid for pid in CONSENT_PURPOSES},
    # ConsentPurpose.key rows seeded by seed_legal
    "marketing_emails": MARKETING_EMAIL,
    "cookie_analytics": ANALYTICS,
    "cookie_marketing": MARKETING,
    "cookie_functional": FUNCTIONAL,
    # can_send_marketing(user, channel)
    "email": MARKETING_EMAIL,
    "sms": MARKETING_SMS,
}


def purpose_for(name):
    """Catalogue id for any known consent name, or None."""
    return ALIASES.get(name)
