# Design
**Model.** Reuse the CMS version flow. New `ContentItem` (type, slug, role, city, company, status, reviewer, reviewed_at, refresh_at) with body blocks as JSON validated per type, and `ContentFact` (key, query name, params) resolved at render with cache. Allowed queries are a fixed list in code: `open_jobs`, `top_requirements`, `pay_range`, `hiring_companies`, `reply_rate`. No free SQL.

**Pages.** `/roles/:slug`, `/roles/:slug/:city`, `/interview/:role`, `/cv-examples/:role`, `/safety`, `/market`. Head tags and structured data through `core/seo_head.py`; Arabic and English get separate URLs with correct `hreflang`. Today both languages point to the same URL in `seo_head.py`; fix that here for the new pages and propose the fix for old ones.

**Pipeline.** Keep `ContentPipeline` as the drafting step behind the gateway, with the type's schema as the required output and a checker: every number must be a `ContentFact`, no company claim without a record, reading level, no copied text (shingle check against job text and earlier items).

**Role list.** Take the first 30 roles from our own data: most open jobs in Egypt, Saudi Arabia and the Emirates, then most searches with few results. Do not choose by opinion.

**First set.** 30 role pages, 10 interview sets, 10 CV examples, 8 scam patterns, 1 restart series, 1 market note. Kiro prepares structure and drafts; publishing waits for the owner or a named reviewer.

**Retrieval.** Approved items feed Rashid's knowledge base through the existing build command. Rashid quotes the item and links to it.

**Switch.** `content_hub` (OFF); each item also has its own status.
