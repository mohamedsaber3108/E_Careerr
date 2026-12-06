"""
P09 (spec 07 task 9): VAT line on an invoice and the receipt email.

Both run only on the MPGS path after `mark_order_paid` (see mpgs_confirm.confirm_order) and only while
PAYMENTS_ENABLED is true. Nothing here changes what a customer is charged: the stored price is VAT-inclusive,
so the VAT line is a split of the amount already paid.

The VAT rate is read from the admin-editable PricingSetting `vat`:
    {"rate_percent": 14, "individuals_price_includes_vat": true, "companies_price_includes_vat": false,
     "active": true}   # "active" is optional; false switches the VAT line off
A price that is VAT-EXCLUSIVE (companies, per the catalogue) would need VAT added on top of the charge. That
changes the amount charged and is an owner decision, so no line is written for it.

The receipt email is sent once per order (a FinancialAuditLog row `receipt.sent` is the record) and only while
the `billing_receipt_email` switch is on (default off).
"""
from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.utils import timezone

from apps.core import flags

from .models import FinancialAuditLog, Invoice, InvoiceItem, Order, PricingSetting

log = logging.getLogger(__name__)

VAT_PREFIX = "VAT "
RECEIPT_FLAG = "billing_receipt_email"


def vat_setting() -> dict:
    row = PricingSetting.objects.filter(key="vat").first()
    return row.value_json if row and isinstance(row.value_json, dict) else {}


def price_includes_vat(order: Order, setting: dict | None = None) -> bool:
    setting = vat_setting() if setting is None else setting
    if order.package.audience == "employer":
        return bool(setting.get("companies_price_includes_vat", False))
    return bool(setting.get("individuals_price_includes_vat", True))


def vat_rate(setting: dict | None = None) -> Decimal:
    """The active VAT percent, or 0 when unset, invalid or switched off."""
    setting = vat_setting() if setting is None else setting
    if setting.get("active") is False:
        return Decimal(0)
    try:
        rate = Decimal(str(setting.get("rate_percent", 0)))
    except (InvalidOperation, ValueError):
        return Decimal(0)
    return rate if rate > 0 else Decimal(0)


def split_inclusive(total: int, rate: Decimal) -> tuple[int, int]:
    """(net, vat) in minor units for a VAT-inclusive total. net + vat == total always."""
    if total <= 0 or rate <= 0:
        return int(total), 0
    net = int((Decimal(total) * 100 / (100 + rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return net, int(total) - net


def _rate_label(rate: Decimal) -> str:
    return format(rate.normalize(), "f")


def add_vat_line(invoice: Invoice) -> InvoiceItem | None:
    """Split the single package line of a paid invoice into net + a VAT line. Idempotent.

    Returns the VAT line, or None when no line applies (no rate, VAT-exclusive price, free order,
    or the invoice does not have exactly the one package line `mark_order_paid` writes).
    """
    existing = invoice.items.filter(description__startswith=VAT_PREFIX).first()
    if existing is not None:
        return existing
    setting = vat_setting()
    rate = vat_rate(setting)
    order = invoice.order
    if rate <= 0 or order.total <= 0 or not price_includes_vat(order, setting):
        return None
    items = list(invoice.items.all())
    if len(items) != 1 or items[0].amount != invoice.total:
        return None
    net, vat = split_inclusive(int(invoice.total), rate)
    line = items[0]
    line.unit_amount = net
    line.amount = net
    line.save(update_fields=["unit_amount", "amount"])
    return InvoiceItem.objects.create(
        invoice=invoice, description=f"{VAT_PREFIX}{_rate_label(rate)}% (included)", quantity=1,
        unit_amount=vat, amount=vat)


def _receipt_text(order: Order, invoice: Invoice) -> tuple[str, str, str]:
    lines = [(i.description, i.amount) for i in invoice.items.all().order_by("created_at")]
    money = lambda v: f"{v / 100:.2f} {order.currency}"  # noqa: E731
    subject = f"Your receipt {invoice.reference}"
    body_lines = [f"Thank you. We received your payment for order {order.reference}.", ""]
    body_lines += [f"{d}: {money(a)}" for d, a in lines]
    body_lines += ["", f"Total paid: {money(invoice.total)}", f"Invoice: {invoice.reference}"]
    text = "\n".join(body_lines)
    html = "<p>" + "</p><p>".join(l if l else "&nbsp;" for l in body_lines) + "</p>"
    return subject, text, html


def send_receipt(order: Order) -> bool:
    """Email the receipt once. False when switched off, already sent, nothing to send, or the send failed."""
    if not flags.is_enabled(RECEIPT_FLAG, user=order.user, default=False):
        return False
    if FinancialAuditLog.objects.filter(action="receipt.sent", entity_ref=order.reference).exists():
        return False
    invoice = order.invoices.filter(status=Invoice.Status.PAID).order_by("-created_at").first()
    email = getattr(order.user, "email", "")
    if invoice is None or not email:
        return False
    from apps.emails.service import EmailService

    subject, text, html = _receipt_text(order, invoice)
    try:
        ok, _tracking = EmailService().send_email(
            to_email=email, subject=subject, html_content=html, text_content=text,
            template_type="receipt", user=order.user, tracking_enabled=False)
    except Exception:  # noqa: BLE001 - a mail problem must never undo a verified payment
        log.exception("receipt email failed for %s", order.reference)
        return False
    if ok:
        FinancialAuditLog.objects.create(
            action="receipt.sent", entity_type="Order", entity_ref=order.reference,
            context={"invoice": invoice.reference, "at": timezone.now().isoformat()})
    return bool(ok)


def finalize_paid_order(order: Order) -> None:
    """After a verified payment on the MPGS path: VAT line, then receipt. Never raises."""
    if not getattr(settings, "PAYMENTS_ENABLED", False):
        return
    try:
        invoice = order.invoices.filter(status=Invoice.Status.PAID).order_by("-created_at").first()
        if invoice is not None:
            add_vat_line(invoice)
        send_receipt(order)
    except Exception:  # noqa: BLE001
        log.exception("invoice finalisation failed for %s", order.reference)
