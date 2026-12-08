"""
PaymentProvider abstraction.

The platform never hard-codes itself against one gateway. Concrete adapters
(Stripe, AlexBank, Paymob, Fawry) implement only the operations the provider
genuinely supports. Business code depends on this interface, not the provider.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ProviderError(Exception):
    pass


@dataclass
class ProviderResult:
    """Normalized result of a provider operation."""
    ok: bool
    provider_reference: str = ""
    status: str = ""                    # provider-native status string
    # For hosted checkout flows, the URL to redirect the customer to.
    checkout_url: str = ""
    raw: dict = field(default_factory=dict)
    error: str = ""


class PaymentProvider(ABC):
    """Interface every gateway adapter implements."""

    name: str = "base"

    @abstractmethod
    def create_payment(self, *, amount: int, currency: str, reference: str,
                       metadata: dict | None = None) -> ProviderResult:
        """Create a payment/checkout session. Returns a checkout_url or ref."""

    @abstractmethod
    def verify_payment(self, provider_reference: str) -> ProviderResult:
        """Fetch the authoritative status from the provider."""

    def refund_payment(self, *, provider_reference: str, amount: int) -> ProviderResult:
        raise ProviderError(f"{self.name} does not support refunds")

    # Saved payment method by gateway token (dunning card retry). Both are OPTIONAL: a gateway that cannot do it
    # keeps these defaults. No card data ever passes through here, only the gateway's own token reference.
    def saved_method_from_result(self, gateway_result) -> dict | None:
        """From a VERIFIED payment's gateway result, return {"token", "brand", "last4", "expiry_month",
        "expiry_year"} when the gateway returned a reusable token, else None. Default: None."""
        return None

    def charge_saved_method(self, *, token: str, amount: int, currency: str, reference: str,
                            idempotency_key: str, metadata: dict | None = None) -> ProviderResult:
        """Charge a saved token off-session. The same idempotency_key must never charge twice. The caller
        verifies the result with verify_payment before granting anything."""
        raise ProviderError(f"{self.name} does not support charging a saved payment method")

    @abstractmethod
    def parse_webhook(self, *, body: bytes, headers: dict) -> dict:
        """Verify the signature and return a normalized event dict:
        {event_id, event_type, provider_reference, status, signature_valid, raw}.
        Raise ProviderError on an invalid signature."""


# Providers whose generic checkout is BLOCKED on an owner input. They are listed in docs/go-live/STUB_SCAN.md
# as BLOCKED (not as live stubs) and can never be chosen for a generic checkout. The MPGS hosted-checkout path
# (mpgs_views / mpgs_confirm) is separate and does not go through this list.
BLOCKED_PROVIDERS = {
    "alexbank": "BLOCKED: needs the bank's API documents and credentials (spec 07 task 8).",
}


def blocked_reason(name: str) -> str:
    """Why a provider cannot be selected, or '' when it can."""
    return BLOCKED_PROVIDERS.get((name or "").lower(), "")


def get_provider(name: str) -> PaymentProvider:
    """Factory: resolve a provider adapter by name."""
    name = (name or "").lower()
    if name == "stripe":
        from django.conf import settings

        # Browser e2e only: config/settings/e2e.py names a test gateway for the generic "stripe" checkout the web
        # app starts. Honoured only while DEBUG is on; production settings never define it, and it is ignored
        # (the real adapter is returned) whenever DEBUG is off.
        e2e_gateway = getattr(settings, "PAYMENTS_E2E_GATEWAY", "")
        if e2e_gateway and settings.DEBUG:
            return get_provider(e2e_gateway)
        from .stripe_provider import StripeProvider
        return StripeProvider()
    if name == "alexbank":
        from .alexbank_provider import AlexBankProvider
        return AlexBankProvider()
    if name == "alexbank_mock":
        from django.conf import settings

        if not settings.DEBUG:
            # Test double: impossible to select in production (go-live rule 4), whatever the env says.
            raise ProviderError(f"Unknown payment provider: {name!r}")
        from .alexbank_provider import AlexBankMockProvider
        return AlexBankMockProvider()
    raise ProviderError(f"Unknown payment provider: {name!r}")
