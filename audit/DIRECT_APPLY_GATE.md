# Direct apply gate: every path that returns or sends an apply URL

Rule (ground rules): a user is shown an apply URL only when the job has a verified direct link, is open, and the
final host is not a blocked aggregator. One helper decides it: `Job.can_apply_direct` / `Job.public_apply_url`
(`backend/apps/jobs/models.py`), and `safe_apply_url` / `clean_indexed_apply_url` in `backend/apps/jobs/apply_gate.py`
for code that holds a search hit or a plain object. Tests: `backend/apps/jobs/tests_direct_apply_gate_paths.py`
(table of linkedin, indeed, wuzzuf, bayt jobs flagged verified, plus an unverified employer URL).

| # | Path | Where | Verdict |
|---|------|-------|---------|
| 1 | Job list (public, saved) | `apps/jobs/serializers.py:111-123` (only `can_apply_direct`; `source_url` is null unless `sources.manage`, `:79-94`) | Pass |
| 2 | Job detail | `apps/jobs/serializers.py:199` (`public_apply_url`), `:211-214` | Pass |
| 3 | Similar jobs | `apps/jobs/views.py` SimilarJobsView, uses the list serializer | Pass |
| 4 | Apply click response | `apps/jobs/views.py:716` (`public_apply_url`) | Pass |
| 5 | Search index document (Typesense) | `apps/search/document.py:55-59` | Fixed: was "verified" only, an aggregator host marked verified was indexed. Now `safe_apply_url` |
| 6 | Search results, Postgres plugin | `apps/search/plugins/postgres_plugin.py:188` | Fixed: same gap; raw `source_url` also removed from the hit data |
| 7 | Search results API | `apps/search/serializers.py:98-101` | Fixed: an index can be stale, so a blocked host is dropped when read back |
| 8 | Semantic search, similar (vectors) | `apps/vectors/views.py`, `plugins/pgvector_plugin.py` return job ids and the list serializer | Pass (no apply field) |
| 9 | Recommendations, grouped ("ready to apply") | `apps/search/recommendation_engine.py`, `apps/search/grouped.py:33` (`can_apply_direct`) | Pass |
| 10 | Matching engine, match explanation | `apps/matching/engine.py` | Pass (no URL) |
| 11 | Onboarding "daily picks" report | `apps/career/onboarding_service.py:150-157` | Pass, tightened to `public_apply_url` |
| 12 | CV vs job match report | `apps/career/cv_job_match_service.py:53` | Fixed: was "verified" only. Now `safe_apply_url` |
| 13 | Quick-apply prepare (assisted apply) | `apps/employers/quick_apply_service.py:86-93,210` | Pass (`public_apply_url`) |
| 14 | Extension profile, confirm, pending endpoints | `apps/accounts/views.py` ExtensionProfileView, `apps/jobs/views.py` confirm and pending views | Pass (no job URL in any of them) |
| 15 | Rashid tools and replies | `apps/intelligence/tool_registry.py:171-206` (search tool prints title, company, location, id), `apps/rashid/service.py`, `proactive_service.py` | Pass (no URL emitted) |
| 16 | Job alert and win-back emails, notifications | `apps/emails/tasks.py:129` (E-Career page `/app/jobs/<slug>`), `apps/analytics/winback.py`, `apps/notifications` | Pass (internal page link only) |
| 17 | Employer dead-link email | `apps/emails/tasks.py:272-307`, templates `employer_url_dead.*` | Pass (employer's own URL, sent to that employer) |
| 18 | JSON-LD (frontend) | `frontend/src/hooks/use-seo.ts:36` | Pass (no apply or source URL) |
| 19 | Sitemap | `apps/jobs/sitemaps.py` | No apply URL. Separate defect, see below |
| 20 | Employer-facing job views | `apps/employers/serializers.py:124-141`, `views.py:566` | Pass: the employer sees the URL they entered themselves, never candidate-facing |
| 21 | Admin views, CSV import/export, template | `apps/jobs/resources.py`, `template_views.py`, JobWriteSerializer | Out of scope (staff only, `IsAdminRole`) |
| 22 | Scraper, verification, analytics counts | internal | Out of scope (no user-facing URL) |

## Fixed in this change
Paths 5, 6, 7, 12 trusted the `apply_url_verified` flag alone. A job whose verified flag was set while its host was a
blocked aggregator, or that was closed, could still hand out its URL. They now use the same gate as the job page.

## Not fixed
- **Sitemap (path 19):** `JobSitemap.location` calls `reverse('job-detail')`, but the route is named
  `jobs:job-detail`, so `sitemap.xml` raises `NoReverseMatch`. It leaks nothing, but the sitemap is broken, and the
  target should be the page `/app/jobs/<slug>` rather than the API route. `apps/jobs/sitemaps.py` is not in this
  package's ownership; needs an owner decision on the public page URL.
- **Typesense `source_url`:** the field is still stored in the index document (the schema requires it) but no
  serializer returns it, and the test checks the API output.
