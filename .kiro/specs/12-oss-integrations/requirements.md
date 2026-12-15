# Spec 12: Open-source integrations (research wave)

Reference: #[[file:docs/research/REPOS.md]]. Each integration ships behind its own flag (default OFF), with the adoption checklist filled, a before/after measurement, and a rollback path that is just turning the flag off.

R1 Arabic-first retrieval. Add BGE-M3 embeddings beside the current `all-MiniLM-L6-v2` index, backfill in the background, and add bge-reranker-v2-m3 on the top 50. WHEN flag `search_multilingual` is on, an Arabic query shall return relevant English jobs and the reverse. Measure nDCG@10 on a 100-query AR/EN set before switching.
R2 Arabic NLP. Integrate CAMeL Tools for Arabic NER in the no-PII step (closes the fourth-name-after-"بنت" gap), Arabic search normalisation, and dialect identification that sets Rashid's reply dialect when the user has not chosen one.
R3 English PII. Integrate Presidio recognisers for English names (closes "Dr. Hana"), phones and addresses in the same no-PII step. Re-run the AI-11 held-out set and report precision and recall.
R4 Near-duplicates at scale. Replace pairwise MinHash in `deduplicator.py` with datasketch MinHash LSH backed by Redis; keep the exact and content-hash levels. Throughput target: 100k jobs indexed without O(n²) work.
R5 Company identity. Splink batch job (Postgres backend) proposes company merges (Arabic/English names, domains, ATS tokens) into an admin review queue; nothing merges without approval; merges are reversible.
R6 Skills on scraped jobs. ojd_daps_skills extracts ESCO skills from job descriptions into existing skill relations, out of process.
R7 Scraping runners. Scrapling becomes the default tier 1 and 2 runner and Crawl4AI the tier 4 runner, both out of process, pinned, with per-source success-rate metrics in the scraper operations admin.
R8 AI cost tools. RedisVL SemanticCache in the gateway (per task, admin TTL and similarity threshold; never caches personal answers: only anonymous FAQ and job-level analyses keyed by job, not user). RedisVL SemanticRouter for intent to tool. RouteLLM-style "auto" route that picks the cheap or strong route per request; enabled only after the Rashid eval gate passes at the same score.
R9 Observability. Langfuse as a separate Docker service; the gateway sends metadata (task, feature, model, tokens, cost, latency, eval scores) and, only when no-PII mode allows, redacted text. promptfoo red-team and regression suite in CI for Rashid.
R10 Voice. faster-whisper STT provider and Audar-TTS Flash TTS provider registered through `register_stt`/`register_tts` (decision 0004), out of process; Arabic WER/CER via `voice_eval.py` must beat or match AWS before it becomes default. Pipecat realtime interview behind flag `voice_realtime` with a per-user minute cap from the catalogue.
R11 Copilot context. CopilotKit (AG-UI with the PydanticAI agent) lets Rashid read the current page state and propose actions; every action needs the user's click to run, and uses the same tool allowlist and injection guard as SEC-28.
R12 Extension. Port `browser-extension/` to WXT without changing behaviour; produce Chrome, Edge and Firefox builds; store URLs stay a BLOCKED owner item.
R13 Resume export. RenderCV/Typst as extra export templates including an Arabic RTL template; existing export unchanged.
R14 Uptime. Uptime Kuma service with monitors for the site, API health, payment gateway, AI provider, Typesense and top sources; status page link in the admin cockpit.
