"""
Name and address masking for the PII step (AI-11). No new dependency: regular expressions and small word lists.

This is MASKING to cut the personal data sent to an outside model. It is not a claim of legal compliance
(GDPR, Egyptian PDPL or any other law) and it will miss names and addresses that follow no pattern below.

What it masks, replacing with [NAME] or [ADDRESS]:
  names:     names the caller passes in (the user's profile: gateway/redaction.py looks them up), Arabic title or
             kinship + name tokens (الأستاذ, المهندس, د., أبو, أم, ابن, بنت), "اسمي" / "الاسم:" / "my name is" /
             "Name:" + tokens, and the first line of a CV when contact details follow it.
  addresses: Arabic and English street, building, flat, floor, area words + number or text, postal codes.
Job titles, company names and cities are not masked on purpose.

Arabic diacritics and tatweel inside a word do not stop a match; the text outside a masked span is returned as it
was written. Call it after the e-mail and phone step (pii.redact_pii does), so the [email] and [phone] markers exist.

Known limits (shortcut: word lists and cues, no model; upgrade to Presidio or a name model if the measured gaps matter):
  - A bare name with no cue and not in known_names is not masked.
  - Kinship words take up to 3 name tokens (بنت takes 4), a longer name leaks its tail. A family name that starts
    with "ال" after a first name is not taken as a name token.
  - English honorifics (Dr, Mr, Mrs, Ms, Eng, Prof...) mask 1 to 3 capitalised tokens after them. The honorific
    and the name must be capitalised the usual way ("DR. HANA" and "dr hana" are not masked), the name must be on
    the same line, and a capitalised job, place or CV word ends the run (see _EN_NOT_NAME, _HEADER_EN).
  - منطقة / حي / ميدان / مجمع need a number or a following word that is not a common noun, so an unusual common
    noun after them (a "منطقة" + a work phrase) can still be masked, and an address given with a common noun can leak.
  - Precision and recall in tests/test_ai11_arabic_pii.py are SELF-MEASURED on lines the author wrote, not on real CVs.
"""
import re

# Arabic letters, and the marks that may sit on them (harakat, superscript alef, tatweel).
_L = "\u0621-\u064A\u0671"
_M = "\u064B-\u065F\u0670\u0640"
_A = f"[{_L}]"
_MARKS = f"[{_M}]*"
_AM = f"(?:{_A}{_MARKS})"  # one letter with its marks
_STRIP = re.compile(f"[{_M}]")


def _plain(s: str) -> str:
    return _STRIP.sub("", s)


def _k(pattern: str) -> str:
    """Make a pattern with Arabic literals tolerant of diacritics and tatweel: add the mark class after each letter."""
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            out.append(pattern[i:i + 2])
            i += 2
            continue
        if c == "[":
            j = pattern.index("]", i)
            atom = pattern[i:j + 1]
            i = j + 1
            arabic = any("\u0600" <= ch <= "\u06FF" for ch in atom)
        else:
            atom, i = c, i + 1
            arabic = "\u0600" <= c <= "\u06FF"
        out.append(atom)
        if arabic:
            while i < len(pattern) and pattern[i] in "?*+":
                out.append(pattern[i])
                i += 1
            out.append(_MARKS)
    return "".join(out)


_TOK = re.compile(r"[ \t]+(" + _AM + "+)")
_TOK0 = re.compile(r"[ \t]*(" + _AM + "+)")

