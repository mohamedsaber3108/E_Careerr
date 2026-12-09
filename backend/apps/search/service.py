from __future__ import annotations

import threading
import time

import structlog
from django.conf import settings

from .plugins.base import SearchPlugin, SearchQuery, SearchResponse
from .plugins.typesense_plugin import TypesenseSearchPlugin
from .plugins.postgres_plugin import PostgresSearchPlugin
import logging

logger = logging.getLogger(__name__)

logger = structlog.get_logger()

# Circuit breaker for index_job(): during a bulk ingestion run (e.g. a Lever/
# Ashby/Greenhouse source with hundreds of jobs), a single bad TYPESENSE_API_KEY
# previously caused one live HTTP call + two ERROR log lines PER JOB, every
# job, for the whole run (confirmed live: 833 jobs from openai-ashby alone).
# This doesn't change behavior (jobs still fall back correctly, search is
# unaffected since search_jobs already health-checks before querying) — it
# just stops hammering an endpoint already known to be down this run, and
# collapses the log spam to one WARNING per open/close transition instead of
# one ERROR pair per job. Class-level (not instance-level) because callers
# create a fresh SearchService() per job (see orchestrator._process_jobs).
_INDEX_CIRCUIT_LOCK = threading.Lock()
_INDEX_CIRCUIT_FAILURES = 0
_INDEX_CIRCUIT_OPEN_UNTIL = 0.0
_INDEX_CIRCUIT_FAILURE_THRESHOLD = 3
_INDEX_CIRCUIT_COOLDOWN_SECONDS = 300

JOBS_COLLECTION = "jobs"

# True when the job is in the public list (apps.jobs.visibility). Every search filters on it.
IS_VISIBLE_FIELD = {"name": "is_visible", "type": "bool", "optional": True}

JOBS_SCHEMA = {
    "fields": [
        {"name": "id", "type": "string"},
        {"name": "title", "type": "string"},
        {"name": "slug", "type": "string", "index": False},
        {"name": "description", "type": "string"},
        {"name": "company_name", "type": "string", "facet": True},
        {"name": "company_slug", "type": "string", "index": False},
        {"name": "company_logo_url", "type": "string", "index": False, "optional": True},
        {"name": "location", "type": "string", "facet": True},
        {"name": "location_type", "type": "string", "facet": True},
        {"name": "work_arrangement", "type": "string", "facet": True, "optional": True},
        {"name": "experience_level", "type": "string", "facet": True},
        {"name": "employment_type", "type": "string", "facet": True, "optional": True},
        {"name": "salary_min", "type": "int32", "optional": True},
        {"name": "salary_max", "type": "int32", "optional": True},
        {"name": "salary_currency", "type": "string", "optional": True},
        {"name": "direct_apply_url", "type": "string", "index": False, "optional": True},
        {"name": "source_url", "type": "string", "index": False},
        {"name": "posted_at", "type": "string", "facet": True},
        {"name": "posted_at_timestamp", "type": "int64"},
        {"name": "trust_score", "type": "float", "facet": True, "optional": True},
        {"name": "tags", "type": "string[]", "facet": True, "optional": True},
        {"name": "industry", "type": "string", "facet": True, "optional": True},
        {"name": "ats_platform", "type": "string", "facet": True, "optional": True},
        IS_VISIBLE_FIELD,
    ],
    "default_sorting_field": "posted_at_timestamp",
    "token_separators": ["-", "_"],
}


