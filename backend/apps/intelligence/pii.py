"""
Small PII redaction for text sent to an outside AI model (CAR-017).

No new dependency: regular expressions for the common, high-risk items in a
CV. Covers email addresses, phone numbers (Egyptian, Gulf and international
formats, Arabic-Indic digits too) and long ID-like digit runs such as the
14-digit Egyptian national ID. Names and addresses are removed only when
redact_pii(names_addresses=True) is used (AI-11, pii_names.py; the no-PII mode
of the AI gateway). That is masking, not a claim of legal compliance. A
library such as Presidio can replace this later (plan C-17); that is a
separate decision.
"""
import re

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 8+ digits with optional +, spaces/tabs (never newlines), dots, dashes or
# brackets between them. _phone() then rejects dates, IPs, salaries, lists.
_PHONE = re.compile(r"(?<![\w])\+?\(?\d[\d \t().-]{6,}\d(?![\w])")
_LONG_ID = re.compile(r"(?<![\d+])\d{12,}(?!\d)")


def _year(g):
    return len(g) == 4 and g[:2] in ("19", "20")


def _is_phone(raw: str) -> bool:
    """True when a _PHONE match is a phone number, not a date, IP, amount or list."""
    stripped = raw.strip()
    groups = re.findall(r"\d+", stripped)
    digits = "".join(groups)
    if len(digits) < 8:
        return False
    # Years and year-month dates are CV content: "2019 - 2023",
    # "2023-01-15", "2019-01 - 2023-05", "03-2019 - 05-2023".
    # Never for a leading + (+2010 12 34 56 78), and only 2-3 groups, or
    # 4 groups holding two years, so a phone like "2010 12 34 56 78" or
    # "2010 12 34 56" is not kept as a date.
    years = sum(1 for g in groups if _year(g))
    if (not stripped.startswith("+") and years
            and all(_year(g) or len(g) <= 2 for g in groups)
            and (len(groups) <= 3 or (len(groups) == 4 and years >= 2))):
        return False
    # Dates such as "01 02 2023" or "1-2-2023".
    if (len(groups) == 3 and len(groups[0]) <= 2 and len(groups[1]) <= 2
            and len(groups[2]) == 4 and groups[2][:2] in ("19", "20")):
        return False
    phone_start = stripped.startswith(("+", "0", "("))
    # Dotted forms: phones look like 050.123.4567; dates (01.02.2023),
    # IP addresses and number lists have short groups or no leading 0/+.
    if "." in stripped and (not phone_start or any(len(g) < 3 for g in groups)):
        return False
    # A single run of 9-11 digits is a phone even without 0 or + (1001234567).
    if len(groups) == 1 and 9 <= len(groups[0]) <= 11:
        return True
    # Space-separated big numbers without 0/+ are amounts (15000 20000).
    if not phone_start and len(groups) > 1 and all(len(g) >= 5 for g in groups):
        return False
    return True


def redact_pii(text: str, *, names_addresses: bool = False, known_names=(), name_cues: bool = True) -> str:
    """names_addresses=True also masks names and addresses ([NAME], [ADDRESS]); see pii_names.py (AI-11).

    Off by default, so existing callers keep their behaviour. The no-PII mode of the AI gateway turns it on.
    known_names: names from the user's profile, masked wherever they appear.
    name_cues=False: mask only known_names, not names found by cues (for system prompts).
    """
    if not text:
        return text
    out = text.translate(_ARABIC_DIGITS)
    out = _EMAIL.sub("[email]", out)
    out = _LONG_ID.sub("[id-number]", out)
    out = _PHONE.sub(lambda m: "[phone]" if _is_phone(m.group(0)) else m.group(0), out)
    if names_addresses:
        from .pii_names import redact_names_addresses

        out = redact_names_addresses(out, known_names, name_cues)
    return out


def extract_contacts(text: str) -> dict:
    """First e-mail and phone in the text, found locally (P1).

    CV parsing sends redacted text to the model, so the contact fields the
    parser needs are taken from the original text here, never by the model.
    """
    result = {"email": None, "phone": None}
    if not text:
        return result
    plain = text.translate(_ARABIC_DIGITS)
    m = _EMAIL.search(plain)
    if m:
        result["email"] = m.group(0)
    # Same order as redact_pii: e-mails and long ID runs go first, so a
    # national ID is never returned as the phone number.
    rest = _LONG_ID.sub(" ", _EMAIL.sub(" ", plain))
    for m in _PHONE.finditer(rest):
        # An ID-like run (e.g. a spaced 14-digit national ID
        # "2980 1011 2345 67") is never a phone to store: 14+ digits, or 12+
        # digits without a leading + or 00 (an international phone such as
        # +20 100 123 4567 has 12). When the CV has no phone the field stays
        # None: the model never saw one either.
        raw = m.group(0).strip()
        n = len(re.sub(r"\D", "", raw))
        if n >= 14 or (n >= 12 and not raw.startswith(("+", "00"))):
            continue
        if _is_phone(m.group(0)):
            result["phone"] = m.group(0).strip()
            break
    return result
