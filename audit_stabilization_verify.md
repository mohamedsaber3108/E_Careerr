# E-Career/USAM Backend Stabilization — Verification Audit

Scope: `M:/job already web for jobs/E-Career/backend/apps/`. Every claim below is checked
against live code (file:line), not against any `.md` status file. Verdicts:
**VERIFIED-FIXED** / **PARTIALLY-FIXED** / **NOT-FIXED** / **NEW-ISSUE-FOUND**.

---

## 1. SSRF fix completeness — **PARTIALLY-FIXED**

`apps/core/safe_fetch.py` is a real, well-built SSRF guard (DNS-resolve + IP validation per hop,
IP-pinned connection, redirect re-validation, size caps). Confirmed good usage:

- `apps/scraper/pipeline/url_resolver.py:94` → `verify_url_live()` delegates to
  `apps.core.safe_fetch.verify_url_is_live` (line 94).
- `apps/verification/stages/redirect_resolver.py` — not modified in this audit pass but consistent
  with the pattern (uses safe_fetch per the task's prior confirmation).
- `apps/scraper/discovery/common_crawl.py:107-125` (`download_warc_file`) and `:309-311`
  (`validate_company`) correctly call `safe_fetch`/`verify_url_is_live` with an additional
  allow-list (`commoncrawl.s3.amazonaws.com`, `data.commoncrawl.org`).

**Confirmed gap (exactly as hypothesized):**
- `apps/scraper/discovery/common_crawl.py:78-81` — `get_recent_crawl_ids()` calls
  `requests.get('https://index.commoncrawl.org/collisions.json', timeout=30)` directly — no
  safe_fetch, no IP validation, no host allow-list at all (this is a hardcoded literal URL, but
  still bypasses the house SSRF policy that "all outbound HTTP requests to user-influenced URLs
  MUST go through safe_fetch" and it's inconsistent with the rest of the same class).
- `apps/scraper/discovery/common_crawl.py:271-274` — `_get_warc_files()` builds
  `index_url = f"https://index.commoncrawl.org/CC-MAIN-{crawl_id}-index"` then calls
  `requests.get(f"{index_url}/collisions.json", timeout=30)` directly — same gap, and here
  `crawl_id` originates from `get_recent_crawl_ids()` which itself is fetched from a remote API,
  so this is closer to attacker-influenced input than the first case.

Both hardcode `index.commoncrawl.org`, so practical SSRF risk is low (no user-controlled host),
but they violate the stated policy and are inconsistent with the two methods in the *same file*
that were fixed. Not a full bypass of the SSRF program, but the "fix" is incomplete within its
own target file.

**Full sweep for other unguarded requests/httpx calls** (excluding `apps/core/safe_fetch.py`
itself and its legitimate callers `url_resolver.py`, `redirect_resolver.py`,
`common_crawl.py`'s two guarded methods):

| File:Line | Call | Target | Notes |
|---|---|---|---|
| `apps/scraper/discovery/common_crawl.py:78` | `requests.get(...)` | commoncrawl.org (hardcoded) | confirmed gap #1 |
| `apps/scraper/discovery/common_crawl.py:274` | `requests.get(...)` | commoncrawl.org (hardcoded, built from crawl_id) | confirmed gap #2 |
| `apps/scraper/change_detection.py:43,55,94,123,137,151` | `requests.get`/`requests.post` | self-hosted `settings.CHANGE_DETECTION_URL` | operator-configured base URL, not attacker-controlled — low risk but unguarded |
| `apps/scraper/ats/greenhouse.py:22` | `requests.get(url,...)` | `https://api.greenhouse.io/v1/boards/{company_slug}/jobs` — `company_slug` is DB-controlled, hardcoded host | low risk (fixed host) |
| `apps/scraper/ats/lever.py:22`, `ashby.py:22`, `bamboohr.py:22`, `icims.py:26`, `oracle.py:45`, `sap.py:47`, `teamtailor.py:42`, `workable.py:34`, `smartrecruiters.py:33` | `requests.get(url,...)` | fixed ATS-vendor hosts, company slug interpolated into path only | same pattern — low risk but **not** SSRF-guarded; if a slug could contain `://` or `@` this needs review |
| `apps/scraper/management/commands/import_companies.py:42` | `requests.get(OPENJOBS_URL,...)` | hardcoded GitHub-hosted JSON URL | low risk |
| `apps/intelligence/crawl4ai_extractor.py:191,243` | `requests.get(url,...)` | **arbitrary URL passed into the extractor** | **higher risk** — this fetches attacker/company-supplied career-page URLs for AI extraction and is NOT SSRF-guarded |
| `apps/intelligence/adaptive_scraper.py:195` | `requests.get(url, headers=headers, timeout=30)` | **arbitrary scraped URL** | **higher risk** — same class of issue, scrapes arbitrary discovered URLs |
| `apps/interviews/coding_service.py:167,198` | `requests.post`/`requests.get` to Judge0 | operator-configured `JUDGE0_API_URL` | low risk (operator URL) |
| `apps/monitoring/management/commands/health_check.py:43,55` | `requests.get('http://localhost:8108/health')`, `('http://localhost:6333')` | hardcoded localhost | no risk (internal healthcheck, intentionally targets internal services) |
| `apps/verification/tasks.py:56,159,235` | `requests.head(job.source_url,...)` | **DB-stored job source URL (attacker/scraper-influenced)** | **higher risk** — HEAD requests to arbitrary stored URLs, not SSRF guarded (parallels exactly what `redirect_resolver.py`/`url_resolver.py` were fixed for) |
| `apps/employers/domain_verification.py:113` | `requests.head(url,...)` | **employer-submitted apply_url** | **higher risk** — same class, checks an employer-submitted URL with no SSRF protection |
| `apps/verification/stages/freshness_checker.py:44` | `httpx.get(url, ..., verify=False)` | **job apply URL** | **higher risk** — no SSRF guard AND `verify=False` disables TLS verification, which safe_fetch explicitly always keeps on |

**Verdict rationale:** The two hypothesized `common_crawl.py` gaps are confirmed exactly as
described. But the sweep surfaced a materially larger unguarded surface than the task's premise
suggested — `apps/verification/tasks.py`, `apps/employers/domain_verification.py`, and
`apps/verification/stages/freshness_checker.py` all fetch **stored/attacker-influenced** URLs
(job source URLs, employer apply URLs) via raw `requests`/`httpx` with no IP validation, which is
the exact SSRF vector `safe_fetch.py` was built to close and `redirect_resolver.py` was already
fixed for. This is the same class of risk as the item the "confirmed good" module fixed, just
left un-migrated in three other files. Marking this **PARTIALLY-FIXED**, not verified-fixed,
because the SSRF program is not consistently enforced across all code paths that touch untrusted
URLs.

---

## 2. AI layer consolidation — **PARTIALLY-FIXED** (shim works, but is inconsistently adopted, and there's a second undocumented shim path)

**List accuracy check** — task's claimed list of `from ai.bedrock import ...` importers, verified via grep:

Confirmed still importing from the shim (`ai.bedrock`, root-level):
- `apps/career/cover_letter_service.py:9`
- `apps/career/cv_tailor_service.py:2`
- `apps/emails/tasks.py:371`
- `apps/interviews/service.py:8`
- `apps/profiles/services.py:27,47`
- `apps/profiles/serializers.py:188`
- `apps/rashid/service.py:9`
- `apps/rashid/tools.py:7`
- `apps/skills/extraction.py:45`

The task's list is **accurate but incomplete** — grep also found:
- `apps/intelligence/workflows.py:38,125` (also imports from `ai.bedrock`, inside the *intelligence*
  app itself, which is ironic since intelligence is supposed to be canonical)
- `apps/skills/management/commands/extract_skills_from_jobs.py:15`
- `apps/ai/bedrock.py:6` (the `apps.ai` shim re-exports from the root `ai.bedrock` shim — a shim
  importing a shim)

**NEW ISSUE — second, undocumented shim import path (`apps.ai.bedrock`):** grep also found a
*different* set of files importing `from apps.ai.bedrock import ...` (the `apps`-namespaced shim,
not the root one), which the task's "confirmed accurate" list did not mention:
- `apps/rashid/proactive_service.py:19`
- `apps/career/career_brain_service.py:18`
- `apps/interviews/coding_service.py:15`
- `apps/employers/ranking_service.py:17`
- `apps/career/cv_parser.py:38` (local import inside a method)
- `apps/core/tests/test_comprehensive.py:182`

So there are **two parallel legacy import paths** (`ai.bedrock` and `apps.ai.bedrock`) both still
in active use across 15 non-test files, none of which import `apps.intelligence` directly as the
migration docs prescribe.

**Does the shim actually work / lose functionality?**
Read `apps/intelligence/service.py` (`AIService`, `get_ai_service()`) and
`backend/ai/bedrock.py` (`BedrockService` shim, `apps/ai/bedrock.py` re-export) in full:

- `BedrockService.invoke_model()` (`backend/ai/bedrock.py:43-59`) builds an `LLMRequest` and calls
  `self._ai.generate(request)` where `self._ai` is `apps.intelligence.service.get_ai_service()`
  (`:27-32`) — this is a real, correct delegation, not a stub.
- Feature parity: the shim adds significant business logic (`parse_cv`, `calculate_match_score`,
  `calculate_salary_guidance`, `generate_interview_questions`,
  `evaluate_interview_response`, `rank_candidates_for_job`, plus `_basic_*` local fallbacks) on
  top of `AIService.generate()`. `AIService` itself only provides generic `generate`,
  `generate_with_haiku`, `generate_with_sonnet`, circuit-breaker gating, and per-user daily token
  limiting (`apps/intelligence/service.py:44-111`). None of the CV-parsing / matching /
  interview-question business logic exists in `apps.intelligence` — it lives *only* in the shim.
- **Consequence:** the shim is not just a redirect — it is the actual implementation of these
  higher-level AI features. Callers using `bedrock_service.parse_cv(...)` etc. are calling real,
  working code; they are not calling something that "loses functionality" in the sense of being
  broken. However, this means `apps.intelligence` is *not* actually the single source of truth
  for AI capability — it is only the low-level model-invocation layer, while
  `apps/ai/bedrock.py` + `backend/ai/bedrock.py` retain unique, un-migrated business logic.
  Anyone who "finishes" the migration by deleting the shim (as the migration comment at
  `backend/ai/bedrock.py:8-9` invites: "New code should import from apps.intelligence directly")
  would silently lose `parse_cv`, `calculate_match_score`, etc. unless those methods are ported
  into `apps.intelligence` first. This is a real design debt, not a cosmetic one.
- Bug check: `BedrockService.client` property (`backend/ai/bedrock.py:34-36`) accesses
  `self._ai.plugin._client` — reaches into a private attribute of `BedrockLLMPlugin`
  (`apps/intelligence/bedrock_plugin.py:38-39` `_client`). This works today but is a fragile
  private-attribute reach-through, not a clean interface.

**Verdict:** the shim functions correctly today (no breakage), but (a) 15 files (not 9) still use
the legacy paths across **two different shim import spellings**, (b) the shim contains
unique business logic not present in `apps.intelligence`, so the "consolidation" is not actually
complete — it's a redirect layer sitting in front of code that was never moved.

---

## 3. Profile model consolidation — **PARTIALLY-FIXED / NEW-ISSUE-FOUND** (min_match_score scale fix is correct; "one graph" is not actually enforced — UserProfile is still writable, just not written by app code we found, EXCEPT one real write path was found)

**Migration read — `0003_careerprofile_consolidation_fields.py` (53 lines, read in full):**
Pure `AddField` migration, adds `skills`, `education`, `languages`, `certifications`,
`preferred_type`, `email_alerts`, `cv_uploaded_at` to `CareerProfile`. No data movement, no bugs.

**Migration read — `0004_migrate_userprofile_data.py` (114 lines, read in full):**
`forwards()` iterates `UserProfile.objects.select_related('user').iterator()`, does
`get_or_create(user=up.user)` against `CareerProfile`, and copies: `cv_file`/`cv_uploaded_at`/
`cv_parse_status`, `skills`, `education`, `languages`, `certifications`, `experience_years`,
`current_role`, `portfolio_url`, `desired_roles`→`target_roles` (list-of-dict conversion),
`desired_locations`→`target_locations`, `min_salary`→`target_salary_min` (+currency),
`open_to_remote` (only if `created`), `alert_frequency` (only if still default `'instant'`),
`email_alerts` (unconditional overwrite), `preferred_type`. `backwards()` is a no-op (data stays).

**`min_match_score` scale-mismatch check:** `apps/users/models.py:170-173` defines
`UserProfile.min_match_score` as `IntegerField(default=70)` — a 0-100 scale integer.
`apps/career/models.py:146-149` defines `CareerProfile.min_match_score` as
`FloatField(default=0.6, help_text="...(0-1)")` — a 0-1 scale float.
**Migration `0004` never touches `min_match_score` at all** — it is absent from the copy logic
entirely (confirmed by reading every line of `forwards()`). So the scale mismatch was not "fixed
by dividing by 100" — it was **never migrated**, meaning any pre-existing `UserProfile.min_match_score`
values (e.g., a user who set an alert threshold of 80/100) are silently dropped and the new
`CareerProfile` row keeps the class default of `0.6`. This is **data loss on migration**, not a
correctly-scaled copy. The task's premise ("was it fixed by dividing by 100") is not what
happened — it was omitted, which is arguably worse for existing users' alert preferences but at
least does not introduce a corrupted value (e.g. `70` misread as `70.0` threshold, which would
have blocked all future job alerts). Net effect for users who had customized this field: their
preference is silently reset to default. No crash, no corrupted scale, but a silent regression.

**Is `UserProfile` still a live, independently-written model?**
- `apps/profiles/models.py:10-14` aliases `UserProfile = CareerProfile` for the
  `apps.profiles.models` import path — so any code doing
  `from apps.profiles.models import UserProfile` (confirmed usages in
  `apps/emails/views.py:130,138`, `apps/emails/tasks.py:52,57,143,148,291,298`,
  `apps/emails/matching.py:29,32,33,130,133,134`, `apps/jobs/serializers.py:86,166,182`,
  `apps/rashid/tools.py:33,35,36,98,100,101,191,193,194,263,265,266,329,331,332`) is actually
  operating on **`CareerProfile`**, not the real `apps.users.models.UserProfile` table. Good —
  these are effectively already consolidated via the alias.
- `apps/users/admin.py:21,83-84` aliases `from apps.career.models import CareerProfile as
  UserProfile` and registers the *admin* for `CareerProfile` under the `UserProfile` name — so
  the admin UI is also correctly pointed at the canonical model.
- `apps/users/models.py:112-183` — the real, separate `UserProfile` Django model **still exists**
  with its own table and is still a registered model (used by migration `0004` as the *source*,
  and it's the model backing `apps/users/migrations/0002_userprofile_jobmatchscore.py`).
- **Direct search for any code that still creates/updates `apps.users.models.UserProfile`
  instances found zero results** (`UserProfile.objects.create/update_or_create/get_or_create`
  scoped to the real model — all matches resolve to the `CareerProfile` alias instead). No view,
  serializer, or task under `apps/users/`, `apps/profiles/`, or elsewhere directly targets
  `apps.users.models.UserProfile` for writes anymore.
- **However:** `apps/users/models.py` remains a fully defined, migrated, live Django model with
  its own DB table. It's not deleted, not marked abstract, and nothing prevents new code (or a
  stray shell/admin action) from writing to it independently — the "one graph" guarantee is
  enforced only by *convention* (every current call site happens to import the alias instead),
  not by any structural constraint (no `managed = False`, no deprecation shim raising on
  `.save()`, the model class itself has no runtime warning). This is "papered over," exactly as
  the task suspected: the two models are not actively double-written today, but the underlying
  duplicate table/model is still fully live and nothing stops a regression.

**Verdict:** `min_match_score` scale bug was not fixed by rescaling — it was silently dropped from
migration entirely (both a partial fix and a new, smaller data-loss issue). No current code path
writes to `apps.users.models.UserProfile` directly anymore (good — no active dual-write found),
but the model is still a live, undeprecated, unguarded duplicate — the "one graph" violation is
structurally unresolved, just currently unexercised by convention.

---

## 4. Search app duplicates — **NOT-FIXED** (both members of every pair are live imports; nothing is actually dead — but the two implementations have DIVERGED, which is worse than simple duplication)

| Pair | services.py / service.py | postgres_plugin.py (root vs plugins/) | typesense_plugin.py (root vs plugins/) |
|---|---|---|---|
| Root file | `apps/search/services.py` — 9-line back-compat shim, imports `SearchService`/`get_search_service` from `.service` and instantiates `search_service = get_search_service()` | `apps/search/postgres_plugin.py` — 340 lines, implements `SearchPlugin` from `apps/search/interfaces.py`, method signature `search(query, filters, page, page_size, sort_by, sort_order, facets)` returning plain dicts | `apps/search/typesense_plugin.py` — 495 lines, same `interfaces.SearchPlugin` ABC, dict-based |
| Plugins file | `apps/search/service.py` — 137 lines, real `SearchService` class, imports `TypesenseSearchPlugin`/`PostgresSearchPlugin` from `.plugins.*` | `apps/search/plugins/postgres_plugin.py` — 181 lines, implements a **different** `SearchPlugin` base from `.base` (dataclass-based `SearchQuery`/`SearchResponse`/`SearchResult`/`FacetCount`) | `apps/search/plugins/typesense_plugin.py` — 227 lines, same `.base` dataclass interface |

**Real usage — grep confirms BOTH are imported in different parts of the same codebase:**
- `services.py`/root `postgres_plugin.py`/root `typesense_plugin.py` (dict-interface family) are
  used by: `apps/search/views.py:15`, `apps/search/tasks.py:12,96`, `apps/search/signals.py:12`,
  `apps/search/management/commands/sync_search.py:15`, `apps/vectors/views.py:15`.
  `apps/search/qdrant_plugin.py:13` also imports `apps.search.interfaces.SearchPlugin` (the same
  family), and `apps/scraper/pipeline/__init__.py:21` imports `apps.search.embeddings` (part of
  this family).
- `service.py`/`plugins/postgres_plugin.py`/`plugins/typesense_plugin.py` (dataclass-interface
  family) are used by: `apps/search/management/commands/sync_typesense.py:8`,
  `apps/intelligence/agent.py:116`, `apps/intelligence/tools.py:168`, and `service.py` itself
  wires `.plugins.typesense_plugin`/`.plugins.postgres_plugin` internally
  (`apps/search/service.py:7-8`).

**This is not simple dead-code duplication — it's a live fork.** Two entirely separate
`SearchPlugin` type hierarchies (`apps/search/interfaces.py`'s ABC vs `apps/search/plugins/base.py`'s
dataclass-based ABC) coexist, each with its own Typesense and Postgres implementation, each wired
to different call sites (`views.py`+`tasks.py`+`signals.py` on one side; `sync_typesense`
management command + `apps/intelligence/agent.py`/`tools.py` on the other). Neither family is
"the dead one" — both are actively imported and would execute in production. This means:
- `sync_search` (root family) and `sync_typesense` (plugins family) management commands populate
  Typesense using **two different schemas/indexing paths** that could drift out of sync.
- The AI agent (`apps/intelligence/agent.py`, `tools.py`) uses the `service.py` implementation
  while the public search API (`views.py`) uses `services.py` → same collection name (`"jobs"`)
  but potentially different trust-score enforcement logic (`services.py`'s `SearchService` has an
  explicit `_enforce_trust_score_filter` at `apps/search/service.py:123-127`, but this is the
  **`service.py`** file, not `services.py`'s dict family — the dict-family `TypesenseSearchPlugin`
  in `typesense_plugin.py` enforces its own threshold via `self.trust_score_threshold` at
  `apps/search/typesense_plugin.py:33-35`). Both enforce it, independently, which is fragile but
  not currently broken.

**Recommendation (not yet done in the repo):** pick one interface family (the dataclass-based
`plugins/` family looks more actively maintained — it's what `apps/intelligence` uses and has
the `_enforce_trust_score_filter` MUST-filter comment), migrate `views.py`/`tasks.py`/`signals.py`/
`sync_search` command to it, and delete `apps/search/services.py`, `apps/search/postgres_plugin.py`,
`apps/search/typesense_plugin.py`, `apps/search/interfaces.py`, and `apps/search/qdrant_plugin.py`
(the last is orphaned — see item 5). Currently **none of them are safe to delete without a code
change**, because both families have live callers.

---

## 5. Vector store consolidation — **PARTIALLY-FIXED** (pgvector is correctly wired as canonical; Qdrant infra/deps/code remain but the Qdrant *plugin path used by the canonical VectorService* is genuinely dead — however a DIFFERENT, still-reachable Qdrant path exists elsewhere)

**Canonical vector service:** `apps/vectors/service.py:36-41` — `VectorService.vector_plugin`
property hardcodes `PgVectorPlugin()` with comment "pgvector is the canonical store." No branch,
no settings flag, no fallback to Qdrant. `apps/vectors/plugins/qdrant_plugin.py` (271 lines) is a
full `qdrant_client`-based implementation, but **grep confirms it is never imported or
instantiated anywhere in the codebase** (only self-referential — the class defined there is not
referenced by any other file). This part of the consolidation is real: the intended
canonical/production vector path (`get_vector_service()` → `VectorService.vector_plugin`) is
100% pgvector, and the equivalent Qdrant plugin is orphaned dead code.

**However, Qdrant is NOT fully decommissioned elsewhere:**
- `docker-compose.yml:56-71` still defines and starts a `qdrant` service, and the `backend`
  service `depends_on: qdrant: condition: service_healthy` (`:94-95`) — **the app container
  will not start unless Qdrant is healthy**, even though nothing in the canonical vector path
  uses it.
- `apps/search/embeddings.py` (`EmbeddingService`, 317 lines) is a **second, separate**
  Qdrant-backed embedding pipeline (lazy `qdrant_client.QdrantClient`, `store_embedding`,
  `search_by_embedding`, etc.) that is imported live by `apps/scraper/pipeline/__init__.py:21`
  (re-exported as part of the pipeline's public API — `embedding_service`, `EmbeddingService` in
  `__all__` at line 41) and by `apps/search/qdrant_plugin.py:15` (`QdrantSearchPlugin`, which
  itself is dead per item 4's usage grep, but `embeddings.py`'s `embedding_service` singleton and
  its module are still importable/imported by the scraper pipeline package).
- Direct usage check: no call site anywhere in `apps/` actually invokes
  `embedding_service.store_embedding(...)`, `.generate_embedding(...)`, `.batch_store_embeddings(...)`
  or `.search_by_embedding(...)` (all zero hits) — so while the module is imported (keeping Qdrant
  a live dependency at import time, and requiring `qdrant_client` to be installed and reachable
  for `apps.scraper.pipeline` to import cleanly), its methods appear to be unused in practice
  too. This is dead-weight rather than an active second data path.
- `apps/career/services.py:28,129` references `QdrantService()` (capital S, no "Search"/"Embedding"
  qualifier) — **this class does not exist anywhere in the codebase** (confirmed by grep — the
  only two hits are the two instantiation call sites). `apps/career/services.py` is therefore
  entirely broken/uncallable code; further confirmed that nothing imports
  `apps.career.services` anywhere in the tree, so it is unreachable dead code that would raise
  `NameError` if ever executed.
- `apps/monitoring/views.py:66` also does `from qdrant_client import QdrantClient` for a health
  check — consistent with the docker-compose service still being expected to exist.

**Verdict:** The *primary* consolidation claim (pgvector is the default/canonical backend for
`apps.vectors`) is true and verified. But "Vector consolidation" as a program-level claim is only
partially done: Qdrant remains a required, health-gated Docker dependency, a second Qdrant-backed
embedding module (`apps/search/embeddings.py`) still exists and is still imported (though
apparently unused at the call level), a dead Qdrant search plugin exists in two places
(`apps/search/qdrant_plugin.py`, `apps/vectors/plugins/qdrant_plugin.py`), and there's a
broken reference to a nonexistent `QdrantService` class in unreachable dead code
(`apps/career/services.py`). None of this is wired into the live request path, but none of it
has been removed either — infra and code cleanup did not follow the settings-level consolidation.

---

## 6. Dead dependencies — **VERIFIED-FIXED**

- `apps/requirements/base.txt` (read in full, 83 lines): **no** `apache-age-python`, `pytesseract`,
  or `PyPDF2` entries. Confirmed removed; only historical mentions remain in `.md` docs
  (`DEPLOYMENT_GUIDE_PHASE1.md`, `PHASE1_DEEP_CHECK_REPORT.md`, `PHASE1_COMPLETION_SUMMARY.md`,
  `PHASE_2A_*.md`, `apps/skills/README.md`) and none of those are executed.
- OCR replacement: `easyocr==1.7.0` is present (`requirements/base.txt:74`) and actually used —
  `apps/profiles/cv_parser.py:136-184` (`EasyOCRParserPlugin.extract_text`) calls
  `import easyocr` / `easyocr.Reader(['en'])`. This is the correct, working replacement for
  `pytesseract`.
- **`pypdf` was NOT added, and is not needed** — the task's premise here does not match the code.
  `requirements/base.txt` has no `pypdf` entry, and grep for `pypdf`/`PyPDF2` across
  `backend/apps` returns zero hits. The PDF text-extraction path
  (`apps/profiles/cv_parser.py:50-101`, `DoclingParserPlugin`/`PdfplumberParserPlugin`) uses
  `docling==2.5.0` (primary, with pdfplumber fallback) and `pdfplumber==0.11.0` directly — neither
  is `PyPDF2` nor `pypdf`. There is a second, near-duplicate CV parser at
  `apps/career/cv_parser.py:45-101` that also uses `pdfplumber` directly (no `pypdf`/`PyPDF2`
  anywhere). So: PyPDF2 removal is confirmed, but there is no `pypdf` replacement in this codebase
  — `docling`/`pdfplumber` fully cover that role and both are correctly imported/used. Treat this
  sub-claim in the task as based on a stale assumption; nothing to fix.

---

## 7. Skills graph — **VERIFIED-FIXED**

`apps/skills/graph.py` (202 lines, read in full): the module docstring states
"Queries the skill knowledge graph using standard PostgreSQL recursive CTEs on the
skills_relationship adjacency table. No external graph extensions required." Confirmed in code:
- `find_related_skills()` (`:28-68`) and `get_skill_distance()` (`:111-149`) both use
  `WITH RECURSIVE ...` raw SQL against `skills_skillrelationship`, executed via
  `django.db.connection.cursor()` (`:22-26`) — plain PostgreSQL, no AGE/Cypher.
- No occurrence anywhere in `apps/skills/graph.py` of `age`, `cypher`, `ag_catalog`,
  `load 'age'`, or any Apache AGE API. `find_skill_path`, `get_skill_hierarchy`,
  `get_occupation_skills`, `get_career_paths` all use plain Django ORM queries
  (`SkillRelationship.objects.filter(...)`, `Skill.objects.get(...)`, etc.), not graph-extension
  calls.
- Cross-checked `requirements/base.txt:57` comment: "# Graph queries use recursive CTEs (no
  external extension needed)" — consistent with the code. No `apache-age-python` dependency
  anywhere (see item 6).

Fully replaced as claimed — no remaining AGE/Cypher dependency.

---

## 8. Source Registry + redbeat — **PARTIALLY-FIXED** (Source Registry model exists with the exact fields named; redbeat was NOT adopted — django-celery-beat's DatabaseScheduler is used instead)

**Source Registry model:** `apps/jobs/models.py:80-149` — `class Source(UUIDModel)` includes
exactly the fields the task asked about, confirmed field-by-field:
- `is_active` (`:94`) — the closest analogue to `is_enabled` (no field literally named
  `is_enabled` exists on `Source`, but `is_active` serves the identical toggle purpose and is
  used that way in `apps/jobs/admin.py:42` list_display/list_filter).
- `last_run_at` (`:115`) — present exactly as named.
- `last_run_status` (`:116-125`, choices `never/running/success/failed`) — serves the role of
  `last_success_at` (there is no separate timestamp-only `last_success_at` field; status +
  `last_run_at` together cover it, but a query for "last time this source succeeded" would need
  to be derived, not directly queried).
- `error_count` (`:137`) — serves the role of `consecutive_failure_count`, but note: grep of
  `apps/scraper/tasks.py` and `apps/scraper/orchestrator.py` (both reference `Source`/
  `PipelineHealth` `last_run_at` extensively) did not show explicit reset-to-zero-on-success logic
  for `error_count` in the code paths read — so whether it is truly "consecutive" (reset on
  success) vs. a monotonically increasing lifetime counter needs a dedicated read of
  `apps/scraper/tasks.py`/`orchestrator.py` full bodies to confirm; not verified either way here.
- Also present: `scraper_class`, `schedule_cron`, `requires_playwright`, `jobs_found_last_run`,
  `jobs_added_last_run`, `ats_platform`, `last_error` — a materially richer registry than the bare
  minimum asked about. `apps/jobs/admin.py:37-51` (`SourceAdmin`) exposes it in Django admin.

So a genuine Source Registry model exists, with equivalent (if differently named) fields for 3 of
4 requested; `is_enabled` specifically does not exist as a field name (use `is_active`), and
`last_success_at`/`consecutive_failure_count` are approximated by `last_run_status`/`error_count`
rather than implemented literally as named.

**redbeat:** `requirements/base.txt` (full read) has **no** `celery-redbeat`/`redbeat` entry.
Grep for `redbeat`/`RedBeat` across the entire `backend/` tree returns zero hits. Celery Beat
scheduling instead uses `django-celery-beat`'s `DatabaseScheduler`
(`config/settings/base.py:312` — `CELERY_BEAT_SCHEDULER =
'django_celery_beat.schedulers:DatabaseScheduler'`; also wired in `docker-compose.yml:124` and
`DEPLOYMENT_GUIDE_PHASE1.md`/`QUICK_DEPLOY.sh` systemd unit commands). This is a legitimate,
working scheduler choice, but it is **not** redbeat — the task's premise that redbeat might have
been adopted is not borne out; the project uses the Django-DB-backed scheduler exclusively and
always has (no evidence any redbeat migration was ever started).

---

## Summary Verdict Table

| # | Area | Verdict |
|---|---|---|
| 1 | SSRF fix completeness | **PARTIALLY-FIXED** — common_crawl.py gaps confirmed exactly as hypothesized; broader sweep found unguarded raw HTTP calls on attacker/DB-influenced URLs in `apps/verification/tasks.py`, `apps/employers/domain_verification.py`, `apps/verification/stages/freshness_checker.py` (the last also disables TLS verification), plus `apps/intelligence/crawl4ai_extractor.py` and `adaptive_scraper.py` |
| 2 | AI layer consolidation | **PARTIALLY-FIXED** — shim delegates correctly and works, but 15 files (not 9) still use it across TWO different legacy import paths (`ai.bedrock` and `apps.ai.bedrock`), and the shim holds unique business logic (`parse_cv`, match scoring, interview Qs) never ported into `apps.intelligence` |
| 3 | Profile model consolidation | **PARTIALLY-FIXED** — `min_match_score` was never migrated (silently dropped, not rescaled); no current code writes to the real `UserProfile` model directly (good), but the duplicate model/table is still live and structurally unguarded — "one graph" is convention-only, not enforced |
| 4 | Search app duplicates | **NOT-FIXED** — both files in every pair (`services.py`/`service.py`, root vs `plugins/` postgres+typesense) are live, actively-imported, and have diverged into two parallel `SearchPlugin` type systems with different callers; nothing is safely deletable as-is |
| 5 | Vector store consolidation | **PARTIALLY-FIXED** — pgvector is correctly hardcoded as canonical in `apps/vectors/service.py`; but Qdrant remains a health-gated required Docker service, a second Qdrant embedding module (`apps/search/embeddings.py`) is still imported (if unused at call-level), two dead Qdrant plugin files exist, and unreachable code (`apps/career/services.py`) references a nonexistent `QdrantService` class |
| 6 | Dead dependencies | **VERIFIED-FIXED** — apache-age-python/pytesseract/PyPDF2 confirmed absent from requirements and code; easyocr correctly replaces pytesseract; note `pypdf` was never added and isn't needed (docling+pdfplumber cover PDF parsing) — task's `pypdf` premise doesn't match reality |
| 7 | Skills graph | **VERIFIED-FIXED** — `apps/skills/graph.py` uses pure recursive CTEs via raw SQL/ORM; zero AGE/Cypher references anywhere in the file or its dependency chain |
| 8 | Source Registry + redbeat | **PARTIALLY-FIXED** — `Source` model (`apps/jobs/models.py`) is a real registry with equivalent fields (`is_active` for `is_enabled`, `last_run_status`+`last_run_at` for `last_success_at`, `error_count` for `consecutive_failure_count`, unconfirmed reset-on-success semantics); redbeat was never adopted — `django_celery_beat.DatabaseScheduler` is the actual (working) scheduler |

## New issues found beyond the task's premises

1. **`apps/career/services.py` is entirely dead/broken code** — every method references a
   `QdrantService` class that does not exist anywhere in the codebase (`NameError` if executed).
   Confirmed unreachable (nothing imports `apps.career.services`), so it's a latent landmine, not
   an active bug, but should be deleted or fixed.
2. **`apps/verification/stages/freshness_checker.py:44-46`** calls `httpx.get(url, ...,
   verify=False)` — this both bypasses SSRF protection AND explicitly disables TLS certificate
   verification, which is a stricter regression than the other unguarded-request findings.
3. **Two parallel legacy AI-shim import spellings** (`ai.bedrock` vs `apps.ai.bedrock`) are both
   still live, doubling the migration surface the task described.
4. **Two parallel `SearchPlugin` interface hierarchies** (`apps/search/interfaces.py` vs
   `apps/search/plugins/base.py`) are both live and diverging, not just duplicated files with one
   dead — this is worse than simple dead-code duplication because behavior can silently drift
   between the two search paths (public API vs. AI agent tooling).
