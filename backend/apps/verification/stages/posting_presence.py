from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

import structlog

from apps.core.safe_fetch import safe_fetch, SSRFBlockedError

logger = structlog.get_logger()

PRESENT = "present"
CLOSED = "closed"
UNCERTAIN = "uncertain"

TITLE_SIMILARITY_THRESHOLD = 0.8

CLOSED_MARKERS_EN = [
    "no longer accepting applications",
    "no longer accepting",
    "this job is closed",
    "this job has been closed",
    "job is closed",
    "position has been filled",
    "this role has been filled",
    "this position is no longer",
    "job not found",
    "job has expired",
    "this job has expired",
    "posting has expired",
    "no longer available",
]

CLOSED_MARKERS_AR = [
    "لم تعد متاحة",
    "لم يعد متاحا",
    "لم يعد متاحاً",
    "تم إغلاق",
    "تم اغلاق",
    "انتهى التقديم",
    "انتهت فترة التقديم",
    "الوظيفة غير متاحة",
    "الوظيفة منتهية",
    "تم شغل الوظيفة",
]

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_H1_RE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_SKIP_RE = re.compile(r"<(script|style)\b.*?</\1>", re.I | re.S)


@dataclass
class PostingPresenceResult:
    state: str  # present | closed | uncertain
    reason: str
    http_status: int | None = None
    similarity: float = 0.0


def _normalise(text: str) -> str:
    text = html_lib.unescape(_TAG_RE.sub(" ", text or ""))
    return " ".join(text.lower().split())


def title_similarity(a: str, b: str) -> float:
    a, b = _normalise(a), _normalise(b)
    if not a or not b:
        return 0.0
    if a in b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


class PostingPresenceStage:
    """Checks the direct apply page still shows the vacancy.

    GET only: never submits forms, never logs in, never runs JS.
    """

    TIMEOUT = 15

    def run(self, url: str, job_title: str) -> PostingPresenceResult:
        if not url:
            return PostingPresenceResult(UNCERTAIN, "empty_url")
        try:
            result = safe_fetch(
                url, method="GET", timeout=self.TIMEOUT, allow_http=True, read_body=True
            )
        except SSRFBlockedError as e:
            return PostingPresenceResult(UNCERTAIN, f"ssrf_blocked:{e.reason}")
        except Exception as e:
            return PostingPresenceResult(UNCERTAIN, f"error:{str(e)[:100]}")

        return self.assess(result, job_title)

    def assess(self, result, job_title: str) -> PostingPresenceResult:
        """Judge an already fetched page (used by run() and by the read-only link sampler)."""
        status = result.status_code
        if not status:
            return PostingPresenceResult(UNCERTAIN, f"fetch_error:{(result.error or '')[:100]}")
        if status in (404, 410):
            return PostingPresenceResult(CLOSED, "page_gone", http_status=status)
        if status >= 400:
            return PostingPresenceResult(UNCERTAIN, f"http_error:{status}", http_status=status)

        body = (result.content or b"")[:200_000].decode("utf-8", errors="ignore")
        body = _SKIP_RE.sub(" ", body)
        text = _normalise(body)

        for marker in CLOSED_MARKERS_EN + CLOSED_MARKERS_AR:
            if marker.lower() in text:
                return PostingPresenceResult(
                    CLOSED, f"closed_marker:{marker}", http_status=status
                )

        candidates = []
        for rx in (_H1_RE, _TITLE_RE):
            m = rx.search(body)
            if m:
                candidates.append(m.group(1))
        best = max((title_similarity(job_title, c) for c in candidates), default=0.0)
        if best >= TITLE_SIMILARITY_THRESHOLD:
            return PostingPresenceResult(
                PRESENT, "title_match", http_status=status, similarity=round(best, 3)
            )
        return PostingPresenceResult(
            UNCERTAIN, "title_mismatch", http_status=status, similarity=round(best, 3)
        )
