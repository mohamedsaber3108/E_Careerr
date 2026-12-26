"""
Normalizes job data from different sources to standard format.
"""
from typing import Dict, Optional
from datetime import datetime, timedelta
import re


def normalize_employment_type(raw_type: str) -> Optional[str]:
    """Normalize employment type to our choices"""
    if not raw_type:
        return None
    
    raw_type = raw_type.lower()
    
    if 'full' in raw_type or 'fulltime' in raw_type:
        return 'full_time'
    elif 'part' in raw_type or 'parttime' in raw_type:
        return 'part_time'
    elif 'contract' in raw_type:
        return 'contract'
    elif 'intern' in raw_type:
        return 'internship'
    elif 'freelance' in raw_type:
        return 'freelance'
    
    return None


def normalize_experience_level(raw_level: str) -> Optional[str]:
    """Normalize experience level to our choices"""
    if not raw_level:
        return None
    
    raw_level = raw_level.lower()
    
    if 'student' in raw_level or 'graduate' in raw_level:
        return 'student'
    elif 'entry' in raw_level or 'junior' in raw_level or '0-2' in raw_level:
        return 'entry'
    elif 'mid' in raw_level or '2-5' in raw_level or '3-5' in raw_level:
        return 'mid'
    elif 'senior' in raw_level or '5+' in raw_level or 'lead' in raw_level:
        return 'senior'
    elif 'director' in raw_level or 'head' in raw_level:
        return 'director'
    elif 'c-level' in raw_level or 'cto' in raw_level or 'ceo' in raw_level:
        return 'c_level'
    
    return None


def normalize_remote_type(raw_remote: str) -> Optional[str]:
    """Normalize remote type to our choices"""
    if not raw_remote:
        return None
    
    raw_remote = raw_remote.lower()
    
    if 'remote' in raw_remote:
        return 'remote'
    elif 'hybrid' in raw_remote:
        return 'hybrid'
    elif 'onsite' in raw_remote or 'office' in raw_remote:
        return 'onsite'
    
    return None


_NOT_REMOTE = re.compile(r"(?<!\w)(?:not|non|no)[ -]remote(?!\w)")
_REMOTE = re.compile(r"(?<!\w)(?:remote|work from home|wfh|عن بعد|عن بُعد)(?!\w)")
_HYBRID = re.compile(r"(?<!\w)(?:hybrid|هجين)(?!\w)")


def infer_work_arrangement(raw_remote: str, title: str = "", location: str = "") -> Optional[str]:
    """What the source says first, then the title and the location. None when nobody says: never guess "onsite"."""
    stated = normalize_remote_type(raw_remote)
    if stated:
        return stated
    text = f"{title or ''} | {location or ''}".lower()
    if _HYBRID.search(text):
        return "hybrid"
    if _REMOTE.search(text) and not _NOT_REMOTE.search(text):
        return "remote"
    return None


def normalize_location(raw_location: str) -> str:
    """Normalize location string"""
    if not raw_location:
        return ''
    
    # Remove country if it's Egypt (implied)
    location = raw_location.replace(', Egypt', '').replace(',Egypt', '')
    
    # Normalize common city names
    location = location.replace('Cairo, Cairo', 'Cairo')
    
    return location.strip()


