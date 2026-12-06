# Feature inventory (spec 10 task 1)

Source of truth: `docs/go-live/feature_inventory.json` (machine-readable). Helper: `backend/apps/core/go_live.py`.
Gate test: `backend/apps/core/tests_go_live_registry.py::test_every_surface_maps_to_a_catalogue_feature`
(`xfail(strict=False)`; the owner removes the mark at the gate).

Built on base `7c3a59b` from: the Django URL resolver (560 patterns), `frontend/src/App.tsx` (63 routes),
`config/celery.py` beat (27 tasks incl. flag-gated), `AI_TASKS` (7 gateway tasks), `UserNotification.TYPE_CHOICES`
(12 types) and `browser-extension/` (5 scripts plus manifest).

Result: every route, beat task, AI task, notification type and extension file maps to exactly one inventory entry
(`unmapped_*` helpers return empty lists). The gaps are between the inventory and the catalogue.

## Catalogue used

`docs/kiro-plan/pricing/pricing_catalog.yaml` (34 feature keys). The `payments.Feature` model from spec 07 is read first
when it exists and has rows; it is not on this base. The test therefore reads the yaml today and the DB later.

## Gap 1: features that exist in code but not in the catalogue (11) - CLOSED by spec 07 catalogue completion

All 11 are now in `pricing_catalog.yaml`, in `catalogue_labels.NEW_FEATURES` (type, period, EN and AR label) and in
payments migration 0008 (get_or_create, no price or Package touched). The seed assigns them to `individual-pro` and
`individual-plus` as disabled (false or 0). Nothing is added to `individual-free`, and `career_brain` (enum, no
disabled value) and `billing_checkout` are left unassigned: the owner decides, see the list below.

Owner decisions needed: which of the 11 are free today and should be included in `individual-free` (and at what limit);
what the paid plans get for each (all are disabled now, so turning `entitlements_enforced` on would block paying users
from them); the `career_brain` level per plan; whether `billing_checkout` is always on.

Original list. Each needed a catalogue entry with package values (spec 07 owns the yaml and seed; this task does not edit them).
Proposed type in brackets.

| Key | What it is | Proposed type | Kill switch today |
|---|---|---|---|
| `semantic_search` | vector and similar-job search | bool | flag `search_semantic` |
| `companies_directory` | company list and profiles | bool | none |
| `cover_letters` | AI cover letters | limit per month | none |
| `resume_builder` | resume builder and export | limit (documents) | none |
| `ats_score` | ATS score check | limit per month | none |
| `career_brain` | career brain | enum basic/full | flag `ai_career_brain` |
| `career_goals` | goals, milestones, learning plan | bool | none |
| `rashid_assistant` | Rashid chat (spend is covered by `ai_credits`) | bool | none |
| `notification_center` | in-app notifications and preferences | bool | flag `notification_center` |
| `portfolio_analysis` | GitHub and portfolio analysis | limit per month | flag `portfolio_analysis` |
| `billing_checkout` | checkout, wallet, history | bool, always on for paying users | `PAYMENTS_ENABLED` |

`profile_visibility_boost` is in the catalogue and is now mapped to `career/discoverability`, so it is not a gap.

## Gap 2: catalogue keys with no surface found in code

Status: **planned**. `payments.Feature` has no status field, so the catalogue marks them in `description`
("Planned: ...", from `catalogue_labels.PLANNED_NOTES`, set by the seed and migration 0008 on blank descriptions only).
They stay in the catalogue and are not counted as unwired.

| Key | Note |
|---|---|
| `ai_credits` | spend limit, enforced inside the AI gateway (spec 07 task 8), not a route |
| `cv_profiles` | number of CVs; limit applies to `resume/resumes`, not a separate route |
| `featured_jobs` | no UI or endpoint found; employer job boost not built |
| `priority_support` | no UI or endpoint found; needs an owner decision (what support, who answers) |

## Admin features (not sellable)

Eight `admin_*` entries (users and security, catalogue and flags, content and data, AI control, operations, finance, legal)
are staff-only. They are controlled by RBAC and MFA, not by packages, so they are exempt from the catalogue.

## Always-on infrastructure (exempt)

`identity_account`, `legal_public`, `marketing_site`, `platform_plumbing`. Listed with a reason in the JSON.

## Surfaces without an admin control or kill switch (input to task 4)

Features with `flag: null` in the JSON have no kill switch yet: `companies_directory`, `cover_letters`, `resume_builder`,
`ats_score`, `career_goals`, `rashid_assistant`, and most individual features. Task 4 adds the switch through the catalogue
`enabled` field once spec 07 lands.
