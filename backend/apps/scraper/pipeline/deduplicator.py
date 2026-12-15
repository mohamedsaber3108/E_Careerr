"""
Job deduplication logic.
Prevents same job from being stored multiple times.
"""
import hashlib
import re
from typing import Dict, Optional
from django.db.models import Q
from django.utils.text import slugify


def generate_job_hash(job: Dict) -> str:
    """
    Generate unique hash for a job based on:
    - Company name
    - Job title (normalized)
    - Location
    
    This allows us to detect duplicates across sources.
    """
    company = (job.get('company', '') or '').lower().strip()
    location = (job.get('location', '') or '').lower().strip()
    # Seniority is its own key part, so a Senior and a Junior role never collide [spec 14 T1].
    raw_title = job.get('title', '')
    hash_input = f"{company}:{normalize_title_for_dedup(raw_title)}:{dedup_seniority(raw_title)}:{location}"
    
    # Generate SHA256 hash
    return hashlib.sha256(hash_input.encode(), usedforsecurity=False).hexdigest()


def generate_job_slug(company: str, title: str, job_id: str = "") -> str:
    """
    Generate URL-friendly slug for a job.
    Format: {company}-{title}-{short-hash}
    """
    company_slug = slugify(company)[:30]
    title_slug = slugify(title)[:50]
    
    if job_id:
        hash_suffix = job_id[:8]
    else:
        hash_input = f"{company}{title}"
        hash_suffix = hashlib.md5(hash_input.encode(), usedforsecurity=False).hexdigest()[:8]
    
    return f"{company_slug}-{title_slug}-{hash_suffix}"



# ── Phase A layered deduplication (Section 9) ─────────────────────────────────

# Spec 14 T1: normalisation works on whole words, never substrings. The old substring list turned
# "Seniority Analyst" into "ity analyst", "Internal Auditor" into "al auditor" and "Team Leader" into
# "team er", and it dropped the level, so a Junior role at the same company and city was thrown away
# as a duplicate of the Senior one. Now the level is pulled out into its own key part.

# Whole-word seniority markers (English). Arabic titles are left as they are.
_SENIORITY_WORDS = {
    "intern": "intern", "internship": "intern", "trainee": "intern",
    "junior": "junior", "jr": "junior", "graduate": "junior",
    "intermediate": "mid",
    "senior": "senior", "sr": "senior",
    "lead": "lead", "principal": "lead",
}
# Words that are also ordinary role words count as a level only at the start or end of the title
# ("Lead Engineer", "Team Lead", "Graduate Engineer"), never in the middle, and never "Lead Generation".
_EDGE_ONLY = {"lead", "principal", "graduate"}
# "Entry" and "Mid" count only as "Entry Level" / "Mid Level", so "Data Entry Clerk" keeps its meaning.
_SENIORITY_PHRASES = {("mid", "level"): "mid", ("entry", "level"): "junior"}
# Work-pattern words: dropped only inside brackets or in a trailing "- ..." / ", ..." / "| ..." part,
# so "Contract Manager" and "Remote Support Specialist" keep their meaning.
_WORK_PATTERN_WORDS = {"remote", "hybrid", "onsite", "on", "site", "contract", "full", "part", "time",
                       "fulltime", "parttime", "temporary", "permanent"}


def _words(text: str):
    # Combining marks (Arabic tashkeel) are dropped, not turned into spaces, so "مُهندس" stays one word
    # and matches "مهندس".
    import unicodedata

    t = "".join(c for c in (text or "").lower() if unicodedata.category(c) != "Mn")
    return [w for w in "".join(c if c.isalnum() else " " for c in t).split() if w]


def _strip_work_pattern(title: str) -> str:
    """Drop bracketed or trailing parts made only of work-pattern words."""
    t = (title or "").lower()

    def _bracket(m):
        return " " if all(w in _WORK_PATTERN_WORDS for w in _words(m.group(1))) else m.group(0)

    t = re.sub(r"[\(\[]([^\)\]]*)[\)\]]", _bracket, t)
    parts = re.split(r"\s[-–—|]\s|,", t)
    while len(parts) > 1 and _words(parts[-1]) and all(w in _WORK_PATTERN_WORDS for w in _words(parts[-1])):
        parts.pop()
    return " ".join(parts)


def _split_seniority(title: str):
    """Return (core words, seniority band or '') for a title, on whole words."""
    words = _words(_strip_work_pattern(title))
    bands, core, i = [], [], 0
    last = len(words) - 1
    while i < len(words):
        pair = tuple(words[i:i + 2])
        if pair in _SENIORITY_PHRASES:
            bands.append(_SENIORITY_PHRASES[pair])
            i += 2
            continue
        band = _SENIORITY_WORDS.get(words[i])
        if band and words[i] in _EDGE_ONLY:
            at_edge = i == 0 or i == last
            if not at_edge or (words[i] == "lead" and i + 1 <= last and words[i + 1] == "generation"):
                band = None
        if band:
            bands.append(band)
        else:
            core.append(words[i])
        i += 1
    # One band for the key: the highest named level wins ("Senior Lead" -> lead).
    order = ["intern", "junior", "mid", "senior", "lead"]
    level = max(bands, key=order.index) if bands else ""
    return core, level


