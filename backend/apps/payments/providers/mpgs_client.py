"""
MPGS (Mastercard Gateway) Hosted Checkout client, P1: create a session and
retrieve an order. Server side only. All config comes from Django settings
(read from env in config/settings/base.py). No secret is logged or returned.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

import requests  # noqa: F401 (mpgs_operations and the tests use c.requests)
from django.conf import settings

from .alexbank_provider import AlexBankConfigError, AlexBankTransportError, AlexBankError

_REQUIRED = ("MPGS_MERCHANT_ID", "MPGS_API_PASSWORD", "MPGS_BASE_URL")


@dataclass(frozen=True)
class MpgsSession:
    session_id: str
    success_indicator: str


@dataclass(frozen=True)
class MpgsOrder:
    order_id: str
    result: str = ""
    status: str = ""
    total_captured_amount: str = ""
    currency: str = ""
    raw: dict = field(default_factory=dict)


def format_amount(minor_units: int) -> str:
    """Minor units (piasters) to the gateway's 2-digit decimal string."""
    return f"{Decimal(int(minor_units)) / 100:.2f}"


def _require_ready() -> dict:
    """Refuse (before any network call) when payments are off or unconfigured."""
    if not getattr(settings, "PAYMENTS_ENABLED", False):
        raise AlexBankConfigError("Payments are not enabled")
    missing = [k for k in _REQUIRED if not getattr(settings, k, "")]
    if missing:
        raise AlexBankConfigError("MPGS not configured. Missing: " + ", ".join(missing))
    if not str(settings.MPGS_BASE_URL).startswith("https://"):
        raise AlexBankConfigError("MPGS_BASE_URL must start with https://")
    return {
        "mid": settings.MPGS_MERCHANT_ID,
        "pw": settings.MPGS_API_PASSWORD,
        "base": settings.MPGS_BASE_URL.rstrip("/"),
        "ver": settings.MPGS_API_VERSION,
        "timeout": settings.MPGS_TIMEOUT_SECONDS,
    }


def _url(c: dict, path: str) -> str:
    return f"{c['base']}/api/rest/version/{c['ver']}/merchant/{c['mid']}/{path}"


def _auth(c: dict) -> tuple[str, str]:
    return (f"merchant.{c['mid']}", c["pw"])


def _check_order_id(order_id: str) -> None:
    from ..references import is_own_order_id
    if not is_own_order_id(order_id):
        raise AlexBankError("Order id is not valid for this site")


def _json(resp) -> dict:
    try:
        data = resp.json()
    except ValueError as e:
        raise AlexBankTransportError("Gateway returned a non-JSON answer") from e
    if not isinstance(data, dict):
        raise AlexBankTransportError("Gateway returned an unexpected answer")
    if resp.status_code >= 400 or data.get("result") == "ERROR":
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        raise AlexBankTransportError(
            f"Gateway error HTTP {resp.status_code}: "
            f"{err.get('cause', '')} {err.get('explanation', '')}".strip()
        )
    return data
