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
# 8+ digits with optional +, spaces/tabs (never newlines), dots, dashes or
# brackets between them. _phone() then rejects dates, IPs, salaries, lists.
_PHONE = re.compile(r"(?<![\w])\+?\(?\d[\d \t().-]{6,}\d(?![\w])")
_LONG_ID = re.compile(r"(?<![\d+])\d{12,}(?!\d)")


def redact_pii(text: str) -> str:
    if not text:
        return text
    out = text.translate(_ARABIC_DIGITS)
    out = _EMAIL.sub("[email]", out)
    out = _LONG_ID.sub("[id-number]", out)

    def _phone(m):
        raw = m.group(0)
        stripped = raw.strip()
        groups = re.findall(r"\d+", stripped)
        digits = "".join(groups)
        if len(digits) < 8:
            return raw
        def _year(g):
            return len(g) == 4 and g[:2] in ("19", "20")

        # Years and year-month dates are CV content: "2019 - 2023",
        # "2023-01-15", "2019-01 - 2023-05", "03-2019 - 05-2023".
        # Never for a leading + (+2010 12 34 56 78), and only 2-3 groups, or
        # 4 groups holding two years, so a phone like "2010 12 34 56 78" or
        # "2010 12 34 56" is not kept as a date.
        years = sum(1 for g in groups if _year(g))
        if (not stripped.startswith("+") and years
                and all(_year(g) or len(g) <= 2 for g in groups)
                and (len(groups) <= 3 or (len(groups) == 4 and years >= 2))):
            return raw
        # Dates such as "01 02 2023" or "1-2-2023".
        if (len(groups) == 3 and len(groups[0]) <= 2 and len(groups[1]) <= 2
                and len(groups[2]) == 4 and groups[2][:2] in ("19", "20")):
            return raw
        phone_start = stripped.startswith(("+", "0", "("))
        # Dotted forms: phones look like 050.123.4567; dates (01.02.2023),
        # IP addresses and number lists have short groups or no leading 0/+.
        if "." in stripped and (not phone_start or any(len(g) < 3 for g in groups)):
            return raw
        # A single run of 9-11 digits is a phone even without 0 or + (1001234567).
        if len(groups) == 1 and 9 <= len(groups[0]) <= 11:
            return "[phone]"
        # Space-separated big numbers without 0/+ are amounts (15000 20000).
        if not phone_start and len(groups) > 1 and all(len(g) >= 5 for g in groups):
            return raw
        return "[phone]"

    out = _PHONE.sub(_phone, out)
    return out
