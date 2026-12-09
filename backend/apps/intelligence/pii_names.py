"""
Name and address masking for the PII step (AI-11). No new dependency: regular expressions and small word lists.

This is MASKING to cut the personal data sent to an outside model. It is not a claim of legal compliance
(GDPR, Egyptian PDPL or any other law) and it will miss names and addresses that follow no pattern below.

What it masks, replacing with [NAME] or [ADDRESS]:
  names:     names the caller passes in (the user's profile), Arabic title or kinship + name tokens
             (الأستاذ, المهندس, د., أبو, أم, ابن, بنت), "اسمي" / "الاسم:" / "my name is" / "Name:" + tokens,
             and the first line of a CV when contact details follow it.
  addresses: Arabic and English street, building, flat, floor, area words + number or text, postal codes.
Job titles, company names and cities are not masked on purpose.

Call it after the e-mail and phone step (pii.redact_pii does), so the [email] and [phone] markers are present.
"""
import re

_A = "[\u0621-\u064A\u0671]"  # Arabic letters (diacritics are not part of a token)
_TOK = re.compile(r"[ \t]+(" + _A + r"+)")
_TOK0 = re.compile(r"[ \t]*(" + _A + r"+)")

# Arabic words that end a name run (function words, role words after a title, places).
_STOP_AR = frozenset("""
في من على الى إلى عن مع و او أو ثم الذي التي الذين هو هي هذا هذه ذلك لا نعم هل ما كل
مساعد مشارك زائر بكلية بجامعة بشركة لدى حاصل خريج يعمل عمل عملت أعمل اعمل مقيم مقيمة ساكن ساكنة
ظبي قير ديس رواش الأوسط الاوسط الوظيفي القيادي
أعمل اعمل أدرس أسكن أتقن أجيد أحب أعيش أحمل لدي عندي أنا
""".split())
# Words that start an Arabic header line that is a CV title or a job title, not a name.
_HEADER_AR = frozenset("""
السيرة الذاتية سيرة مهندس مهندسة مطور مطورة محاسب محاسبة مدير مديرة مصمم مصممة طبيب طبيبة معلم معلمة محلل محللة
مبرمج مبرمجة خبير خبيرة مسؤول مسؤولة موظف موظفة ملخص الخبرات الخبرة المهارات التعليم الملف الشخصي بيانات
""".split())
_STOP_EN = frozenset("""
and or but a an the i am is was from at in of to for with who which that works work working based living
""".split())
_HEADER_EN = frozenset("""
cv resume curriculum vitae profile summary objective experience education skills contact software data senior junior
engineer developer manager analyst designer officer specialist consultant accountant intern director lead assistant
administrator architect scientist coordinator executive marketing sales finance hr
""".split())
_NOT_NAME_LABEL = ("company ", "job ", "file ", "project ", "product ", "team ", "brand ", "school ", "university ",
                   "business ", "organization ", "organisation ", "department ", "course ", "skill ")
_ORDINALS = frozenset("""
الأول الاول الثاني الثالث الرابع الخامس السادس السابع الثامن التاسع العاشر الأرضي الارضي رقم
""".split())


def _ok_token(tok: str, prev: str, stop=_STOP_AR) -> bool:
    if tok in stop or len(tok) < 2:
        return False
    # A joined conjunction: "وأعمل" (and I work), "والمشروع" (and the project).
    if tok.startswith("و") and (tok[1:] in stop or tok[1:].startswith("ال")):
        return False
    # "المسؤول" after a title is a role, not a name; "عبد الرحمن" and "أبو الحسن" keep the "ال".
    if tok.startswith("ال") and prev not in ("عبد", "ابو", "أبو", "ابن", "بن"):
        return False
    return True


def _ar_run(text: str, pos: int, maxn: int, first_loose: bool = False):
    """Name tokens from pos. Returns the end offset of the accepted tokens, or None."""
    end, prev, n = None, "", 0
    while n < maxn:
        m = (_TOK0 if (n == 0 and first_loose) else _TOK).match(text, pos)
        if not m or not _ok_token(m.group(1), prev):
            break
        end, pos, prev, n = m.end(), m.end(), m.group(1), n + 1
    return end


def _sub_ar(text: str, prefix: re.Pattern, maxn: int, first_loose: bool = False, keep_prefix: bool = False) -> str:
    out, last = [], 0
    for m in prefix.finditer(text):
        if m.start() < last:
            continue
        end = _ar_run(text, m.end(), maxn, first_loose)
        if end is None:
            continue
        out.append(text[last:m.start()])
        out.append((m.group(0) + " " if keep_prefix else "") + "[NAME]")
        last = end
    out.append(text[last:])
    return "".join(out)


_TITLE = re.compile(
    r"(?<!\w)(?:ال(?:[أا]ستاذ|مهندس|دكتور|سيد|حاج)[ة]?|[أا]ستاذ[ة]?|دكتور[ة]?|د\.)")
