# Spec 12 design
- Out-of-process pattern: copy the Scrapling runner layout (own requirements file, JSON over stdio or a small HTTP service in docker-compose). Applies to faster-whisper, Audar-TTS, ojd_daps_skills, CAMeL Tools (if its deps clash), Crawl4AI, RouteLLM router model.
- Gateway hooks (`apps/intelligence/gateway/`): `cache.py` (SemanticCache wrapper, per-task policy table `AICachePolicy`), `router_auto.py` (auto route), `redaction.py` gains CAMeL and Presidio recognisers behind `AIRedactionPolicy` classes.
- Search: new pgvector column or Typesense vector field for BGE-M3 (dimension 1024); dual-write; reader switch on flag.
- Dedup: `deduplicator.py` keeps Level 1 and 2; Level 3 becomes LSH lookup; Redis keys namespaced `dedup:lsh:*`.
- Company identity: `CompanyMergeProposal(model)`, Celery task weekly, admin review with approve, reject, undo.
- Each item adds a row to the go-live inventory and a flag in the admin.
