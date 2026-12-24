"""
P09 (spec 07 task 9): VAT on invoices, the invoice document and the receipt email.

Owner order: Egypt VAT 14%, prices shown VAT-INCLUSIVE for every plan, rate editable in the admin pricing settings
(PricingSetting `vat`), with a per-audience override:
    {"rate_percent": 14, "individuals_price_includes_vat": true, "companies_price_includes_vat": true,
     "active": true}   # missing include flags default to true; "active": false switches VAT off
A price marked VAT-EXCLUSIVE would need VAT added on top of the charge. That changes the amount charged, so no
VAT line is written for it and the invoice says VAT is not included.

Rounding rule (one rule, integer minor units): for a VAT-inclusive gross G (piastres) and rate r percent,
    net = round_half_up(G * 100 / (100 + r)),  vat = G - net
so net + vat == G exactly. Coupons are applied before this split (the gross is the order total after discount).

The VAT terms (rate and inclusive) are fixed when the ORDER is created (FinancialAuditLog `order.vat_terms`), so a
later change in the admin affects new orders only. A stored invoice line is never rewritten.

The receipt email is sent once per order (FinancialAuditLog `receipt.sent`) and only while the
`billing_receipt_email` switch is on (default off). It uses the same invoice document as the invoice endpoint.
"""
from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from html import escape

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from apps.core import flags

from .finance_labels import FINANCE_LABELS
from .fx import decimals, to_major
from .models import FinancialAuditLog, Invoice, InvoiceItem, Order, PricingSetting

log = logging.getLogger(__name__)

VAT_PREFIX = "VAT "
RECEIPT_FLAG = "billing_receipt_email"
TERMS_ACTION = "order.vat_terms"


def vat_setting() -> dict:
    row = PricingSetting.objects.filter(key="vat").first()
    return row.value_json if row and isinstance(row.value_json, dict) else {}


def _includes(audience: str, setting: dict) -> bool:
    key = "companies_price_includes_vat" if audience == "employer" else "individuals_price_includes_vat"
    if key in setting:
        return bool(setting[key])
    # P02 admin format (payments 0009 seed): display_mode plus a per-audience override, "inclusive" or "exclusive".
    aud = "employer" if audience == "employer" else "individual"
    mode = (setting.get("audience_override") or {}).get(aud) or setting.get("display_mode") or "inclusive"
    return mode != "exclusive"


def price_includes_vat(order: Order, setting: dict | None = None) -> bool:
    if setting is None:
        return order_terms(order)["inclusive"]
    return _includes(order.package.audience, setting)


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


def current_terms(audience: str) -> dict:
    setting = vat_setting()
    return {"rate_percent": str(vat_rate(setting)), "inclusive": _includes(audience, setting)}


def order_terms(order: Order) -> dict:
    """The VAT terms fixed when the order was created; current settings for an order made before this rule."""
    row = (FinancialAuditLog.objects.filter(action=TERMS_ACTION, entity_ref=order.reference)
           .values_list("context", flat=True).first())
    terms = row if isinstance(row, dict) and "rate_percent" in row else current_terms(order.package.audience)
    return {"rate": Decimal(str(terms["rate_percent"])), "inclusive": bool(terms["inclusive"])}


