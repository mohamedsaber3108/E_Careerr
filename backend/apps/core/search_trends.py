"""P01: search trends for the admin console, from the search events the job search already writes.

Source: apps.events EventLog rows of type `search_performed` (query, filters, results_count). No new table.
Privacy by construction: the answer holds only normalised query text and counts. It never carries a user id, an
IP address, a session or a timestamp finer than the window. A query seen fewer than MIN_COUNT times in the window
is dropped, so a rare personal search can never appear. Anything that looks like an e-mail address or a phone or
ID number is dropped before counting.

Switch `search_trends` (default OFF).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import timedelta

from django.utils import timezone

FLAG = "search_trends"
MIN_COUNT = 3
SCAN_CAP = 50000  # newest events looked at per window; keeps the page fast on a busy site
LIST_LIMIT = 25
DAYS_CHOICES = (7, 30)

_TASHKEEL = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"
_ALEF = re.compile(r"[\u0622\u0623\u0625\u0671]")
_ARABIC = re.compile(r"[\u0600-\u06FF]")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?:\d[\s-]?){7,}")  # e-mail, or seven or more digits

EGYPT = ("egypt", "مصر", "cairo", "القاهرة", "giza", "الجيزة", "alexandria", "الاسكندريه", "الاسكندرية", "mansoura",
         "المنصورة", "tanta", "طنطا", "assiut", "اسيوط", "new cairo", "6th of october", "اكتوبر", "maadi", "المعادي")
GULF = ("saudi", "السعودية", "riyadh", "الرياض", "jeddah", "جدة", "dammam", "الدمام", "uae", "الامارات", "dubai", "دبي",
        "abu dhabi", "ابوظبي", "sharjah", "الشارقة", "kuwait", "الكويت", "qatar", "قطر", "doha", "الدوحة", "bahrain",
        "البحرين", "oman", "عمان", "muscat", "مسقط")
REGIONS = ("egypt", "gulf", "other", "unknown")
LANGUAGES = ("ar", "en")


def normalise(text: str) -> str:
    """Lower case, trimmed, one space between words, Arabic marks and letter variants folded, digits as 0-9."""
    t = str(text or "").translate(_DIGITS).replace(_TATWEEL, "")
    t = _TASHKEEL.sub("", t)
    t = _ALEF.sub("\u0627", t).replace("\u0649", "\u064A")  # alef variants -> alef, alef maqsura -> yaa
    return " ".join(t.lower().split())


def language_of(query: str) -> str:
    return "ar" if _ARABIC.search(query) else "en"


def _has(text: str, words) -> bool:
    """A place name counts only as a whole word, so "oman" is not found inside "woman"."""
    return any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", text) for w in words)


def region_of(query: str, location: str = "") -> str:
    """Where the searcher is looking: the location filter first, else a place named in the query, else unknown."""
    for text in (normalise(location), query):
        if not text:
            continue
        if _has(text, EGYPT):
            return "egypt"
        if _has(text, GULF):
            return "gulf"
        if text is not query and text:
            return "other"  # a location filter that is neither Egyptian nor Gulf
    return "unknown"


def _is_clean(q: str) -> bool:
    return 2 <= len(q) <= 100 and not _PERSONAL.search(q)


def _scan(since, until):
    from apps.events.models import EventLog

    qs = (EventLog.objects.filter(event_type="search_performed", created_at__gte=since, created_at__lt=until)
          .order_by("-created_at").values_list("data", flat=True)[:SCAN_CAP])
    for data in qs:
        if not isinstance(data, dict):
            continue
        q = normalise(data.get("query"))
        if not _is_clean(q):
            continue
        filters = data.get("filters") if isinstance(data.get("filters"), dict) else {}
        loc = str(filters.get("location") or filters.get("location_in") or "")
        results = data.get("results_count")
        yield q, region_of(q, loc), language_of(q), (results == 0)


def _window(days: int, region: str, language: str, start, end):
    total: Counter = Counter()
    zero: Counter = Counter()
    for q, reg, lang, is_zero in _scan(start, end):
        if (region and reg != region) or (language and lang != language):
            continue
        total[q] += 1
        if is_zero:
            zero[q] += 1
    return total, zero


def compute(days: int = 7, region: str = "", language: str = "") -> dict:
    """Top, zero-result and rising queries for the last `days` days, against the `days` before them."""
    if days not in DAYS_CHOICES:
        days = 7
    now = timezone.now()
    cur_total, cur_zero = _window(days, region, language, now - timedelta(days=days), now)
    prev_total, _ = _window(days, region, language, now - timedelta(days=2 * days), now - timedelta(days=days))

    top = [{"query": q, "count": n, "zero_results": cur_zero.get(q, 0)}
           for q, n in cur_total.most_common() if n >= MIN_COUNT][:LIST_LIMIT]
    zero = [{"query": q, "count": n} for q, n in cur_zero.most_common() if n >= MIN_COUNT][:LIST_LIMIT]
    rising = []
    for q, n in cur_total.items():
        if n < MIN_COUNT:
            continue
        before = prev_total.get(q, 0)
        # An earlier count below the threshold is shown as "new", never as a small exact number.
        before_shown = before if before >= MIN_COUNT else 0
        change = None if before_shown == 0 else round(100 * (n - before_shown) / before_shown)
        if before_shown == 0 or n > before_shown:
            rising.append({"query": q, "count": n, "previous": before_shown, "change_pct": change, "is_new": before_shown == 0})
    rising.sort(key=lambda r: (not r["is_new"], -(r["change_pct"] or 0), -r["count"]))
    return {
        "days": days, "region": region or "all", "language": language or "all", "min_count": MIN_COUNT,
        "searches": sum(cur_total.values()), "top": top, "zero_results": zero, "rising": rising[:LIST_LIMIT],
    }
