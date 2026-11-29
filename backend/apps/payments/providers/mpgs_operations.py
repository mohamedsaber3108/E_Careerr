"""
MPGS operations (P1): create_checkout_session and retrieve_order.
Helpers and config live in mpgs_client.py. Tests patch `requests.post` and
`requests.get` on the mpgs_client module.
"""
from __future__ import annotations

from urllib.parse import quote

from django.conf import settings

from . import mpgs_client as c
from .alexbank_provider import AlexBankTransportError


def create_checkout_session(order) -> c.MpgsSession:
    """INITIATE_CHECKOUT for a server-side order. The amount, currency and id
    come only from the order row, never from the browser."""
    cfg = c._require_ready()
    c._check_order_id(order.reference)
    if int(order.total) <= 0:
        raise c.AlexBankError("Order total must be positive")

    interaction = {
        "operation": settings.MPGS_SALE_OPERATION,  # config, default PAY
        "returnUrl": settings.MPGS_RETURN_URL,
    }
    if settings.MPGS_MERCHANT_NAME:
        interaction["merchant"] = {"name": settings.MPGS_MERCHANT_NAME}
    body = {
        "apiOperation": "INITIATE_CHECKOUT",
        "interaction": interaction,
        "order": {
            "id": order.reference,
            "amount": c.format_amount(order.total),
            "currency": order.currency,
            "description": (order.package.name or "USAM order")[:127],
        },
    }
    try:
        resp = c.requests.post(
            c._url(cfg, "session"), json=body, auth=c._auth(cfg),
            timeout=cfg["timeout"],
        )
    except c.requests.RequestException as e:
        # Do not include the exception text: it can echo the URL.
        raise AlexBankTransportError("Gateway unreachable") from e
    data = c._json(resp)
    session = data.get("session") if isinstance(data.get("session"), dict) else {}
    session_id = session.get("id") or ""
    if not session_id:
        raise AlexBankTransportError("Gateway answer had no session id")
    return c.MpgsSession(
        session_id=str(session_id),
        success_indicator=str(data.get("successIndicator") or ""),
    )


def retrieve_order(order_id: str) -> c.MpgsOrder:
    """GET order. The only proof of payment for the Return and webhook steps
    (P2). Unknown fields are ignored; missing optional fields become ''.
    shortcut: no retry on timeout, add one GET retry in P2 if needed."""
    cfg = c._require_ready()
    c._check_order_id(order_id)
    try:
        resp = c.requests.get(
            c._url(cfg, f"order/{quote(order_id, safe='')}"),
            auth=c._auth(cfg), timeout=cfg["timeout"],
        )
    except c.requests.RequestException as e:
        raise AlexBankTransportError("Gateway unreachable") from e
    data = c._json(resp)

    def s(key: str) -> str:
        v = data.get(key)
        return "" if v is None else str(v)

    return c.MpgsOrder(
        order_id=s("id"), result=s("result"), status=s("status"),
        total_captured_amount=s("totalCapturedAmount"), currency=s("currency"),
        raw=data,
    )
