"""The ONE source of the 12 most visible finance labels: key -> (English, Arabic).

Modern Standard Arabic as used in Egyptian business documents. Both sides must use these exact strings:
- backend: django.po msgid = the English text, msgstr = the Arabic text (also used by invoices.py);
- frontend: frontend/src/i18n/{en,ar}.json under "financeLabels" (and employerBilling invoice headings).
test_finance_labels.py fails when either side drifts. Change a label here first, then in the .po and the json files.

The VAT rate is editable in the admin pricing settings, so the rate is never part of a label:
show it as f"{FINANCE_LABELS['vat'][1]} {rate}٪" (for example: ضريبة القيمة المضافة ١٤٪ when the rate is 14).
"""

FINANCE_LABELS: dict[str, tuple[str, str]] = {
    "subtotal": ("Subtotal", "المجموع الفرعي"),
    "vat": ("VAT", "ضريبة القيمة المضافة"),
    "total_incl_vat": ("Total incl. VAT", "الإجمالي شامل ضريبة القيمة المضافة"),
    "invoice": ("Invoice", "فاتورة"),
    "receipt": ("Receipt", "إيصال"),
    "refund": ("Refund", "استرداد"),
    "credit_note": ("Credit note", "إشعار دائن"),
    "order_reference": ("Order reference", "رقم الطلب"),
    "payment_method": ("Payment method", "وسيلة الدفع"),
    "billing_period": ("Billing period", "فترة الفوترة"),
    "renewal_date": ("Renewal date", "تاريخ التجديد"),
    "amount_due": ("Amount due", "المبلغ المستحق"),
}