def normalize_title_for_dedup(title: str) -> str:
    """Core title for dedup (Level 2): lower case, whole words, no level and no work-pattern tail."""
    core, _level = _split_seniority(title)
    return " ".join(core)


def dedup_seniority(title: str) -> str:
    """The seniority band of a title ('' when none), kept as its own dedup key part."""
    return _split_seniority(title)[1]


def levels_compatible(level_a: str, level_b: str) -> bool:
    """Two levels may be the same posting unless both are named and differ.

    A source that leaves the level out ("Software Engineer") can still be the same posting as
    "Senior Software Engineer"; a Senior and a Junior role never are.

    Known limit: a real level-less role ("Backend Engineer") at the same company and place as a
    "Senior Backend Engineer" is still treated as the same posting. L1 (ATS id or apply URL) keeps
    two postings apart whenever the sources give us one.
    """
    return not level_a or not level_b or level_a == level_b


def content_fingerprint(job: Dict) -> str:
    """Level 3: SHA256 over normalized company|title|seniority|location."""
    company = (job.get("company", "") or "").lower().strip()
    raw_title = job.get("title", "")
    title = normalize_title_for_dedup(raw_title)
    level = dedup_seniority(raw_title)
    location = (job.get("location", "") or "").lower().strip()
    return hashlib.sha256(f"{company}:{title}:{level}:{location}".encode(), usedforsecurity=False).hexdigest()


def dedup_verdict(job: Dict) -> Dict:
    """Return a layered dedup descriptor for a job (no DB access here).

    Layers (cheapest/strongest identity first):
      L1 canonical identity: (ats_platform, ats_job_id) or canonical/apply URL
      L2 normalized identity: company + normalized title + location
      L3 content fingerprint: sha256 of the L2 tuple

    The caller queries the DB using these keys in order. Semantic (L4) is left
    to an optional embeddings-backed check where justified; not computed here to
    avoid loading models in the ingestion hot path.
    """
    ats_platform = (job.get("ats_platform", "") or "").lower()
    ats_job_id = str(job.get("ats_job_id", "") or "")
    canonical_url = (
        job.get("canonical_job_url")
        or job.get("direct_apply_url")
        or job.get("apply_url")
        or ""
    )

    l1_key = None
    if ats_platform and ats_job_id:
        l1_key = f"{ats_platform}:{ats_job_id}"
    elif canonical_url:
        l1_key = canonical_url.strip().lower()

    company = (job.get("company", "") or "").lower().strip()
    norm_title = normalize_title_for_dedup(job.get("title", ""))
    level = dedup_seniority(job.get("title", ""))
    location = (job.get("location", "") or "").lower().strip()
    l2_key = f"{company}|{norm_title}|{level}|{location}" if (company and norm_title) else None

    return {
        "l1_canonical_key": l1_key,
        "l2_normalized_key": l2_key,
        "l3_content_hash": content_fingerprint(job),
        "normalized_title": norm_title,
        "seniority": level,
    }


# ── Near-duplicate detection (03-scraping req 5.1-5.3): MinHash + LSH ─────────
# Stdlib only. Runs after exact (L1/L2) matching and is gated by the setting
# SCRAPER_NEAR_DUP_ENABLED (default False).

import random
import re
from collections import defaultdict
from typing import Iterable, List, Sequence, Tuple

NEAR_DUP_NUM_HASHES = 64
NEAR_DUP_BANDS = 16            # 16 bands x 4 rows
NEAR_DUP_JACCARD_THRESHOLD = 0.85
NEAR_DUP_DESCRIPTION_CHARS = 500
_SHINGLE_SIZE = 3
_MERSENNE = (1 << 61) - 1
_MAX_HASH = (1 << 64) - 1

_rng = random.Random(0xEC4EE2)
_PERMS = [
    (_rng.randrange(1, _MERSENNE), _rng.randrange(0, _MERSENNE))
    for _ in range(NEAR_DUP_NUM_HASHES)
]

_COMPANY_SUFFIXES = frozenset({
    "inc", "incorporated", "llc", "ltd", "limited", "gmbh", "plc", "corp",
    "corporation", "co", "sae", "شمم", "شركة",
})


def canonical_company_name(name: str) -> str:
    """Lowercase company name without legal suffixes, punctuation or extra
    whitespace, so 'Acme Inc.', 'ACME LLC' and 'شركة أكمي ش.م.م' collapse."""
    s = (name or "").lower().replace(".", "")
    tokens = [t for t in re.split(r"[\W_]+", s) if t]
    kept = [t for t in tokens if t not in _COMPANY_SUFFIXES]
    return " ".join(kept or tokens)


def company_identity_keys(company) -> set:
    """Every normalized name this employer is known by: its own canonical name
    plus admin-confirmed name aliases (CompanyAlias, spec 03 task 9), so two
    Company rows an admin linked as one employer dedup against each other."""
    from apps.jobs.models import CompanyAlias

    keys = {canonical_company_name(company.name)}
    keys.update(CompanyAlias.objects.filter(company=company, kind="name").values_list("value", flat=True))
    return keys