# Arabic words that end a name run (function words, role words after a title, verbs, places).
_STOP_AR = frozenset("""
في من على الى إلى عن مع و او أو ثم الذي التي الذين هو هي هذا هذه ذلك لا نعم هل ما كل لم لن قد
مساعد مشارك زائر بكلية بجامعة بشركة لدى حاصل خريج يعمل عمل عملت أعمل اعمل مقيم مقيمة ساكن ساكنة
ظبي قير ديس رواش الأوسط الاوسط الوظيفي القيادي
أدرس أسكن أتقن أجيد أحب أعيش أحمل لدي عندي أنا
تقدمت تقدم قال قالت كان كانت حضر حضرت يشرف تخرج تخرجت التحق التحقت حصل حصلت تعمل يدرس تدرس يسكن تسكن يقيم تقيم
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
_ORDINALS = ("الأول", "الاول", "الثاني", "الثالث", "الرابع", "الخامس", "السادس", "السابع", "الثامن", "التاسع",
             "العاشر", "الأرضي", "الارضي", "رقم")


def _ok_token(tok: str, prev: str, stop=_STOP_AR) -> bool:
    tok, prev = _plain(tok), _plain(prev)
    if tok in stop or len(tok) < 2:
        return False
    # A joined conjunction: "وأعمل" (and I work), "والمشروع" (and the project).
    if tok.startswith("و") and (tok[1:] in stop or tok[1:].startswith("ال")):
        return False
    # "المسؤول" after a title is a role, not a name; "عبد الرحمن" and "أبو الحسن" keep the "ال".
    if tok.startswith("ال") and prev not in ("عبد", "ابو", "أبو", "ابن", "بن"):
        return False
    return True


def _ar_run(text: str, pos: int, maxn: int, first_loose: bool = False, stop=_STOP_AR):
    """Name tokens from pos. Returns the end offset of the accepted tokens, or None."""
    end, prev, n = None, "", 0
    while n < maxn:
        m = (_TOK0 if (n == 0 and first_loose) else _TOK).match(text, pos)
        if not m or not _ok_token(m.group(1), prev, stop):
            break
        end, pos, prev, n = m.end(), m.end(), m.group(1), n + 1
    return end


def _sub_ar(text: str, prefix: re.Pattern, maxn: int, first_loose: bool = False, keep_prefix: bool = False,
            stop=_STOP_AR) -> str:
    out, last = [], 0
    for m in prefix.finditer(text):
        if m.start() < last:
            continue
        end = _ar_run(text, m.end(), maxn, first_loose, stop)
        if end is None:
            continue
        out.append(text[last:m.start()])
        out.append((m.group(0) + " " if keep_prefix else "") + "[NAME]")
        last = end
    out.append(text[last:])
    return "".join(out)


_TITLE = re.compile(_k(r"(?<!\w)(?:ال(?:[أا]ستاذ|مهندس|دكتور|سيد|حاج)[ة]?|[أا]ستاذ[ة]?|دكتور[ة]?|د\.)"))
_KIN = re.compile(_k(r"(?<!\w)(?:ابن|[أا]بو)(?!\w)"))  # up to 3 name tokens after it
# "بنت" starts a full lineage ("بنت <father> <grandfather> <family> ..."), so it takes one token more.
_BINT = re.compile(_k(r"(?<!\w)بنت(?!\w)"))
# English honorific + a first name: "Dr. Hana", "Eng. Omar Khaled". Case-sensitive: the name is capitalised.
_EN_HONOR = re.compile(r"(?<![\w])(?:Dr|Mr|Mrs|Ms|Miss|Eng|Engr|Prof|Professor|Sir|Madam)\b\.?")
# A name token: capital letter, then letters of any script, joined by ' ’ or - (Al-Rashid, McDonald, O'Brien, José).
# "Dr.Hana" too; a newline ends the run; two capitals in a row (SQL, AWS, CEO, PhD-style acronyms) are not a name.
_EN_NAME_TOK = re.compile(r"[ \t]*(?![A-Z]{2})([A-Z][^\W\d_]*(?:['’-][^\W\d_]+)*)")
# Capitalised words that follow a name in ordinary text, and the words that follow "Eng" meaning English.
_EN_NOT_NAME = frozenset("""
thanks thank please regards hello hi email phone tel mobile contact call today tomorrow yesterday monday tuesday
wednesday thursday friday saturday sunday literature language level course class degree office development
hospital clinic laboratory laboratories university college school company word excel powerpoint outlook access phd
""".split())
# أم is also the word "or": it is kinship only when a likely name follows (one token, no "ال", no common word).
_UMM = re.compile(_k(r"(?<!\w)[أا]م(?!\w)"))
_MYNAME = re.compile(_k(r"(?<!\w)اسمي(?:\s+هو)?(?!\w)"))
_LABEL = re.compile(_k(r"(?<!\w)(?:الاسم|الإسم)(?:\s+الكامل)?") + r"[ \t]*[:：-]")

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


def _sub_en_honorific(text: str) -> str:
    """Mask 1 to 3 capitalised name tokens after an English honorific. Job and CV words end the run."""
    out, last = [], 0
    for m in _EN_HONOR.finditer(text):
        if m.start() < last:
            continue
        pos, end, n = m.end(), None, 0
        while n < 3:
            t = _EN_NAME_TOK.match(text, pos)
            word = t.group(1).lower() if t else ""
            if not t or word in _STOP_EN or word in _HEADER_EN or word in _EN_NOT_NAME:
                break
            end, pos, n = t.end(), t.end(), n + 1
        if end is None:
            continue
        out.append(text[last:m.end()])
        out.append(" [NAME]")
        last = end
    out.append(text[last:])
    return "".join(out)


def _tolerant_literal(s: str) -> str:
    return "".join(re.escape(c) + (_MARKS if re.fullmatch(_A, c) else "") for c in s)


def _known(text: str, names) -> str:
    """Mask the caller's own names wherever they appear. Full name: any case. Single tokens: exact case, 3+ letters."""
    full, single = set(), set()
    for n in names or ():
        n = _plain((n or "").strip())
        if len(n) < 3:
            continue
        full.add(n)
        single.update(t for t in re.split(r"\s+", n) if len(t) >= 3)
    for p in sorted(full, key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + r"\s+".join(_tolerant_literal(t) for t in p.split()) + r"(?!\w)", "[NAME]", text,
                      flags=re.I)
    for p in sorted(single, key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + _tolerant_literal(p) + r"(?!\w)", "[NAME]", text)
    return text


def _header(text: str) -> str:
    """First non-empty line that looks like a name, when contact details follow within eight lines."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if not re.search(r"\[(?:email|phone)\]|@", "\n".join(lines[i + 1:i + 9])):
            return text
        toks = s.split()
        if not 2 <= len(toks) <= 5:
            return text
        if all(re.fullmatch(_AM + "{2,}", t) for t in toks):
            ok = (not any(_plain(t) in _HEADER_AR for t in toks)
                  and all(_ok_token(t, toks[j - 1] if j else "") for j, t in enumerate(toks)))
        else:
            ok = all(re.fullmatch(r"[A-Z][a-z'’-]+", t) and t.lower() not in _HEADER_EN for t in toks)
        if ok:
            lines[i] = "[NAME]"
        return "\n".join(lines)
    return text


def redact_names(text: str, known_names=(), cues: bool = True) -> str:
    """cues=False masks only known_names (used for system prompts, where "اسمي راشد" is the assistant, not a user)."""
    out = _known(text, known_names)
    if not cues:
        return out
    out = _sub_ar(out, _TITLE, 3)
    out = _sub_ar(out, _KIN, 3)
    out = _sub_ar(out, _BINT, 4)
    out = _sub_ar(out, _UMM, 1, stop=_STOP_AR)
    out = _sub_ar(out, _MYNAME, 4, first_loose=True)
    out = _sub_ar(out, _LABEL, 4, first_loose=True, keep_prefix=True)
    out = _sub_en(out)
    out = _sub_en_honorific(out)
    return _header(out)


# ---- addresses ----
_ADDR_TOK = r"(?:\d{1,5}|" + _AM + r"{2,})"
_STRONG = _k(r"(?:شارع|ش\.|عمارة|برج|شقة|فيلا)")
# منطقة / حي / ميدان / مجمع: a number, or a word that is not a common noun or a function word.
_WEAK = _k(r"(?:منطقة|حي|ميدان|مجمع|كمبوند)")
_GENERIC = _k("الشرق|الخليج|شمال|جنوب|الوطن|العمل|الرئيسية|الرئيسي|الوظيفة|الوظيفي|المشروع|المبيعات|التسويق|الخدمة|"
              "الخدمات|الإنتاج|الانتاج|الأعمال|الاعمال|التشغيل|الصيانة|العملاء|الجغرافية|المسؤولية|عمل|مبيعات|"
              "في|من|على|عن|مع|و|أو|هو|هي|هذا|هذه|ما|كل|التي|الذي")
_NO = _k("رقم")
_AR_STRONG = r"(?<!\w)(?:\d{1,4}\s+)?" + _STRONG + r"(?:\s+(?:" + _NO + r"\s+)?" + _ADDR_TOK + r"){1,3}"
_AR_WEAK = (r"(?<!\w)" + _WEAK + r"(?!\w)(?!\s+(?:" + _GENERIC + r")(?!\w))"
            r"(?:\s+(?:" + _NO + r"\s+)?" + _ADDR_TOK + r"){1,3}")
_AR_FLOOR = (_k(r"(?<!\w)الدور") + r"(?:\s+(?:" + _k("|".join(_ORDINALS)) + r"|\d{1,3}))(?:\s+" + _ADDR_TOK + r")?")
_EN_NUM_STREET = (r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][\w'’.-]*\s+){0,3}"
                  r"(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr)\b\.?")
_EN_STREET = r"\b(?:[A-Z][\w'’-]*\s+){1,3}(?:Street|Road|Avenue|Boulevard)\b"
_EN_UNIT = r"\b(?:Building|Bldg|Apartment|Apt|Flat|Floor|Suite|Villa|Unit)\.?\s*(?:No\.?\s*)?#?\d+[A-Za-z]?"
_POSTAL_AR = r"(?:الرمز البريدي|الكود البريدي|ص\.\s?ب\.?|صندوق بريد)\s*[:#.]?\s*\d{3,6}"
_POSTAL_EN = r"(?i:postal code|post code|zip code|zip|p\.?o\.? box)\s*[:#.]?\s*\d{3,6}"
_ADDRESS = re.compile("|".join((_AR_STRONG, _AR_WEAK, _AR_FLOOR, _EN_NUM_STREET, _EN_STREET, _EN_UNIT,
                                _k(_POSTAL_AR), _POSTAL_EN)))
_MERGE = re.compile(r"\[ADDRESS\](?:[ \t]*[,،\-][ \t]*\[ADDRESS\]|[ \t]+\[ADDRESS\])+")


def redact_addresses(text: str) -> str:
    out = _ADDRESS.sub("[ADDRESS]", text)
    return _MERGE.sub("[ADDRESS]", out)


def redact_names_addresses(text: str, known_names=(), name_cues: bool = True) -> str:
    if not text:
        return text
    return redact_addresses(redact_names(text, known_names, cues=name_cues))


def cue_name_count(text: str) -> int:
    """How many names the cue rules (not the caller's own names) would mask in this text."""
    return redact_names(text, (), cues=True).count("[NAME]") - text.count("[NAME]")