_KIN = re.compile(r"(?<!\w)(?:ابن|بنت|[أا]بو|[أا]م)(?!\w)")  # one name token after it (shortcut: precision first)
_MYNAME = re.compile(r"(?<!\w)اسمي(?:\s+هو)?(?!\w)")
_LABEL = re.compile(r"(?<!\w)(?:الاسم|الإسم)(?:\s+الكامل)?[ \t]*[:：-]")

_EN_INTRO = re.compile(r"(?i)(?<![\w])(?:my name is|my name's|i am called|name\s*:)")
_EN_TOK = re.compile(r"[ \t]*([A-Za-z][A-Za-z'’-]*)")


def _sub_en(text: str) -> str:
    out, last = [], 0
    for m in _EN_INTRO.finditer(text):
        if m.start() < last:
            continue
        before = text[max(0, m.start() - 14):m.start()].lower()
        if before.endswith(_NOT_NAME_LABEL):
            continue
        pos, end, n = m.end(), None, 0
        while n < 4:
            t = _EN_TOK.match(text, pos)
            if not t or t.group(1).lower() in _STOP_EN:
                break
            end, pos, n = t.end(), t.end(), n + 1
        if end is None:
            continue
        out.append(text[last:m.start()])
        out.append("[NAME]")
        last = end
    out.append(text[last:])
    return "".join(out)


def _known(text: str, names) -> str:
    parts = set()
    for n in names or ():
        n = (n or "").strip()
        if len(n) >= 3:
            parts.add(n)
            parts.update(t for t in re.split(r"\s+", n) if len(t) >= 3)
    for p in sorted(parts, key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + re.escape(p) + r"(?!\w)", "[NAME]", text, flags=re.I)
    return text


def _header(text: str) -> str:
    """First non-empty line that looks like a name, when contact details follow within three lines."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if not re.search(r"\[(?:email|phone)\]|@", "\n".join(lines[i + 1:i + 4])):
            return text
        toks = s.split()
        if not 2 <= len(toks) <= 4:
            return text
        if all(re.fullmatch(_A + r"{2,}", t) for t in toks):
            ok = (not any(t in _HEADER_AR for t in toks)
                  and all(_ok_token(t, toks[j - 1] if j else "") for j, t in enumerate(toks)))
        else:
            ok = all(re.fullmatch(r"[A-Z][a-z'’-]+", t) and t.lower() not in _HEADER_EN for t in toks)
        if ok:
            lines[i] = "[NAME]"
        return "\n".join(lines)
    return text


def redact_names(text: str, known_names=()) -> str:
    out = _known(text, known_names)
    out = _sub_ar(out, _TITLE, 3)
    out = _sub_ar(out, _KIN, 1)
    out = _sub_ar(out, _MYNAME, 4, first_loose=True)
    out = _sub_ar(out, _LABEL, 4, first_loose=True, keep_prefix=True)
    out = _sub_en(out)
    return _header(out)


# ---- addresses ----
_ADDR_TOK = r"(?:\d{1,5}|" + _A + r"{2,})"
_AR_KW = (r"(?<!\w)(?:\d{1,4}\s+)?(?:شارع|ش\.|عمارة|برج|شقة|منطقة|حي|ميدان|كمبوند|مجمع|فيلا)"
          r"(?!\s+(?:الشرق|الخليج|شمال|جنوب|الوطن))"
          r"(?:\s+(?:رقم\s+)?" + _ADDR_TOK + r"){1,3}")
_AR_FLOOR = r"(?<!\w)الدور(?:\s+(?:" + "|".join(sorted(_ORDINALS)) + r"|\d{1,3}))(?:\s+" + _ADDR_TOK + r")?"
_EN_NUM_STREET = (r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][\w'’.-]*\s+){0,3}"
                  r"(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr)\b\.?")
_EN_STREET = r"\b(?:[A-Z][\w'’-]*\s+){1,3}(?:Street|Road|Avenue|Boulevard)\b"
_EN_UNIT = r"\b(?:Building|Bldg|Apartment|Apt|Flat|Floor|Suite|Villa|Unit)\.?\s*(?:No\.?\s*)?#?\d+[A-Za-z]?"
_POSTAL = (r"(?i:postal code|post code|zip code|zip|p\.?o\.? box)\s*[:#.]?\s*\d{3,6}"
           r"|(?:الرمز البريدي|الكود البريدي|ص\.\s?ب\.?|صندوق بريد)\s*[:#.]?\s*\d{3,6}")
_ADDRESS = re.compile("|".join((_AR_KW, _AR_FLOOR, _EN_NUM_STREET, _EN_STREET, _EN_UNIT, _POSTAL)))
_MERGE = re.compile(r"\[ADDRESS\](?:[ \t]*[,،\-][ \t]*\[ADDRESS\]|[ \t]+\[ADDRESS\])+")


def redact_addresses(text: str) -> str:
    out = _ADDRESS.sub("[ADDRESS]", text)
    return _MERGE.sub("[ADDRESS]", out)


def redact_names_addresses(text: str, known_names=()) -> str:
    if not text:
        return text
    return redact_addresses(redact_names(text, known_names))