def _norm_text(text: str) -> str:
    return " ".join(re.split(r"[\W_]+", (text or "").lower())).strip()


def near_dup_text(job: Dict) -> str:
    """Normalized title + company + location + leading description chars."""
    desc = (job.get("description", "") or "")[:NEAR_DUP_DESCRIPTION_CHARS]
    return _norm_text(" ".join([
        normalize_title_for_dedup(job.get("title", "")),
        canonical_company_name(job.get("company", "")),
        job.get("location", "") or "",
        desc,
    ]))


def minhash_signature(text: str) -> Tuple[int, ...]:
    words = text.split()
    if len(words) < _SHINGLE_SIZE:
        shingles = {" ".join(words)} if words else {""}
    else:
        shingles = {" ".join(words[i:i + _SHINGLE_SIZE])
                    for i in range(len(words) - _SHINGLE_SIZE + 1)}
    base = [int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8, usedforsecurity=False).digest(), "big")
            for s in shingles]
    return tuple(
        min(((a * h + b) % _MERSENNE) for h in base) for a, b in _PERMS
    )


def estimated_jaccard(sig_a: Sequence[int], sig_b: Sequence[int]) -> float:
    return sum(x == y for x, y in zip(sig_a, sig_b)) / len(sig_a)


def find_near_duplicate_pairs(
    items: Iterable[Tuple[object, Dict]],
    threshold: float = NEAR_DUP_JACCARD_THRESHOLD,
) -> List[Tuple[object, object, float]]:
    """LSH banding over (id, job-dict) items; returns (id_a, id_b, jaccard)
    for candidate pairs whose estimated Jaccard is >= threshold."""
    items = list(items)
    sigs = {i: minhash_signature(near_dup_text(j)) for i, j in items}
    # Two different named levels are never near-duplicates, however similar the text [spec 14 T1].
    levels = {i: dedup_seniority(j.get("title", "")) for i, j in items}
    rows = NEAR_DUP_NUM_HASHES // NEAR_DUP_BANDS
    buckets = defaultdict(list)
    for i, sig in sigs.items():
        for b in range(NEAR_DUP_BANDS):
            buckets[(b, sig[b * rows:(b + 1) * rows])].append(i)
    seen, pairs = set(), []
    for members in buckets.values():
        for x in range(len(members)):
            for y in range(x + 1, len(members)):
                key = (members[x], members[y])
                if key in seen:
                    continue
                seen.add(key)
                if not levels_compatible(levels[key[0]], levels[key[1]]):
                    continue
                sim = estimated_jaccard(sigs[key[0]], sigs[key[1]])
                if sim >= threshold:
                    pairs.append((key[0], key[1], sim))
    return pairs


def _job_dict(job) -> Dict:
    return {
        "title": job.title, "company": job.company.name,
        "location": job.location, "description": job.description,
    }


def pick_canonical(a, b):
    """Prefer the job with a verified direct apply link, then the older one."""
    def rank(j):
        return (0 if j.has_verified_direct_apply else 1, j.created_at)
    return a if rank(a) <= rank(b) else b


def mark_near_duplicates(job, candidates=None) -> List:
    """Flag near-duplicates of `job` (no deletes). The loser gets
    quality_state='duplicate' and field_provenance['_duplicate_of']=<canonical
    id>. Returns the list of jobs marked duplicate. No-op unless
    SCRAPER_NEAR_DUP_ENABLED."""
    from django.conf import settings
    if not getattr(settings, "SCRAPER_NEAR_DUP_ENABLED", False):
        return []
    from apps.jobs.models import Job
    if candidates is None:
        keys = company_identity_keys(job.company)
        first_tokens = {(k.split() or [""])[0] for k in keys}
        name_q = Q(company_id=job.company_id)
        for tok in first_tokens:
            name_q |= Q(company__name__istartswith=tok)
        _memo: dict = {}

        def _keys(co):
            if co.pk not in _memo:
                _memo[co.pk] = company_identity_keys(co)
            return _memo[co.pk]

        candidates = [
            c for c in Job.objects.select_related("company")
            .exclude(pk=job.pk).exclude(quality_state="duplicate")
            .filter(name_q)[:500]
            if c.company_id == job.company_id or keys & _keys(c.company)
        ]
    pool = {str(c.pk): c for c in candidates}
    pool[str(job.pk)] = job
    marked = []
    for ida, idb, _sim in find_near_duplicate_pairs(
        [(k, _job_dict(j)) for k, j in pool.items()]
    ):
        if str(job.pk) not in (ida, idb):
            continue
        a, b = pool[ida], pool[idb]
        keep = pick_canonical(a, b)
        loser = b if keep is a else a
        prov = dict(loser.field_provenance or {})
        prov["_duplicate_of"] = str(keep.pk)
        loser.field_provenance = prov
        loser.quality_state = "duplicate"
        loser.save(update_fields=["quality_state", "field_provenance"])
        marked.append(loser)
    return marked
