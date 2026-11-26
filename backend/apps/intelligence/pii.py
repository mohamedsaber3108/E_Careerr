"""
Small PII redaction for text sent to an outside AI model (CAR-017).

No new dependency: regular expressions for the common, high-risk items in a
CV. Covers email addresses, phone numbers (Egyptian, Gulf and international
formats, Arabic-Indic digits too) and long ID-like digit runs such as the
14-digit Egyptian national ID. Names and addresses are NOT removed: the model
needs the CV content to review it. A library such as Presidio can replace
this later (plan C-17); that is a separate decision.
"""
import re

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 8+ digits with optional +, spaces, dots, dashes or brackets between them.
_PHONE = re.compile(r"(?<![\w])\+?\(?\d[\d\s().-]{6,}\d(?![\w])")
_LONG_ID = re.compile(r"(?<!\d)\d{12,}(?!\d)")
_YEAR_RANGE = re.compile(r"(?:19|20)\d{2}\s*[-/.]\s*(?:19|20)\d{2}")


def redact_pii(text: str) -> str:
    if not text:
        return text
    out = text.translate(_ARABIC_DIGITS)
    out = _EMAIL.sub("[email]", out)
    out = _LONG_ID.sub("[id-number]", out)

    def _phone(m):
        raw = m.group(0)
        # A year range such as "2019 - 2023" is CV content, not a phone.
        if _YEAR_RANGE.fullmatch(raw.strip()):
            return raw
        digits = re.sub(r"\D", "", raw)
        return "[phone]" if len(digits) >= 8 else raw

    out = _PHONE.sub(_phone, out)
    return out