def parse_salary(salary_str: str) -> tuple:
    """
    Parse salary string to (min, max, currency).
    Examples:
    - "$50,000 - $70,000" → (50000, 70000, "USD")
    - "EGP 10,000" → (10000, 10000, "EGP")
    - "50,000 - 70,000" (no currency marker) → (50000, 70000, None) — never
      invents a currency when the source string gives no signal at all.
    """
    if not salary_str:
        return None, None, None

    # Detect currency — None (unknown) unless an explicit marker is present.
    # Never default to USD/EGP/any currency just because none was mentioned.
    currency = None
    if '$' in salary_str or 'USD' in salary_str:
        currency = 'USD'
    elif 'EGP' in salary_str or 'LE' in salary_str:
        currency = 'EGP'
    elif 'AED' in salary_str:
        currency = 'AED'
    elif 'SAR' in salary_str:
        currency = 'SAR'
    elif '£' in salary_str or 'GBP' in salary_str:
        currency = 'GBP'
    elif '€' in salary_str or 'EUR' in salary_str:
        currency = 'EUR'
    
    # Extract numbers. Handle BOTH comma-grouped ("120,000") and plain
    # ("120000") amounts. The prior pattern (\d{1,3}(?:,\d{3})*) split a plain
    # 6-digit number like 120000 into 120 + 000, badly corrupting salaries.
    # Match a full comma-grouped number OR a run of >=2 bare digits.
    tokens = re.findall(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{2,}(?:\.\d+)?', salary_str)
    numbers = [int(float(n.replace(',', ''))) for n in tokens]
    # Drop obviously-not-salary small values that slipped through (e.g. a stray
    # "40" from "40 hours"); keep anything >= 1000 OR the only number present.
    salaries = [n for n in numbers if n >= 1000] or numbers

    if len(salaries) >= 2:
        return min(salaries), max(salaries), currency
    elif len(salaries) == 1:
        return salaries[0], salaries[0], currency

    return None, None, currency


_KNOWN_CURRENCY_CODES = {
    "USD", "EGP", "AED", "SAR", "GBP", "EUR", "JOD", "QAR", "KWD", "BHD",
    "OMR", "LBP", "TRY",
}

# Free-text/symbol -> confirmed ISO-ish code, for raw currency strings a
# connector gives us that aren't already a bare 3-letter code (e.g. "LE" is
# the common colloquial abbreviation for Egyptian Pound, "$" for US Dollar).
_CURRENCY_TEXT_MAP = {
    "le": "EGP", "l.e": "EGP", "l.e.": "EGP", "egp": "EGP",
    "$": "USD", "usd": "USD", "us$": "USD",
    "£": "GBP", "gbp": "GBP",
    "€": "EUR", "eur": "EUR",
    "aed": "AED", "sar": "SAR", "jod": "JOD", "qar": "QAR",
    "kwd": "KWD", "bhd": "BHD", "omr": "OMR",
}


def resolve_salary_currency(raw_value) -> tuple:
    """Resolve a connector/employer-supplied currency value into
    (normalized_code_or_None, raw_text).

    Directive-mandated: NEVER invents a currency. If `raw_value` is blank/
    None, returns (None, "") — the caller must leave the Job's
    `salary_currency` NULL rather than defaulting to USD/EGP/anything else.
    If `raw_value` is a recognizable code or common text/symbol, it's
    normalized; otherwise the normalized slot stays None but the raw text is
    preserved verbatim in `salary_currency_raw` so no information is lost.
    """
    if raw_value is None:
        return None, ""
    raw_text = str(raw_value).strip()
    if not raw_text:
        return None, ""

    upper = raw_text.upper()
    if upper in _KNOWN_CURRENCY_CODES:
        return upper, raw_text

    mapped = _CURRENCY_TEXT_MAP.get(raw_text.lower())
    if mapped:
        return mapped, raw_text

    # Unrecognized text (e.g. a stray free-text fragment) — preserve raw,
    # don't guess a normalized code.
    return None, raw_text


def calculate_expiry_date(posted_date: Optional[datetime], default_days: int = 90) -> datetime:
    """Calculate when job should expire"""
    if posted_date:
        base_date = posted_date
    else:
        base_date = datetime.now()
    
    return base_date + timedelta(days=default_days)


def build_provenance(
    job_data: Dict,
    *,
    source: str,
    method: str = "ats_api",
    confidence: float = 1.0,
) -> Dict[str, Dict]:
    """Build per-field provenance for extracted job data (Section 14).

    Returns a mapping of field name -> {value, source, method, confidence}
    for the fields we ingest. This records lineage WITHOUT destroying the raw
    payload (which stays in Job.raw_data). Structured ATS-API fields get
    confidence 1.0 by default; callers may override for AI/heuristic fields.

    Args:
        job_data: the raw/normalized job dict from a connector.
        source: the origin, e.g. the source slug or ATS platform.
        method: extraction method, e.g. "ats_api", "ai_extraction", "heuristic".
        confidence: 0.0-1.0 confidence for these fields.
    """
    tracked_fields = (
        "title",
        "location",
        "employment_type",
        "experience_level",
        "salary_min",
        "salary_max",
        "salary_currency",
        "direct_apply_url",
        "ats_platform",
        "ats_job_id",
    )
    provenance: Dict[str, Dict] = {}
    for field in tracked_fields:
        if field in job_data and job_data[field] not in (None, ""):
            provenance[field] = {
                "value": job_data[field],
                "source": source,
                "method": method,
                "confidence": round(float(confidence), 3),
            }
    return provenance


# ── Phase A normalization upgrades (Section 8) ────────────────────────────────

_SENIORITY_RULES = tuple((re.compile(rf"(?<!\w)(?:{words})(?!\w)"), level) for words, level in (
    # Whole words, most senior first. Substrings read "director" and "coordinator" as executives (cto, coo)
    # and "international" as an internship.
    (r"chief|cto|ceo|cfo|coo|vp|vice president|c-level|رئيس تنفيذي", "executive"),
    (r"head of|director|principal|مدير عام", "director"),
    (r"staff|lead|leader|manager|sr\.?|senior|supervisor|مدير|مشرف|قائد|أول", "senior"),
    (r"mid|mid-level|intermediate|ii|level 2", "mid"),
    (r"junior|jr\.?|entry|entry-level|associate|graduate|trainee|intern|internship|متدرب|متدربة|حديث التخرج",
     "entry"),
))


def normalize_seniority(title: str, raw_level: str = "") -> tuple[Optional[str], float]:
    """Infer a canonical seniority from title + any raw level.

    Returns (seniority, confidence). Deterministic keyword rules; confidence
    reflects how the value was obtained (explicit raw level > title inference).
    """
    if raw_level:
        mapped = normalize_experience_level(raw_level)
        if mapped:
            return mapped, 0.9
    text = (title or "").lower()
    for pattern, canonical in _SENIORITY_RULES:
        if pattern.search(text):
            return canonical, 0.6
    return None, 0.0


# Minimal country synonyms relevant to the platform's core markets. Extend as
# needed; unknown countries pass through unchanged rather than being dropped.
_COUNTRY_SYNONYMS = {
    "egypt": "Egypt", "eg": "Egypt", "cairo": "Egypt",
    "uae": "United Arab Emirates", "united arab emirates": "United Arab Emirates",
    "dubai": "United Arab Emirates", "abu dhabi": "United Arab Emirates",
    "ksa": "Saudi Arabia", "saudi arabia": "Saudi Arabia", "riyadh": "Saudi Arabia",
    "usa": "United States", "us": "United States", "united states": "United States",
    "uk": "United Kingdom", "united kingdom": "United Kingdom", "london": "United Kingdom",
    "remote": "",  # remote is a work arrangement, not a country
}


def normalize_country_city(location: str) -> tuple[str, str, float]:
    """Split a free-form location into (country, city, confidence).

    Best-effort deterministic parse of "City, Region, Country" style strings.
    Confidence is lower when the country can't be recognized.
    """
    if not location:
        return "", "", 0.0
    parts = [p.strip() for p in location.split(",") if p.strip()]
    if not parts:
        return "", "", 0.0

    city = parts[0]
    country = ""
    confidence = 0.4

    # Try to resolve any part to a known country.
    for p in reversed(parts):
        key = p.lower()
        if key in _COUNTRY_SYNONYMS:
            resolved = _COUNTRY_SYNONYMS[key]
            if resolved:
                country = resolved
                confidence = 0.8
            break
    else:
        # No known country token; if there are >=2 parts, assume last is country.
        if len(parts) >= 2:
            country = parts[-1]
            confidence = 0.5

    return country, city, confidence
