# Design — 04 Candidate & Company Administration

- Admin modules: `admin/users`, `admin/companies`, `admin/jobs`, `admin/cms` in the shell from spec 01.
- Reuse domain services (`apps/profiles`, `apps/career`, `apps/employers`, `apps/jobs`) — admin views call the same services the product uses; no duplicated business logic.
- CMS: `core.CmsBlock(page, key, locale, content_json, version, status, publish_at)` + `CmsVersion`; frontend landing components read blocks with a static fallback (current content) so nothing breaks if a block is missing.
- Company verification: `employers` app request_verification flow + admin queue; evidence stored; audited decision.