@receiver(post_save, sender=Order, dispatch_uid="payments_order_vat_terms")
def _fix_vat_terms(sender, instance: Order, created: bool, **kwargs):
    if not created:
        return
    try:
        FinancialAuditLog.objects.create(action=TERMS_ACTION, entity_type="Order", entity_ref=instance.reference,
                                         context=current_terms(instance.package.audience))
    except Exception:  # noqa: BLE001 - an order must never fail because of this record
        log.exception("could not record VAT terms for %s", instance.reference)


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

    Uses the VAT terms fixed when the order was created. Returns the VAT line, or None when no line applies
    (no rate, VAT-exclusive price, free order, or not exactly the one package line `mark_order_paid` writes).
    """
    existing = invoice.items.filter(description__startswith=VAT_PREFIX).first()
    if existing is not None:
        return existing
    order = invoice.order
    terms = order_terms(order)
    rate = terms["rate"]
    if rate <= 0 or order.total <= 0 or not terms["inclusive"]:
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


# ── Invoice document ─────────────────────────────────────────────────────────

SELLER_FIELDS = (("name", "BILLING_SELLER_NAME"), ("tax_id", "BILLING_SELLER_TAX_ID"),
                 ("address", "BILLING_SELLER_ADDRESS"))


def seller() -> dict:
    """Seller details from settings. An empty value is None: never a made-up name or tax number."""
    return {k: (str(getattr(settings, s, "") or "").strip() or None) for k, s in SELLER_FIELDS}


def seller_status() -> dict:
    s = seller()
    return {**s, "missing": [k for k, v in s.items() if not v]}


def _rate_of(item_description: str) -> str:
    return item_description[len(VAT_PREFIX):].split("%")[0] if item_description.startswith(VAT_PREFIX) else ""


def invoice_document(invoice: Invoice) -> dict:
    """Everything an invoice or receipt shows, from stored rows only (integer minor units)."""
    order = invoice.order
    items = list(invoice.items.order_by("created_at"))
    vat_items = [i for i in items if i.description.startswith(VAT_PREFIX)]
    lines = [i for i in items if not i.description.startswith(VAT_PREFIX)]
    vat_amount = sum(i.amount for i in vat_items)
    net = sum(i.amount for i in lines)
    terms = order_terms(order)
    user = order.user
    return {
        "reference": invoice.reference, "order": order.reference, "status": invoice.status,
        "issued_at": invoice.issued_at, "currency": invoice.currency,
        "seller": seller(),
        "buyer": {"name": (getattr(user, "full_name", "") or "").strip() or None, "email": user.email,
                  "company": order.company.name if order.company_id else None},
        "lines": [{"description": i.description, "quantity": i.quantity, "unit_amount": i.unit_amount,
                   "amount": i.amount} for i in lines],
        "subtotal": int(order.subtotal), "discount": int(order.discount),
        "net": int(net), "vat_rate_percent": (_rate_of(vat_items[0].description) if vat_items
                                              else _rate_label(terms["rate"]) if terms["rate"] > 0 else "0"),
        "vat_amount": int(vat_amount), "vat_included": bool(vat_items),
        "total": int(invoice.total),
    }


_T = {
    "en": {"title": "Invoice", "receipt": "Receipt", "seller": "Seller", "tax_id": "Tax ID", "buyer": "Buyer",
           "reference": "Invoice", "order": "Order", "date": "Date", "item": "Item", "amount": "Amount",
           "net": "Net", "vat": "VAT {rate}% (included)", "vat_none": "VAT not included", "discount": "Discount",
           "total": "Total paid", "not_set": "not set", "thanks": "Thank you. We received your payment."},
    "ar": {"title": FINANCE_LABELS["invoice"][1], "receipt": FINANCE_LABELS["receipt"][1], "seller": "البائع",
           "tax_id": "الرقم الضريبي", "buyer": "المشتري",
           "reference": "الفاتورة", "order": "الطلب", "date": "التاريخ", "item": "البند", "amount": "المبلغ",
           "net": "الصافي", "vat": FINANCE_LABELS["vat"][1] + " {rate}٪ (مشمولة)", "vat_none": "الضريبة غير مشمولة",
           "discount": "الخصم", "total": "الإجمالي المدفوع", "not_set": "غير محدد",
           "thanks": "شكراً لك. استلمنا دفعتك."},
}


def _money(minor: int, currency: str) -> str:
    sign = "-" if minor < 0 else ""
    return f"{sign}{to_major(abs(int(minor)), currency):.{decimals(currency)}f} {currency}"


def render(doc: dict, lang: str = "en") -> tuple[str, str, str]:
    """(subject, text, html) for one language. Arabic is rendered right-to-left."""
    lang = "ar" if lang == "ar" else "en"
    t = _T[lang]
    cur = doc["currency"]
    s = doc["seller"]
    rows = [(t["seller"], s["name"] or t["not_set"]), (t["tax_id"], s["tax_id"] or t["not_set"]),
            (t["buyer"], " / ".join(x for x in (doc["buyer"]["company"], doc["buyer"]["name"], doc["buyer"]["email"])
                                    if x)),
            (t["reference"], doc["reference"]), (t["order"], doc["order"]),
            (t["date"], doc["issued_at"].strftime("%Y-%m-%d") if doc["issued_at"] else "")]
    lines = [(l["description"], _money(l["amount"], cur)) for l in doc["lines"]]
    totals = []
    if doc["discount"]:
        totals.append((t["discount"], _money(-doc["discount"], cur)))
    totals.append((t["net"], _money(doc["net"], cur)))
    totals.append((t["vat"].format(rate=doc["vat_rate_percent"]), _money(doc["vat_amount"], cur))
                  if doc["vat_included"] else (t["vat_none"], _money(0, cur)))
    totals.append((t["total"], _money(doc["total"], cur)))
    subject = f"{t['receipt']} {doc['reference']}"
    text = "\n".join([t["thanks"], ""] + [f"{a}: {b}" for a, b in rows] + [""]
                     + [f"{a}: {b}" for a, b in lines] + [""] + [f"{a}: {b}" for a, b in totals])

    def table(pairs):
        return "".join(f"<tr><th>{escape(str(a))}</th><td>{escape(str(b))}</td></tr>" for a, b in pairs)

    direction = "rtl" if lang == "ar" else "ltr"
    html = (f'<div lang="{lang}" dir="{direction}" style="text-align:{"right" if lang == "ar" else "left"}">'
            f"<h2>{escape(t['title'])} {escape(doc['reference'])}</h2><p>{escape(t['thanks'])}</p>"
            f"<table>{table(rows)}</table><table><tr><th>{escape(t['item'])}</th><th>{escape(t['amount'])}</th></tr>"
            f"{table(lines)}</table><table>{table(totals)}</table></div>")
    return subject, text, html


def _receipt_text(order: Order, invoice: Invoice) -> tuple[str, str, str]:
    """The receipt email: English then Arabic, built from the same invoice document as the API."""
    doc = invoice_document(invoice)
    subject_en, text_en, html_en = render(doc, "en")
    _subject_ar, text_ar, html_ar = render(doc, "ar")
    from apps.core import email_brand as brand

    # Brand header (logo, teal and paper colours) around both language blocks. The shell is English-direction;
    # each block keeps its own lang and dir.
    html = brand.wrap(html_en + "<hr>" + html_ar, "en", footer_html="USAM Jobs / USAM للوظائف", title=subject_en,
                      css=f"h2{{color:{brand.TEAL};}} th{{color:{brand.TEAL};}}")
    return subject_en, text_en + "\n\n" + text_ar, html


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
