# Design

**Presentation is data.** New `PlanPresentation` (plan, tagline_en/ar, badge, badge_reason, highlights JSON) and `FeaturePresentation` (feature, group, sort, public_label_en/ar, help_en/ar, `when_off`: `hide` or `coming`). Draft and published versions follow the pattern of `core.models_cms` so preview, schedule and rollback already have a model to copy.

**Readiness (R2).** `payments/sellable.py`: `state(feature_key)` returns `live`, `partial`, `off`. It reads the go-live registry (`core/go_live.py`, `feature_admin_map.py`) and the switch. `catalogue_views.build` drops or marks lines. Add the switch state to the cache key so turning a feature off updates the page within 60 seconds.

**Matrix changes.** Reuse `admin_matrix` and `clean_value`. Add "impact" to the save step: count of subjects whose effective value falls, from `entitlements.resolve` on a sample or a set query, never a per-user loop.

**New feature keys** (labels, map, inventory and seed through the existing commands): `job_tracks`, `match_reason_views`, `job_alerts_count`, `daily_plan_size`, `application_desk`, `follow_up_messages`, `interview_company`, `profile_bilingual`, `profile_viewers`, `credits_rollover`, `early_access`, `chance_filter`. Do not change the type of an existing key; `match_explanation` stays a switch and the new monthly count sits beside it.

**Rollover.** At period change, move min(unused, plan cap) into a one-period grant with source `rollover`. Credits are used in this order: rollover, plan, add-on.

**Self-approval.** Extend `core/approvals.py` with a per-action option `solo_after_delay` that applies only when the count of eligible approvers is 1 at decision time. Refunds and mass grants do not get this option.

**Switches.** `pricing_home_section`, `plans_v2`, `pricing_moments` (all OFF). Price values enter as **suggested**, waiting for the owner's approval in the admin. Never write an approved price in a migration again.