class SearchService:
    """Unified search service with automatic fallback."""

    def __init__(self):
        self._primary: SearchPlugin | None = None
        self._fallback: SearchPlugin | None = None

    @property
    def primary(self) -> SearchPlugin:
        if self._primary is None:
            self._primary = TypesenseSearchPlugin()
        return self._primary

    @property
    def fallback(self) -> SearchPlugin:
        if self._fallback is None:
            self._fallback = PostgresSearchPlugin()
        return self._fallback

    def _get_plugin(self) -> SearchPlugin:
        try:
            if self.primary.health_check():
                return self.primary
        except Exception:
            logger.warning("service._get_plugin: suppressed error", exc_info=True)
        logger.warning("search_fallback_activated", reason="typesense_unavailable")
        return self.fallback

    @staticmethod
    def _only_visible(response: SearchResponse) -> SearchResponse:
        """Drop hits the public job list would not show (hidden, expired, rejected, or removed since the index
        was written) and lower `total` by the same number, so the count matches the rows. The index is a copy:
        the database decides. This is the second layer: the engine already filters on `is_visible` (see
        `_enforce_visibility_filter`), so pages are full and this only catches rows that changed since indexing."""
        from apps.jobs.visibility import visible_ids

        shown = visible_ids(h.id for h in response.hits)
        kept = [h for h in response.hits if h.id in shown]
        dropped = len(response.hits) - len(kept)
        if dropped:
            response.hits = kept
            response.total = max(len(kept), response.total - dropped)
        return response

    def search_jobs(self, query: SearchQuery) -> SearchResponse:
        self._enforce_trust_score_filter(query)
        self._enforce_visibility_filter(query)
        plugin = self._get_plugin()
        try:
            return self._only_visible(plugin.search(JOBS_COLLECTION, query))
        except Exception as e:
            # Resilience: health_check may pass while the actual query fails
            # (e.g. Typesense 401 on a misconfigured API key). Never hard-crash
            # search — fall back to Postgres so results keep flowing. The
            # mandatory trust filter is already applied above.
            if plugin is not self.fallback:
                logger.warning(
                    "search_primary_failed_falling_back",
                    error=str(e), backend=type(plugin).__name__,
                )
                try:
                    return self._only_visible(self.fallback.search(JOBS_COLLECTION, query))
                except Exception as fe:
                    logger.error("search_fallback_also_failed", error=str(fe))
                    raise
            raise

    DEFAULT_FACETS = ["location_type", "work_arrangement", "experience_level", "employment_type"]

    def get_facets(self, filters: dict | None = None, facet_fields: list[str] | None = None) -> dict:
        """Facet counts for the job filters (used by /api/v1/search/facets/).

        The view called this method, but it did not exist, so the route always
        failed (finding F8). It reuses search_jobs, so the trust filter applies.
        """
        query = SearchQuery(
            q="",
            filters=dict(filters or {}),
            facets=list(facet_fields or self.DEFAULT_FACETS),
            page=1,
            per_page=1,
        )
        response = self.search_jobs(query)
        return {
            name: [{"value": f.value, "count": f.count} for f in counts]
            for name, counts in (response.facets or {}).items()
        }

    def index_job(self, document: dict) -> bool:
        """Index one job document. Returns True only on confirmed success -
        callers (sync_job, signals) must not report success unless this
        returns True. Never raises - failures are logged and reflected only
        in the return value."""
        global _INDEX_CIRCUIT_FAILURES, _INDEX_CIRCUIT_OPEN_UNTIL

        now = time.monotonic()
        if now < _INDEX_CIRCUIT_OPEN_UNTIL:
            # Breaker open: skip the live call entirely during a known outage
            # window instead of repeating it for every job in the run.
            return False

        try:
            self.primary.index_document(JOBS_COLLECTION, document)
            with _INDEX_CIRCUIT_LOCK:
                _INDEX_CIRCUIT_FAILURES = 0
            return True
        except Exception as e:
            logger.error("search_index_job_failed", error=str(e), doc_id=document.get("id"))
            with _INDEX_CIRCUIT_LOCK:
                _INDEX_CIRCUIT_FAILURES += 1
                if _INDEX_CIRCUIT_FAILURES >= _INDEX_CIRCUIT_FAILURE_THRESHOLD:
                    _INDEX_CIRCUIT_OPEN_UNTIL = now + _INDEX_CIRCUIT_COOLDOWN_SECONDS
                    logger.warning(
                        "search_index_circuit_open",
                        reason=str(e),
                        cooldown_seconds=_INDEX_CIRCUIT_COOLDOWN_SECONDS,
                        note="skipping further index_job calls for this window; "
                             "jobs remain saved to DB, just not indexed to Typesense "
                             "until the breaker closes or the API key is fixed",
                    )
            return False

    def index_jobs_batch(self, documents: list[dict]) -> int:
        try:
            return self.primary.index_documents_batch(JOBS_COLLECTION, documents)
        except Exception as e:
            logger.error("search_batch_index_failed", error=str(e), count=len(documents))
            return 0

    def sync_job(self, job) -> bool:
        """Serialize a Job model to a search document and index it.

        Convenience used by the post_save signal (apps.search.signals) and the
        orchestrator's per-job ingestion step. Returns True only if the
        document was actually confirmed indexed - callers must not log/count
        success otherwise. Reuses the canonical document builder so search
        fields stay consistent with the schema.
        """
        from apps.search.document import job_to_search_document
        document = job_to_search_document(job)
        return self.index_job(document)

    def delete_job(self, job_id: str) -> None:
        try:
            self.primary.delete_document(JOBS_COLLECTION, job_id)
        except Exception as e:
            logger.error("search_delete_job_failed", error=str(e), job_id=job_id)

    def autocomplete_jobs(self, prefix: str, limit: int = 5) -> list[str]:
        from apps.jobs.visibility import public_visible_jobs

        plugin = self._get_plugin()
        titles = plugin.autocomplete(JOBS_COLLECTION, prefix, "title", limit)
        if not titles:
            return titles
        shown = set(public_visible_jobs().filter(title__in=titles).values_list("title", flat=True))
        return [t for t in titles if t in shown]

    def ensure_collection(self) -> None:
        try:
            self.primary.create_collection(JOBS_COLLECTION, JOBS_SCHEMA)
        except Exception as e:
            logger.error("search_create_collection_failed", error=str(e))
            raise

    def recreate_collection(self) -> None:
        self.primary.drop_collection(JOBS_COLLECTION)
        self.primary.create_collection(JOBS_COLLECTION, JOBS_SCHEMA)

    def health_check(self) -> dict:
        primary_ok = False
        try:
            primary_ok = self.primary.health_check()
        except Exception:
            logger.warning("service.health_check: suppressed error", exc_info=True)
        return {
            "typesense": "up" if primary_ok else "down",
            "fallback": "postgres",
        }

    def _enforce_trust_score_filter(self, query: SearchQuery) -> None:
        """NON-NEGOTIABLE: Every search MUST filter by trust_score threshold."""
        threshold = getattr(settings, "SEARCH_TRUST_SCORE_THRESHOLD", 0.4)
        if "trust_score" not in query.filters:
            query.filters["trust_score"] = (threshold, None)


    @staticmethod
    def _enforce_visibility_filter(query: SearchQuery) -> None:
        """Only indexed jobs marked is_visible are returned, so the page is filled with visible rows. A client
        value is overwritten. The Postgres fallback ignores this key (it reads only public_visible_jobs()).
        Run `reindex_jobs_visibility --apply` once on an index built before the field existed."""
        query.filters["is_visible"] = True


_search_service: SearchService | None = None


def get_search_service() -> SearchService:
    global _search_service
    if _search_service is None:
        _search_service = SearchService()
    return _search_service
