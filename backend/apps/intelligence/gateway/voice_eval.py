"""
Offline evaluation of a speech-to-text provider on Arabic (spec 09 task 6).

The harness takes a provider (anything with `transcribe(audio, language)`) and a list of cases
`{"id", "audio", "reference"}` and returns word error rate (WER) and character error rate (CER) per case and
overall. It makes no network calls itself; the caller decides what the provider is. Tests use a mock.
Arabic text is normalised first, so diacritics, tatweel and the common alef/yaa/taa-marbuta spelling
variants do not count as errors.
"""
from __future__ import annotations

import re
import unicodedata

_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ـ": ""})
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normalize_arabic(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = _DIACRITICS.sub("", text).translate(_MAP).translate(_DIGITS)
    text = _PUNCT.sub(" ", text.replace("،", " ").replace("؟", " "))
    return " ".join(text.lower().split())


def _edit_distance(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def wer(reference: str, hypothesis: str) -> float:
    ref, hyp = normalize_arabic(reference).split(), normalize_arabic(hypothesis).split()
    if not ref:
        return 0.0 if not hyp else 1.0
    return _edit_distance(ref, hyp) / len(ref)


def cer(reference: str, hypothesis: str) -> float:
    ref, hyp = list(normalize_arabic(reference).replace(" ", "")), list(normalize_arabic(hypothesis).replace(" ", ""))
    if not ref:
        return 0.0 if not hyp else 1.0
    return _edit_distance(ref, hyp) / len(ref)


def evaluate(provider, cases: list[dict], language: str = "ar", max_wer: float | None = None) -> dict:
    """Run `provider` over `cases`. A None transcript counts as an empty hypothesis (WER 1.0)."""
    rows, ref_words, word_errors = [], 0, 0
    for c in cases:
        hyp = provider.transcribe(c["audio"], language) or ""
        ref_n = len(normalize_arabic(c["reference"]).split())
        w = wer(c["reference"], hyp)
        ref_words += ref_n
        word_errors += round(w * ref_n)
        rows.append({"id": c["id"], "wer": round(w, 4), "cer": round(cer(c["reference"], hyp), 4)})
    overall = round(word_errors / ref_words, 4) if ref_words else 0.0
    return {"cases": rows, "wer": overall, "count": len(rows),
            "passed": None if max_wer is None else overall <= max_wer}
