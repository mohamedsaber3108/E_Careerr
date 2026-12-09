# Admin control plane checklist (Django admin at /admin/)

> **Superseded for status.** The Status column and the Counts below were written at `0da0119` and `9792555`. Most rows
> marked "Not done" were built afterwards (user 360, exports, roles scopes, dunning, disputes, report PDF, WebAuthn and
> others). The current row-by-row status on main `7c884d8` is in `audit/FINAL_GAP_AUDIT.md`. Use that file, not the counts here.

Branch `ecareer/feat-admin-cp-report`, base `0da0119`. Every row was checked by reading the code on this branch. No report was trusted.

Method and limits:

- **Done** means the screen or rule exists in the Django admin AND a named test file proves it. I read the test names and the code they exercise. I did not run the tests for this report (the shared test lock `/tmp/usam-test.lock` read `busy`), so a test result is "present", not "re-run".
- **Not done** always names the exact gap. Two kinds are marked: `Not done (untested)` means the screen is built but no test proves it. Other `Not done` rows are missing features. A row that waits on an active task names it: U9 (user 360, company 360, saved views, export governance), A2 (grants add-ons and segments), A3 (bulk coupons, manual referral reward), A5 (page gates), A6 (look and feel), A7 (every-screen role test).
- Sources: `.kiro/specs/01`, `01b`, `04`, `07`, `08`, `09`, `10` `requirements.md`, and master spec sections 3-11, 13, 17-21, 23, 26, 29.2. Excluded as ordered: sections 12, 14, 15, 16 and 5.4 (cross-product identity, per spec 01). `.kiro/steering/12-admin-frontend.md` does not exist on this branch (`.kiro/steering/` is absent), so there are no rows for it; see row ST-1.
- Not rows: requirements with no admin surface (09 R2.1 cookie auth, R2.2 CI scanners, R3 voice, R4 release; 07 R2.1/R2.2 engine internals, R5.1-5.4/5.6/5.8 checkout flow, R7 pricing page; 10 R4.4 test suites; 04 R5 feature upgrades) are product or pipeline work, not admin screens. They are listed once at the end, uncounted.

Test files used as evidence (all under `/home/ec2-user/worktrees/ecadm/report/backend/`):

| Short | File |
|---|---|
| OPS | `apps/core/tests/test_admin_cp_ops.py` |
| SEC | `apps/core/tests/test_admin_cp_sec.py` |
| PPL | `apps/accounts/tests/test_admin_cp_people.py` |
| CMS | `apps/analytics/tests/test_admin_cp_cms.py` |
| AI | `apps/intelligence/tests/test_admin_cp_ai.py` |
| JOBS | `apps/jobs/tests/test_admin_cp_jobs.py` |
| MX | `apps/payments/tests/test_admin_cp_matrix.py` |
| PAY | `apps/payments/tests/test_admin_cp_pay.py` |
| EVERY | `apps/payments/tests/test_admin_controls_every_feature.py` |

## Totals

See the "Counts" section at the end.

## Spec 01: admin foundation

| ID | Requirement | Where it lives (Django admin) | Status | Evidence or exact gap |
|---|---|---|---|---|
| 01-1.1a | Sidebar grouped by area | Sidebar `sidebar_navigation()` in `apps/core/admin_upgrade.py`, 8 areas | Done | PAY `test_sidebar_has_the_payments_pages`; AI `test_pages_open_for_ai_config_role_and_are_listed_in_the_sidebar`; OPS `test_the_dead_sidebar_block_is_gone` |
| 01-1.1b | Global search and Ctrl/Cmd+K palette | Unfold `COMMAND` setting, `config/settings/base.py:514` (`search_models: True`) | Not done (untested) | Built by the Unfold theme. No test opens the palette or checks that results respect the role (also master 26). |
| 01-1.1c | Environment badge | `config/admin_dashboard.py:103` `environment_callback`, `UNFOLD["ENVIRONMENT"]` | Not done (untested) | No test of the badge. |
| 01-1.1d | Notification bell | `templates/admin/base_site.html`, `apps/core/static/admin_brand/shell.js`, `apps/core/admin_shell.py` `summary` | Done | SEC `test_header_has_bell_approvals_and_chat_drawer`, `test_summary_counts_unread_and_pending_for_a_permitted_role`, `test_summary_hides_what_the_role_cannot_see_and_refuses_non_staff` |
| 01-1.1e | Approvals inbox in the header | Same header, links to `/admin/core/approvalrequest/` and `/admin/ops/approvals/` | Done | SEC tests above; OPS `test_queue_shows_context_and_a_second_person_approves` |
| 01-1.1f | Docked AI chat slot | Drawer in `base_site.html`, POST `/admin/shell/copilot/` (`admin_shell.copilot`) | Done | SEC `test_copilot_bridge_uses_the_existing_endpoint_and_checks_role_and_flag`; `apps/intelligence/tests_admin_agent.py::test_chat_passes_page_context_and_returns_the_approvals_the_run_filed` |
| 01-1.1g | Dark / Light mode | Unfold theme switch | Not done | The switch is Unfold's own and is untested. The choice is not saved on the admin profile: `StaffUiPreference` (`apps/core/ui_preferences.py`, flag `admin_ui_preferences`) is only used by the old API, no Django admin template reads it. |
| 01-1.1h | Arabic / English with real RTL | `apps/core/admin_locale.py`, `backend/locale/ar/LC_MESSAGES/django.po`, `apps/core/admin_labels_ar.py` | Done | OPS `test_pages_render_in_arabic`; `apps/accounts/tests_mfa_admin_enrol.py::test_pages_render_in_arabic_with_rtl`; `apps/core/tests/test_admin_ar_catalogue.py`; `test_admin_labels_ar.py` |
| 01-1.2 | A module shows only when flag on AND role holds the code AND health probe passes | `module_visible` and `gate_page` in `apps/core/admin_shell.py:36-79` | Not done (task A5) | The helper exists and is tested (SEC `test_page_gate_needs_flag_code_and_probe`, `test_gate_decorator_maps_reasons_to_404_403_503`), but no page or sidebar entry uses it (grep: only `admin_shell.py` and its test). The sidebar checks the role code only. |
| 01-1.3 | Split the old `AdminDashboard.tsx` into modules | `/admin/console*` redirects to `/admin/` (`config/urls.py:22-25`) | Not done (untested) | React console removed, Django admin replaces it. No test covers the redirect. |
| 01-2.1a | Permission catalogue with AR/EN descriptions | `/admin/ops/permissions/`, `apps/core/rbac.py` `PERMISSIONS` (33 codes), `PERMISSION_LABELS_AR` | Done | OPS `test_catalogue_lists_every_code_and_holder_lookup_names_the_super_admin` |
| 01-2.1b | Permission = resource x action x scope (`jobs.publish.all`, `payments.refund.lt_threshold`, `sources.run.assigned`) | `apps/core/rbac.py` | Not done | Codes are `resource.action` only. No scope part, no amount threshold, no "assigned" scope. |
| 01-2.2 | Create, clone, version, expire custom roles; "what can this role do"; "who has this permission" | `/admin/ops/roles/`, `/admin/ops/permissions/?code=...`, `/admin/core/customrole/` | Done | OPS `test_create_clone_version_and_preview_a_custom_role`, `test_grant_with_expiry_then_revoke_and_no_self_grant`, `test_a_role_cannot_hold_codes_its_creator_lacks`, `test_create_without_a_reason_is_refused_and_nothing_is_written` |
| 01-2.3a | The 9 built-in templates exist | `rbac.ROLE_BUNDLES` (super_admin, career_ops_manager, source_manager, employer_verifier, support_agent, finance_operator, analyst, qa_operator, pricing_manager, plus admin, job_moderator, content_reviewer, tech_operator) | Done | OPS `test_built_in_templates_are_shown` |
| 01-2.3b | Templates are editable | `/admin/ops/roles/` | Not done | Built-in bundles are code constants. The clone form copies custom roles only; a built-in cannot be copied or edited. |
| 01-2.4 | Every admin endpoint enforces the permission on the server | `UpgradeMixin` role codes in `apps/core/admin_upgrade.py`, `register_admin_view` role check | Done | `apps/core/tests_admin_permission_map.py` (`test_no_admin_role_view_is_unmapped`, `test_staff_with_narrow_role_reaches_only_its_screens`); `apps/core/tests/test_route_permissions.py`. Per-screen role refusal is tested per area (OPS, PPL, JOBS, PAY, MX, AI). The registry-wide every-screen test is task A7. |
| 01-2.5 | Candidate, company and staff permissions never mix | `rbac.user_roles`, `_role_ok` | Done | `apps/core/tests_admin_permission_map.py::test_plain_user_and_anonymous_are_refused`; `apps/core/tests_rbac.py::test_staff_without_role_is_sent_to_the_admin_login`, `test_admin_role_without_is_staff_cannot_open_django_admin` |
| 01-3.1 | TOTP two-step for every staff sign-in | `apps/accounts/mfa.py`, `mfa_admin_pages.py` | Done | `apps/accounts/tests_mfa_admin_enrol.py::test_every_staff_kind_enrols_then_enters_the_admin`, `test_code_is_required_for_a_user_with_a_device_and_wrong_code_is_refused`, `test_five_wrong_codes_lock_the_admin_sign_in`, `test_a_recovery_code_works_once` |
| 01-3.2 | Step-up for sensitive actions | `apps/core/admin_stepup.py`, `/admin/security/stepup/`; used by bulk delete and export (`admin_upgrade.py`), role forms, CMS publish, AI key | Done | SEC `test_step_up_page_then_password_opens_the_window_and_audits`, `test_big_bulk_actions_and_deletes_need_step_up_first`, `test_require_returns_the_step_up_page_until_fresh`; CMS `test_publish_needs_a_step_up_code_when_two_step_is_on`; AI `test_a_write_needs_step_up_and_a_reason`. Limit: step-up is skipped while two-step is switched off (SEC `test_step_up_is_off_while_mfa_is_off`). |
| 01-3.3 | Dual approval: requester cannot approve own request; permissions re-checked at execution | `/admin/ops/approvals/`, `apps/core/approvals.py` | Done | OPS `test_self_approval_is_refused_and_stays_pending`, `test_reject_and_permissions_rechecked_at_execution`, `test_expired_request_cannot_be_approved`; SEC `test_dual_approval_blocks_self_approval_and_runs_once_for_another_person` |
| 01-4.1 | Every admin write records actor, time, IP, action, target, before/after, reason | `AuditEvent` (`apps/core/models.py:916`), `UpgradeMixin._audit` in `admin_upgrade.py` | Done | `apps/core/tests_audit.py::test_admin_write_makes_one_row`; PAY `test_admin_write_leaves_an_audit_row`; JOBS `test_publish_archive_and_scam_write_audit`; OPS `test_flag_override_needs_a_reason_and_is_audited`. Limit: there is no single test that loops over every registered model (task A7). |
| 01-4.2a | Audit entries append-only and searchable | `/admin/core/auditevent/` (read-only) | Done | OPS `test_audit_and_activity_are_searchable_filterable_and_read_only`; `apps/core/tests/test_admin_audit_completeness.py::test_the_log_is_append_only` |
| 01-4.2b | Audit visible on each user, company and job detail page | User, company, job change pages | Not done (task U9 for user and company) | No audit inline or panel on any detail page. Only a link to the global log. Job detail has none. |
| 01-5.1 | Switch any feature off/on globally, per audience, plan, company, user | `/admin/core/featureflag/` with override inline (`apps/core/admin.py:153-235`), `/admin/pricing-matrix/` switch | Done | OPS `test_flag_override_needs_a_reason_and_is_audited`, `test_flag_list_search_and_filter`; MX `test_matrix_global_switch_flips_kill_switch_with_audit` |
| 01-5.2 | Kill switch off: backend refuses with a message | `FeatureEnabled` guards; flag row in `/admin/core/featureflag/` | Done | `apps/core/tests_go_live_kill_switches.py`, `tests_go_live_kill_switches_all.py`. The "UI hides entry points" half belongs to the user frontend, not the admin. |
| 01-6.1 | Staff alerts: severity, dedupe, assign, acknowledge, snooze, resolve, notes | `/admin/ops/notifications/`, `/admin/core/adminnotification/` | Done | OPS `test_alert_workflow_ack_assign_snooze_resolve_with_notes`, `test_alert_list_admin_filters_and_ack_action` |
| 01-6.2 | Categories: payments, users, scraping, broken apply links, health, security, AI, approvals | `AdminNotification.CATEGORY_CHOICES` (`apps/core/models.py:826`), category filter on the alerts page | Done | OPS `test_alert_list_admin_filters_and_ack_action` |
| 01-6.3 | One approvals queue with context, risk, affected records, requester, expiry | `/admin/ops/approvals/`, `/admin/core/approvalrequest/` | Done | OPS `test_queue_shows_context_and_a_second_person_approves`, `test_approval_filters_and_list_admin` |
| 01-7.1a | Search and filter users, with server-side pagination | `/admin/accounts/user/` (role, status, MFA, plan, drop-off filters) | Done | PPL `test_changelist_search_and_filters_open_for_admin_and_refuse_a_role_without_the_code`, `test_user_filters_open_and_drop_off_flags_pick_the_right_people`, `test_plan_filter_matches_live_subscriptions` |
| 01-7.1b | Saved views | none in the Django admin | Not done (task U9) | The old API `admin_api_saved_views.py` has them; no Django admin screen. |
| 01-7.2 | User detail: overview, profile, CVs, applications, timeline, plan/entitlements/grants, payments, Rashid usage, consents, sessions, notes, audit | `/admin/accounts/user/<id>/change/` | Not done (task U9) | The page shows roles, MFA status, last login and notes (PPL `test_user_page_shows_roles_mfa_last_login_and_no_password_hash`, `test_add_note_keeps_the_note_and_shows_it_on_the_user_page`). No CV, application, timeline, plan, payment, Rashid, consent, session or audit tabs. |
| 01-7.3a | Suspend/reactivate, password reset (never shows passwords), add note, all audited | User list actions, `apps/accounts/admin.py` | Done | PPL `test_suspend_needs_a_reason_then_suspends_signs_out_and_is_audited`, `test_password_reset_sends_the_normal_email_and_never_shows_a_password`, `test_nobody_suspends_themselves_and_only_a_super_admin_changes_staff` |
| 01-7.3b | Grant or revoke plan or feature with reason and expiry | `/admin/pricing-grants/`, `/admin/payments/grant/` | Done | MX `test_user_grant_created_listed_and_revoked_with_audit`, `test_grant_without_reason_or_unknown_user_is_refused` |
| 01-8.1 | Exports: reason, preview count, async, masking, watermark, expiring link, approval above threshold, audited | Generic CSV/XLSX export button on every list (`admin_upgrade.py:331-357`: needs `exports.run`, step-up, audit); `/admin/core/exportjob/` is a read-only list | Not done (task U9) | The controlled service `apps/core/exports.py` has all of it (mask, watermark, 24 h expiry, 15 min signed link, approval over 1000 rows) but the Django admin cannot start one: `ExportJobAdmin` is read-only and the list export is a plain synchronous file with no reason field, no preview count, no masking and no watermark. |

## Spec 01b: AI model and API key

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| 01b-1.1 | Section visible only with `ai.config`, step-up for changes | `/admin/ai-config/`, `/admin/ai-usage/` (`apps/intelligence/admin_pages.py`) | Done | AI `test_pages_open_for_ai_config_role_and_are_listed_in_the_sidebar`, `test_pages_refuse_a_role_without_ai_config_and_anonymous`, `test_a_write_needs_step_up_and_a_reason` |
| 01b-1.2 | Providers: Bedrock, Anthropic, OpenAI-compatible with base URL, Google | `/admin/intelligence/aiprovidercredential/` | Done | AI `test_all_four_providers_can_be_added`, `test_openai_compat_needs_a_base_url` |
| 01b-1.3 | Model per task (chat, reasoning, fast, embeddings, vision, voice_stt, voice_tts) plus fallback | `/admin/intelligence/aimodelroute/` | Done | AI `test_every_task_gets_a_route_with_parameters_and_fallback_and_one_active_per_task`, `test_route_check_lists_every_active_route` |
| 01b-1.4 | Temperature, max tokens, timeout, retries, global and per-feature monthly budget, hard stop | Route fields and `/admin/intelligence/aibudget/`, `aigatewayconfig` | Done | AI `test_budgets_global_and_per_feature_with_hard_stop_and_audit`, `test_gateway_switch_is_audited` |
| 01b-2.1 | Key encrypted at rest; production refuses to start without `FIELD_ENCRYPTION_KEY` | `AIProviderCredential` encrypted field; `config/settings/production.py:26-29` | Done | AI `test_key_is_saved_encrypted_and_never_returned_anywhere`. Limit: the production start-up refusal has no test. |
| 01b-2.2 | Key write-only: nowhere in responses, exports, audit | Same pages and admins | Done | AI `test_key_is_saved_encrypted_and_never_returned_anywhere`, `test_key_is_not_in_the_export` |
| 01b-2.3 | Audit of change/delete and rotation history (last4 + time) | Rotation history block on `/admin/ai-config/` | Done | AI `test_rotation_history_shows_last4_and_time_only`, `test_credential_in_use_cannot_be_deleted` |
| 01b-2.4 | Env key as fallback; page shows the active source | `/admin/ai-config/` | Done | AI `test_active_source_shows_env_fallback_then_admin_key` |
| 01b-3.1 | "Test connection": latency, model, sanitised error | `/admin/ai-config/` | Done | AI `test_test_connection_button_shows_result_latency_model_and_sanitised_error` |
| 01b-3.2 | Save blocked when the test fails unless "save anyway" | `/admin/ai-config/` | Done | AI `test_failed_test_blocks_the_save_unless_save_anyway` |
| 01b-3.3 | Switch takes effect within 60 s without redeploy | `apps/intelligence/gateway/resolve.py` cache cleared on save | Done | `apps/intelligence/tests_ai_key_section.py` line 204 (new model answers with no restart after save) |
| 01b-4.1 | Every AI caller uses the single gateway; a test fails the build otherwise | `apps/intelligence/gateway/` | Done | `apps/intelligence/tests_single_gateway.py` |
| 01b-4.2 | A test fails when a module builds an AI SDK client outside the gateway | same | Done | `apps/intelligence/tests_single_gateway.py` |
| 01b-4.3 | Usage per feature and user, remaining budget, charged to `ai_credits` | `/admin/ai-usage/`, `/admin/intelligence/aiusage/` | Done | AI `test_usage_page_per_feature_per_user_with_remaining_budget`; `apps/intelligence/tests_gateway_credits.py` |
| 01b-5.1 | Live status card per AI feature (flag, model, last success, 24 h error rate) | `/admin/ai-usage/` | Done | AI `test_status_cards_show_flag_model_last_success_and_error_rate` |

## Spec 04: candidate and company administration, CMS

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| 04-1.1 | Every matrix feature viewable (and where meaningful editable) with permission and audit | All 215 registered models, area sidebar | Not done | Candidate side and jobs/payments/legal are covered by PPL, JOBS, PAY. Company side `/admin/employers/*` (7 models) has no admin test. `audit/discovery/ADMIN_CAPABILITY_MATRIX.md` was not regenerated for the Django admin. Registry-wide proof is task A7. |
| 04-1.2 | Items marked partial or broken in the audit are fixed with tests | n/a | Not done | Not re-audited here; no row-by-row comparison against the matrix was made. |
| 04-2.1 | Candidate: profile, skills, experience, education, preferences, CV versions, parsing, applications, alerts, interviews, talent score, goals, with support actions | `/admin/users/*`, `/admin/career/*`, `/admin/resume/*`, `/admin/interviews/*`, `/admin/accounts/user/` | Done | PPL `test_changelists_render_rows_for_every_people_model_with_data`, `test_changelist_search_and_filters_open_for_admin_and_refuse_a_role_without_the_code` (14 people apps), `test_read_only_models_refuse_add_and_change`. The per-user 360 view is task U9. |
| 04-2.2 | Drop-off flags: no CV 3 days, no apply 14 days, inactive 30 days | `DropOffFilter` on `/admin/accounts/user/` | Done | PPL `test_user_filters_open_and_drop_off_flags_pick_the_right_people` |
| 04-3.1a | Verification queue (documents, domain check) | `/admin/employer-verification/`, `/admin/jobs/companyclaim/` | Done | JOBS `test_verification_queue_states`, `test_employer_verification_approve_and_revoke` |
| 04-3.1b | Company profile, team and employer roles, jobs, applicants and stages, talent pools, plan/usage/billing | `/admin/employers/employerprofile/`, `employerteammember`, `jobposting`, `jobapplication`, `talentpool`, `/admin/core/companysubscription/` | Not done (untested) | Built (`apps/employers/admin.py`, approve/reject/revoke employer actions), but no test file opens or role-checks them. Company 360 is task U9. |
| 04-3.2 | Listing quality score, response time, hiring funnel per company | `/admin/analytics-company/` | Not done | The dashboard (CMS `test_dashboards_and_dictionary_render_real_numbers_and_refuse_other_roles`) is platform-wide, not per company. |
| 04-3.3 | Company and candidate permissions never mix | role codes | Done | Same evidence as 01-2.5 |
| 04-4.1 | CMS: sections, banners, featured jobs/companies, footer, SEO per page AR/EN, preview, schedule, versions, rollback | `/admin/core/cmsblock/` (editor), `/admin/core/cmsversion/`, `/admin/cms-preview/` (`apps/core/admin_cms.py`) | Done | CMS `test_new_block_creates_a_draft_version_and_is_audited`, `test_approve_publish_schedule_and_rollback_through_the_editor`, `test_ai_draft_cannot_be_published_before_a_person_approves`, `test_versions_are_read_only`, `test_cms_pages_200_for_permitted_and_refused_without_the_role`. Limits: content is edited as JSON text; the preview shows live text per page and language only (no mobile/desktop view, no version-to-version compare). |
| 04-4.2 | Link validation rejects `javascript:` and open redirects | `apps/core/cms.py` `validate_link`; `/admin/core/redirect/` | Done | CMS `test_unsafe_links_are_refused_in_content`, `test_redirects_reject_unsafe_targets_loops_and_save_good_ones` |

## Spec 07: pricing, entitlements, payments (admin side)

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| 07-1.1 | Feature catalogue and plan x feature matrix as data | `/admin/pricing-matrix/`, `/admin/payments/feature/`, `planfeature/`, `plan/` | Done | MX `test_matrix_shows_every_feature_and_plan_and_gating_endpoints`, `test_catalogue_changelist_search_filter_200`; EVERY `test_every_yaml_feature_is_in_the_database_with_a_switch_row` |
| 07-1.2 | `seed_pricing_catalog` idempotent, never overwrites edits | management command | Done | EVERY `test_seeding_the_switches_changes_no_behaviour_and_keeps_existing_rows` |
| 07-1.3 | Old `Package` slugs and `SubscriptionPlan` fields keep working | `/admin/payments/package/`, `/admin/core/subscriptionplan/` | Done | PAY `test_core_subscription_tables_are_registered`, `test_changelist_search_and_filter_200_for_admin` |
| 07-2.4 | AI credit weights editable by admin | `/admin/payments/pricingsetting/` | Done | PAY `test_pricing_setting_validation_and_referral_needs_approval` |
| 07-3.1 | Create and clone packages; edit prices, interval, visibility, matrix; private package for one company | `/admin/payments/plan/`, `package/`, `planprice/` | Done | PAY `test_clone_plan_action_copies_matrix_private_and_audits`, `test_plan_for_one_company_is_private_and_custom`, `test_clone_package_starts_off`, `test_new_package_starts_switched_off_when_it_asks_for_a_price` |
| 07-3.2 | Price change = new version; subscribers keep price unless applied | `/admin/payments/planprice/` | Done | PAY `test_editing_a_price_row_makes_a_new_version_and_keeps_the_old_row`, `test_price_row_cannot_be_deleted` |
| 07-3.3a | Grant plan, feature override, extra limit, AI credits to one user, one company, everyone | `/admin/pricing-grants/` | Done | MX `test_user_grant_created_listed_and_revoked_with_audit`, `test_mass_grant_needs_second_approver[all]` |
| 07-3.3b | Grant to a saved segment; grant an add-on; show grants on the user page | `/admin/pricing-grants/` | Not done (task A2, U9) | Segment targets are limited to `audience:*` and `plan:*` (`apps/payments/admin_matrix.py:258`), not saved `Segment` rows. The add-on kind is removed from the form (`admin_matrix.py:260`). No grants panel on the user page. |
| 07-3.4 | Price changes, mass grants and mass promotions need dual approval | Approval actions behind the pages above | Done | PAY `test_new_price_is_an_inactive_version_until_a_second_person_approves`, `test_package_price_changes_only_through_approval`, `test_promotion_budget_cap_and_activation_by_approval`; MX `test_mass_grant_needs_second_approver[segment]` |
| 07-4.1 | Coupons: percent/fixed, window, limits, packages, first purchase, minimum, stacking, final-price preview | `/admin/payments/coupon/` | Done | PAY `test_new_coupon_stays_off_and_asks_a_second_approver`, `test_coupon_above_the_discount_cap_cannot_be_switched_on`, `test_coupon_change_page_shows_final_price_per_package`, `test_coupon_actions_off_and_ask_to_switch_on` |
| 07-4.2 | Promotions: scheduled, auto-applied, budget caps | `/admin/payments/promotion/` | Done | PAY `test_promotion_budget_cap_and_activation_by_approval`, `test_trial_promotion_needs_plan_and_days` |
| 07-4.3 | Bundles of packages and add-ons | `/admin/payments/bundle/`, `bundleitem/`, `addonspec/` | Done | PAY `test_bundle_with_items_form_and_empty_bundle_stays_off`, `test_addon_spec_rejects_unknown_feature` |
| 07-4.4 | Trials with auto-downgrade; referral rewards with caps; student verification | `/admin/payments/subscription/`, `referral/`, `studentverification/` | Done | PAY `test_referral_reject_action_and_trial_expiry_action`, `test_student_verification_decide_actions`, `test_student_verification_record_is_read_only`. Manual referral reward is task A3. |
| 07-4.5 | All catalogue promotions seeded inactive | seed command | Not done (untested) | No admin-side test; the seed behaviour was not re-checked here. |
| 07-5.5 | Reconciliation: mismatches visible | `/admin/payments/reconciliation/` | Done | PAY `test_reconciliation_page_lists_a_mismatch_and_exports_csv`. The "critical admin notification on a mismatch" half is the daily job, not an admin screen. |
| 07-5.7 | VAT shown on invoices | `/admin/payments/invoice/`, `invoiceitem/` | Done | `apps/payments/tests/test_p09_vat_invoice_document.py::test_admin_shows_missing_seller_fields`, `test_net_plus_vat_equals_gross_for_every_catalogue_price` |
| 07-6.1 | Transaction center: search by any ID, timeline, refunds with approval, controlled exports | `/admin/payments/transactions/` | Done | PAY `test_search_finds_a_transaction_by_every_kind_of_id`, `test_refund_is_a_request_decided_by_a_different_person`, `test_refund_reject_through_the_list_action`, `test_viewer_without_finance_manage_cannot_post_on_the_centre` |
| 07-6.2 | Revenue, MRR, churn, ARPU, funnel, coupon cost | `/admin/payments/finance/` | Done | PAY `test_finance_overview_numbers_come_from_real_rows`, `test_finance_operator_sees_the_pages` |

## Spec 08: tracking, analytics, win-back

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| 08-1.1 | Onboarding wizard progress visible | `/admin/career/onboardingprogress/` | Done | PPL `test_changelist_search_and_filters_open_for_admin_and_refuse_a_role_without_the_code[career.OnboardingProgress]` |
| 08-2.1 | Versioned event taxonomy browsable | `/admin/events/eventlog/` | Done | PPL `test_event_log_filters_by_name_and_version` |
| 08-2.2 | Event list (login, job_view, save, apply_click, checkout_start, payment_success...) | same | Not done (untested) | The log lists whatever is recorded; no admin test checks that these named events exist. |
| 08-3.1 | Recommendations with reasons; daily picks | `/admin/analytics/dailypick/` (read-only), `/admin/users/recommendationfeedback/` | Done | CMS `test_winback_results_and_daily_picks_are_shown_read_only` |
| 08-4.1a | Candidate, company, scraping, revenue dashboards; data dictionary | `/admin/analytics-candidate/`, `analytics-company/`, `analytics-scraping/`, `analytics-revenue/`, `analytics-dictionary/` | Done | CMS `test_dashboards_and_dictionary_render_real_numbers_and_refuse_other_roles`, `test_dashboard_numbers_match_the_service` |
| 08-4.1b | Segment builder: AND/OR, exclusions, preview counts | `/admin/analytics-segments/`, `/admin/analytics/segment/` | Done | CMS `test_segment_builder_previews_and_saves`, `test_segment_admin_add_and_saved_report_with_schedule` |
| 08-4.1c | Report builder with scheduled delivery | `/admin/analytics/savedreport/` | Done | CMS `test_segment_admin_add_and_saved_report_with_schedule` |
| 08-4.2 | PostHog decision record | n/a | Done | `docs/decisions/0007-posthog.md`: options, cost, MIT licence (core), privacy, decision: not adopted now, in-house funnels cover it. |
| 08-5.1 | Win-back: detect, AI draft, human approval, caps, opt-out, holdout results | `/admin/analytics-winback/`, `/admin/analytics/winbackdraft/`, `winbacktarget/` | Done | CMS `test_winback_pages_show_rules_and_lists_without_sending`, `test_winback_ai_draft_stays_draft_and_needs_the_switch`, `test_winback_edit_refuses_offers_then_submit_and_second_person_decides`, `test_winback_results_and_daily_picks_are_shown_read_only` |

## Spec 09: monitoring and security (admin side)

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| 09-1.1 | Synthetic check results, failures become issue and admin notification | `/admin/monitoring/syntheticcheckresult/`, `issue/`, `/admin/ops/notifications/` | Done | OPS `test_monitoring_models_open_search_and_stay_read_only_where_machine_made`, `test_health_page_shows_checks_and_the_alert_count` |
| 09-1.2 | System health: server, DB, Redis, Celery queues, scraper workers, TLS expiry, backups; error tracking | `/admin/ops/health/` (`admin_pages_ops.py`, `apps/monitoring/health_extra.py`) | Done | OPS `test_health_page_shows_checks_and_the_alert_count`, `test_pages_open_for_super_admin_and_refuse_a_role_without_the_code`. Limit: no CPU, memory or disk reading is shown. |
| 09-2.3 | Detection rules (brute force, escalation, exports, coupons, egress, config) and security summary | `/admin/security-centre/`, `/admin/monitoring/securitysummaryrun/` | Done | SEC `test_security_centre_shows_rules_fired_state_access_limits_and_runbooks`, `test_security_centre_lists_the_latest_summary_run`, `test_security_centre_is_closed_to_a_role_without_audit_view` |
| 09-2.4 | Runbooks | `/admin/security-centre/runbook/<slug>/` | Done | SEC `test_runbook_page_shows_a_known_file_and_404s_for_others` |

## Spec 10: go-live completeness (admin side)

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| 10-1.1 | Catalogue entry for every capability; test fails on an unmapped route | `/admin/payments/feature/` | Done | `apps/core/tests_go_live_registry.py::test_every_surface_maps_to_a_catalogue_feature` |
| 10-2.1 | Per feature: admin view/control (flag, matrix cell, grant, switch) | `/admin/core/featureflag/`, `/admin/pricing-matrix/`, `/admin/pricing-grants/` | Done | EVERY `test_each_feature_has_all_five_admin_controls`, `test_staff_permissions_on_every_control` |
| 10-2.2 | No NotImplementedError, fake data, mock providers | scan test | Done | `apps/core/tests_go_live_no_stubs.py`, `tests_go_live_blocked_stubs.py` |
| 10-2.3 | Unfinishable features listed BLOCKED and hidden behind a switch | `audit/GO_LIVE_REPORT.md` | Done | Nine BLOCKED rows in the report; `tests_go_live_kill_switches_all.py` |
| 10-3.1 | Every feature assignable to packages and visible in the matrix | `/admin/pricing-matrix/` | Done | EVERY `test_every_yaml_feature_is_in_the_database_with_a_switch_row`; MX `test_matrix_shows_every_feature_and_plan_and_gating_endpoints` |
| 10-3.2 | Per feature: switch globally, include per package, change limit, grant to user/company/segment/everyone | same plus `/admin/pricing-grants/` | Not done (task A2) | User, company, everyone work (MX). Saved-segment grants are not there (see 07-3.3b). |
| 10-4.1 | Production settings check page | `/admin/go-live/` | Done | SEC `test_golive_page_lists_every_check_without_secret_values`, `test_golive_checks_fail_and_pass_on_the_real_settings`, `test_golive_page_needs_system_health` |
| 10-4.3 | AI key set from the admin and "Test connection" passes | `/admin/ai-config/` | Not done | The screen works (01b-3.1). No key is configured; BLOCKED row 2 in the go-live report waits on the owner. |
| 10-4.5 | `audit/GO_LIVE_REPORT.md` lists status, admin controls, tests | `audit/GO_LIVE_REPORT.md` | Done | Admin-control column now points to Django admin URLs in this commit. |

## Steering 12

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| ST-1 | `.kiro/steering/12-admin-frontend.md` rules | file not on this branch | Not done | The file is absent (`git ls-files .kiro` lists only `.kiro/specs/`). No rows could be derived. The Lead must supply it or confirm it was retired with the React console. |

## Master spec: section 3 navigation

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M3.1 | Global navigation areas | 8 sidebar areas (Users, Jobs, Companies, Payments, Legal, AI, Monitoring, Settings) plus `/admin/` dashboard; analytics, CMS, approvals, alerts, security sit inside these | Done | PAY `test_sidebar_has_the_payments_pages`; AI sidebar test; OPS `test_home_shows_kpi_cards_with_real_numbers_and_links`. The spec's 15 names are folded into 8 areas. |
| M3.2 | Product workspace navigation | one product (Career) | Done | Same sidebar tests. Other workspaces are out of scope. |
| M3.3 | Module registry: id, version, permissions, health, flag, state | `EXTRA_PAGES` registry in `admin_upgrade.py` | Not done (task A5) | Pages register title, icon and role code only. No version, health or flag state (see 01-1.2). |

## Master spec: section 4 UI and design

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M4.1 | Native brand tokens (#0A3836, #2DBE92, #F8F6F1, Inter + Cairo) | `UNFOLD` block in `config/settings/base.py`, `templates/admin/base_site.html` | Not done (task A6) | Look and feel is in progress elsewhere; no test checks tokens. |
| M4.2 | UI quality bar: skeleton, empty, failure states, keyboard focus, contrast, reduced motion | Unfold components | Not done (task A6) | Not verified. Empty-state text exists on the ops pages but no accessibility test exists. |
| M4.3a | Dark and Light mode, saved per admin | Unfold switch | Not done | Same gap as 01-1.1g: not saved on the admin profile. |
| M4.3b | English and Arabic, real RTL | see 01-1.1h | Done | Same tests as 01-1.1h |
| M4.4 | Server-side pagination and filtering; heavy work in background | Django changelists, `apps/core/admin_jobs.py` | Done | Report runs (SavedReport action), reconciliation CSV and segment previews above `SEGMENT_SYNC_USER_LIMIT` users run as Celery task `run_admin_job` on the `AdminJob` model, with `/admin/jobs/` status pages (queued, running, done, failed) and an encrypted, audited, expiring download. Other slow pages join with `register_kind`; none was measured above 2 s. Tests: `apps/core/tests/test_admin_cp_infra2.py`. |

## Master spec: section 5 users and identity

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M5.1a | User directory with search, filter, status, plan | `/admin/accounts/user/` | Done | PPL tests as in 01-7.1a |
| M5.1b | Mask personal details by default | user list | Not done | Emails and names are shown in full in the list. |
| M5.2a | Suspend, reactivate, password reset, notes | user actions | Done | PPL as in 01-7.3a |
| M5.2b | Verify or unverify email | user actions | Not done | Not offered as an action (`apps/accounts/admin.py` actions: make_admin, ban, restore, suspend, reactivate, send_password_reset, add_note). |
| M5.2c | Merge duplicate accounts with conflict preview | none | Not done | No merge workflow. |
| M5.2d | Close accounts through a controlled workflow | `/admin/legal/privacyrequest/`, `/admin/accounts/accountdeletionrequest/` | Done | PPL `test_privacy_request_flow_uses_the_service_and_needs_reasons`, `test_reject_needs_a_reason_and_deletion_waits_for_a_legal_hold` |
| M5.2e | No admin sees passwords, tokens, secrets | `is_sensitive` in `admin_upgrade.py` | Done | PPL `test_no_secret_shows_on_the_people_pages`, `test_user_page_shows_roles_mfa_last_login_and_no_password_hash`, `test_secret_holding_models_stay_out_of_the_admin` |
| M5.3 | User detail tabs | user change page | Not done (task U9) | See 01-7.2. |

## Master spec: section 6 roles and permissions

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M6.1a | Resource and action permissions | `rbac.PERMISSIONS` | Done | OPS `test_catalogue_lists_every_code_and_holder_lookup_names_the_super_admin` |
| M6.1b | Scope, context (amount, time window), ABAC conditions | none | Not done | See 01-2.1b. |
| M6.1c | Explicit deny rules | `/admin/ops/roles/` deny forms (flag `permission_denies`), `/admin/core/staffpermissiondeny/` | Not done (untested) | Rule logic is tested (`apps/core/tests_permission_denies.py`). The page forms are hidden while the flag is off and no admin page test exists. |
| M6.2a | Catalogue, custom roles, clone, version, expiry, preview, reverse lookup, reason and audit | `/admin/ops/roles/`, `/admin/ops/permissions/` | Done | See 01-2.2. |
| M6.2b | Resource-level and product restrictions on a role | none | Not done | Roles hold codes only. |
| M6.3 | Editable built-in templates | `/admin/ops/roles/` | Not done | See 01-2.3b. |
| M6.4 | Step-up and second approver for sensitive actions | approvals actions | Not done | Covered: price change, mass grant, coupon and promotion on, refund, win-back send, large export (API path), flag change by the copilot. Not covered: payment gateway credential change (no admin screen), API key rotation approval, domain change, bulk content delete, scraping config load, full account deletion by dual approval. |

## Master spec: section 7 CMS

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M7.1 | Hero, CTA, sections, featured jobs and companies, footer, banners, SEO, preview, drafts, schedule, versions, restore, approval before publishing | `/admin/core/cmsblock/`, `/admin/cms-preview/` | Done | CMS tests as in 04-4.1. Limit: no desktop/mobile preview, no version compare. |
| M7.2a | Author, editor, approver, timestamps, rollback, activity log | `CmsVersion` fields | Done | CMS `test_approve_publish_schedule_and_rollback_through_the_editor` |
| M7.2b | States draft, review, scheduled, published, archived, rejected | `CmsVersion.STATUS_CHOICES`, `apps/core/cms.py`, CMS editor | Done | Added in review, rejected (reason required, shown to the author, resubmit) and archived (never live, restorable to its old state; taking published content offline needs content.publish and step-up). Draft, approved, published, rollback and scheduling unchanged. Tests: `test_admin_cp_infra2.py`. |
| M7.3a | Link validation, redirect management | `/admin/core/redirect/` | Done | CMS `test_redirects_reject_unsafe_targets_loops_and_save_good_ones` |
| M7.3b | Admin domain and path change through a privileged workflow | `ADMIN_URL` setting (`config/settings/base.py:433`) | Not done | `ADMIN_URL` is read nowhere; `config/urls.py` hard-codes `admin/`. No domain-change workflow. |

## Master spec: sections 8 and 9 commercial and payments

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M8.1 | Offers: price, currency, interval, entitlements, limits, status, enterprise/custom | `/admin/payments/plan/`, `planprice/`, `package/` | Done | PAY `test_plan_for_one_company_is_private_and_custom`, `test_package_price_changes_only_through_approval` |
| M8.2a | Manage what a plan unlocks; per-user exceptions with expiry and reason | `/admin/pricing-matrix/`, `/admin/pricing-grants/` | Done | MX `test_matrix_edit_saves_cell_with_audit_and_rejects_bad_value`, `test_user_grant_created_listed_and_revoked_with_audit` |
| M8.2b | Show the exact entitlement source (plan, purchase, coupon, grant, promotion) | user page | Not done (tasks A2, U9) | No screen shows the effective value and its source for one user. |
| M8.3a | Coupons: create, activate, pause, expire, limits, final price and margin preview | `/admin/payments/coupon/`, `promotion/` | Done | PAY tests as in 07-4.1, 07-4.2 |
| M8.3b | Batch-generated unique codes; assign voucher to user or cohort; states generated/sent/viewed/applied | none | Not done (task A3) | Single code per coupon only. |
| M9.1 | One payment operations layer | `/admin/payments/*` | Done | PAY tests |
| M9.2 | Immutable product source code (E/C/F/K/CM/M) as a structured field | `payments.Order` | Not done | No `product_code` or `source_product_id` field in `apps/payments` (grep). Orders carry a `C-ORD-` reference prefix only. Single product today. |
| M9.2.1 | Keep charged currency per transaction, no silent relabel | Order and Payment currency, finance page currency filter | Done | PAY `test_finance_overview_numbers_come_from_real_rows` |
| M9.3 | Funnel of 15 stages, gateway error vs abandonment | `/admin/payments/finance/` | Not done | Four stages only: pricing viewed, order created, payment started, paid (`apps/payments/analytics.py:417-422`). No webhook, reconcile, entitlement, receipt or renewal stage; no error/abandon split. |
| M9.4a | Transaction center: IDs, timeline, refunds, reason-coded actions | `/admin/payments/transactions/` | Done | PAY tests as in 07-6.1 |
| M9.4b | Disputes, chargebacks; retry, void, manual reconcile, invoice correction | none | Not done | No dispute or chargeback model. `AdjustmentRequest` is list-only. |
| M9.5a | Invoices and receipts, refund queue, reconciliation, revenue by plan, gross vs net | `/admin/payments/invoice/`, `refundrequest/`, `/admin/payments/reconciliation/`, `finance/` | Done | PAY `test_refund_is_a_request_decided_by_a_different_person`, `test_reconciliation_page_lists_a_mismatch_and_exports_csv`, `test_finance_overview_numbers_come_from_real_rows` |
| M9.5b | Failed-payment retry (dunning) | none | Not done | No dunning model or admin. |
| M9.6 | Never store raw card data | payments models | Done | `apps/payments/tests/test_card_security_audit.py`; PAY `test_payment_attempt_payload_is_never_shown` |
| M9.7 | Webhook events listed read-only, payload hidden; immutable ledger | `/admin/payments/webhookevent/`, `ledgerentry/` | Done | PAY `test_webhook_events_are_listed_read_only_and_payload_is_hidden`, `test_payment_records_refuse_writes` |

## Master spec: section 10 analytics

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M10.1 | Ecosystem overview KPIs | `/admin/` (`config/admin_dashboard.py`) | Done | OPS `test_home_shows_kpi_cards_with_real_numbers_and_links`, `test_home_hides_cards_the_role_cannot_see` |
| M10.2 | Career dashboards with drill-down | `/admin/analytics-*` | Done | CMS tests as in 08-4.1a. Limit: no per-entity drill-down. |
| M10.3 | Event taxonomy | `/admin/events/eventlog/` | Done | PPL `test_event_log_filters_by_name_and_version` |
| M10.4a | Segments: AND/OR, exclusions, preview count | `/admin/analytics-segments/` | Done | CMS `test_segment_builder_previews_and_saves` |
| M10.4b | Sample records, segment history, scheduled refresh, exact/estimated label | segment builder | Not done | Count preview only (cached 5 min, `apps/analytics/segments.py` `COUNT_TTL`). |
| M10.5a | Win-back detection, draft, approval, caps, opt-out, results vs holdout | `/admin/analytics-winback/` | Done | CMS winback tests as in 08-5.1 |
| M10.5b | Return probability with confidence, expected discount and margin impact | win-back page | Not done | Rule-based groups only (`apps/analytics/winback.py`). No probability, no margin figure. |
| M10.6 | Report builder: choose columns, metrics, chart, grouping; PDF; generation status and download history | `/admin/analytics/savedreport/` | Not done | A saved report is a dashboard list, window, segment, schedule, CSV/XLSX. No column, chart or grouping choice, no PDF, no history. Scheduling and recipients work (CMS `test_segment_admin_add_and_saved_report_with_schedule`). |

## Master spec: section 11 AI foundation

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M11.1 | Provider and model abstraction, key server-side, budgets, fallback, usage | `/admin/ai-config/`, `/admin/ai-usage/` | Done | AI tests as in 01b |
| M11.1b | Data-sharing and redaction policy per provider | none | Not done | No such setting. |
| M11.2a | Chat built into the dashboard, knows module and record, AR/EN | header drawer | Done | SEC `test_copilot_bridge_uses_the_existing_endpoint_and_checks_role_and_flag`; `apps/intelligence/tests_admin_agent.py::test_chat_passes_page_context_and_returns_the_approvals_the_run_filed` |
| M11.2b | Per-admin conversation history, feedback, sources and timestamps | none | Not done | `AdminCopilotChatView` keeps no history or feedback. |
| M11.3 | Tool classes read/draft/reversible/sensitive; backend permission per tool; sensitive goes to approval | `apps/intelligence/admin_agent.py` `ADMIN_TOOLS` | Done | `apps/intelligence/tests_admin_agent.py::test_every_write_tool_is_a_registered_approval_action`, `test_write_tool_only_proposes_and_is_audited`, `test_missing_permission_is_refused_and_audited_without_a_request` |
| M11.4 | Plan-first agent behaviour | system prompt `admin_agent.py:454` | Not done (untested) | No test checks the plan, verify, report steps. |
| M11.5 | Budgets, rate limits, emergency disable | `/admin/ai-usage/`, flag `admin_agent` | Done | AI `test_budgets_global_and_per_feature_with_hard_stop_and_audit`; `tests_admin_agent.py::test_kill_switch_stops_every_tool` |
| M11.5b | Prompt-injection and hallucination evaluation set | none | Not done | No evaluation dataset or test. |

## Master spec: section 13 Career workspace

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M13.1a | Candidate administration | see 04-2.1 | Done | PPL tests |
| M13.1b | Company administration | `/admin/employers/*` | Not done (untested) | See 04-3.1b. |
| M13.2a | Source registry: add, edit, pause, resume, test | `/admin/jobs/source/` with actions | Done | JOBS `test_enable_source_runs_compliance_check`, `test_disable_source_and_dead_letter_dismiss`, `test_source_is_active_not_editable_and_new_source_starts_paused`, `test_source_credential_never_shows_secret` |
| M13.2b | Per-source allowed categories, locations, languages, max records per run/day/week | `Source` model | Not done | Only `schedule_cron` and `rate_limit_override` exist; the global daily cap is shown on `/admin/scraper-operations/`. No per-source category, location, language or run limits. |
| M13.2c | Run now; pause all instantly | list actions, `/admin/scraper-operations/` (`stop_all`) | Not done (untested) | Built (`apps/scraper/admin_pages.py:133-225`). JOBS tests do not call `source_run_now` or `stop_all`. |
| M13.2d | Controlled backfill | none | Not done | Permission `sources.backfill` exists in `rbac.py`; no action or page uses it (grep `backfill` in `apps/scraper/admin_pages.py`: none). |
| M13.2e | Queue, workers, retry, dead letters, run history, alerts | `/admin/scraper-operations/`, `/admin/scraper/scraperrun/`, `scraperdeadletter/` | Done | JOBS `test_operations_page_shows_dead_letters_and_anomalies`, `test_disable_source_and_dead_letter_dismiss` |
| M13.2f | Direct-apply integrity: fields read-only, blocklist, quality | `/admin/jobs/job/`, `/admin/verification/blockeddomain/`, `applylinksetting/` | Done | JOBS `test_job_direct_apply_fields_read_only`, `test_blocked_domain_no_delete_and_toggle_with_reason`, `test_apply_link_setting_singleton`, `test_publish_archive_and_scam_write_audit` |
| M13.2g | Company identity: aliases, conflicts, claims | `/admin/jobs/companyalias/`, `companyidentityconflict/`, `companyclaim/` | Done | JOBS `test_company_alias_normalized_and_jobtag_inline`, `test_conflict_dismiss_and_proposal_reject`. Claim approve/reject actions have no test. |
| M13.2h | Aggregation analytics | `/admin/aggregation-analytics/` | Done | JOBS `test_analytics_page_200_and_days` |
| M13.3 | Career agent tools (fit analysis, CV drafts, dedupe, weekly reports) | `ADMIN_TOOLS`, duty reports | Not done | Tools are health, cost, anomalies, pool stats, summary drafts and propose pause/resume/flag. No candidate-fit, CV draft or job-record duplicate tool. |
| M13.4 | Every existing Career feature exposed in the admin | feature catalogue | Done | EVERY `test_each_feature_has_all_five_admin_controls` (control by switch and package; the data screens are listed in `audit/GO_LIVE_REPORT.md`). |

## Master spec: sections 17 to 21 notifications, quality, monitoring, hardening, data

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M17.1 | Notification categories | `AdminNotification` | Done | OPS `test_alert_list_admin_filters_and_ack_action` |
| M17.2a | Severity, ack, assign, snooze, resolve, notes, dedupe | `/admin/ops/notifications/` | Done | OPS `test_alert_workflow_ack_assign_snooze_resolve_with_notes` |
| M17.2b | Reopen, email/SMS/chat delivery, escalation, maintenance windows, cooldowns | none | Not done | No reopen action; no delivery channel or escalation code in `apps/core/admin_notifications.py`. |
| M17.3 | Approval inbox | `/admin/ops/approvals/` | Done | OPS approval tests |
| M18.1 | Test runs, failures, flakes history | `/admin/monitoring/testrun/`, `testfailure/`, `testflake/` | Done | OPS `test_monitoring_models_open_search_and_stay_read_only_where_machine_made` |
| M18.2 | Production health and synthetic checks | `/admin/ops/health/`, `/admin/monitoring/syntheticcheckresult/` | Done | OPS `test_health_page_shows_checks_and_the_alert_count` |
| M18.3 | Issue record with route, first/last detected, error code, request id, build, affected users, screenshot | `/admin/monitoring/issue/` | Not done | The `Issue` model has title, severity, source, status, incident, assignee, notes, reporter, page URL. No first/last seen, error code, correlation id, build, impact count or attachment. |
| M18.4 | "Run now" for authorized roles; known-issue state with expiry | none | Not done | Test and synthetic runs are scheduled or CI-imported only. |
| M19.1 | Monitoring coverage list | `/admin/ops/health/` | Not done | Covers DB, Redis, Celery, scrapers, TLS, backups, beat, synthetic. Not seen in the page code: CPU/memory/disk, payment webhook health, email delivery health, AI gateway latency (the AI gateway has its own page, `/admin/ai-usage/`). |
| M19.2 | Security detection with evidence | `/admin/security-centre/` | Done | SEC security centre tests |
| M19.3 | Scheduled mentor agent with least privilege | `apps/intelligence/admin_agent.py` duties | Done | `apps/intelligence/tests_admin_agent.py::test_duty_task_writes_one_deduped_report_and_respects_kill_switch`. The duties list is an API view only (`test_duties_list_shows_schedule_and_latest_report_and_matches_beat`), not a Django admin page. |
| M19.5 | Incident management: timeline, notes, ack, resolve | `/admin/monitoring/incident/` | Done | OPS `test_incident_timeline_notes_and_actions_are_audited`, `test_incident_can_be_opened_by_staff_with_its_first_timeline_line` |
| M20.1 | Admin address managed by a protected setting, domain change workflow | `ADMIN_URL` | Not done | See M7.3b. |
| M20.2 | Hidden URL is not auth | n/a | Done | MFA, role and allowlist protect the site; no secrecy relied on. |
| M20.3a | Mandatory MFA, step-up, session limits, lockout, IP allowlist | `apps/accounts/mfa.py`, `admin_session.py`, `AdminIPAllowlistMiddleware` | Done | SEC `test_ip_allowlist_is_off_without_a_setting`, `test_ip_allowlist_limits_only_the_admin_paths`; `apps/accounts/tests_staff_session_safety.py` |
| M20.3b | Passkeys/WebAuthn, device and session management page, break-glass access | `apps/accounts/break_glass.py`, `admin_break_glass` command | Not done (owner decision) | Break-glass done: `manage.py admin_break_glass` makes a one-time, time-limited code (hash only), skip of the authenticator once for that Super Admin, audit rows, critical notification, e-mail, listed on the Security centre; runbook `docs/runbooks/admin-break-glass.md`. WebAuthn: no library installed (webauthn, fido2, django-otp-webauthn absent), no dependency added; `docs/decisions/0006-admin-webauthn.md` waits for owner approval. Staff sessions list page: not built here. |
| M21.1 | Secrets and sensitive fields hidden from pages and exports | `is_sensitive`, `sensitive_fields` | Done | PPL `test_no_secret_shows_on_the_people_pages`; AI `test_key_is_not_in_the_export`; PAY `test_webhook_events_are_listed_read_only_and_payload_is_hidden`; JOBS `test_source_credential_never_shows_secret` |
| M21.2 | Export controls | see 01-8.1 | Not done (task U9) | Same gap. |
| M21.3 | Upload security: type allow-list, real type check, re-encode, random name | `/admin/core/media/` (`MediaForm.clean_file`, `apps/core/admin_cms.py:321`) | Not done (untested) | The admin form reuses `UploadValidator` and `sanitize_image`. `apps/core/tests_upload_hardening.py` posts to the old API (`/api/v1/admin-api/media/`); CMS only opens the media pages. No test uploads a bad file through `/admin/core/media/add/`. |
| M21.4 | Privacy operations: requests, holds, retention, consent | `/admin/legal/*` | Done | PPL `test_privacy_request_flow_uses_the_service_and_needs_reasons`, `test_legal_hold_is_created_with_the_actor_and_never_deleted`, `test_privacy_registers_are_editable_and_retention_review_date_follows_the_period`, `test_policy_version_goes_draft_review_approved_active_and_retires_the_old_one` |

## Master spec: sections 23, 26, 29.2

| ID | Requirement | Where it lives | Status | Evidence or exact gap |
|---|---|---|---|---|
| M23 | Routine config as versioned data with validation and audit | flags, matrix, CMS, sources, AI routes, `PlatformConfig`, `PricingSetting` | Done | OPS `test_platform_config_is_single_row_and_records_who_changed_it`; PAY `test_pricing_setting_validation_and_referral_needs_approval`; CMS versions. Limit: notification rules, report-schedule thresholds and export thresholds are settings, not admin data. |
| M26 | Global search across records, saved searches, recent records, command palette | Unfold search | Not done (untested) | See 01-1.1b. No saved searches or recent records; no test that results obey the role. |
| M29.2a | Role-gated control, server check, validation, audit, failure visible, permission-denied tests | per screen | Done | Per-area tests above; registry-wide proof is task A7. |
| M29.2b | Preview and confirmation where required; step-up or approval; idempotent | per screen | Done | SEC `test_bulk_action_over_one_row_needs_confirmation_once`; approval tests. |

## Not counted: requirements with no admin screen

09 R2.1 (cookie auth), R2.2 (CI scanners), R3 (voice), R4 (release); 07 R2.1-2.3 (engine), R5.1-5.4, 5.6, 5.8 (gateway, checkout flow), R7 (pricing page); 04 R1.2 and R5 (feature upgrades); 10 R2.2 (also counted above as a scan), R3.3, R4.2, R4.4; master sections 12, 14, 15, 16 and 5.4 (excluded by order).

## Counts

195 rows counted.

| Status | Rows |
|---|---|
| Done (code read, named test present) | 130 |
| Not done, feature missing or partly missing | 53 |
| Not done (untested): built, no test proves it | 12 |
| Not done, total | 65 |

Missing (53): 01-1.1g, 01-1.2 (A5), 01-2.1b, 01-2.3b, 01-4.2b (U9), 01-7.1b (U9), 01-7.2 (U9), 01-8.1 (U9), 04-1.1, 04-1.2, 04-3.2, 07-3.3b (A2, U9), 08-4.2, 10-3.2 (A2), 10-4.3, ST-1, M3.3 (A5), M4.1 (A6), M4.2 (A6), M4.3a, M4.4, M5.1b, M5.2b, M5.2c, M5.3 (U9), M6.1b, M6.2b, M6.3, M6.4, M7.2b, M7.3b, M8.2b (A2, U9), M8.3b (A3), M9.2, M9.3, M9.4b, M9.5b, M10.4b, M10.5b, M10.6, M11.1b, M11.2b, M11.5b, M13.2b, M13.2d, M13.3, M17.2b, M18.3, M18.4, M19.1, M20.1, M20.3b, M21.2 (U9).

Untested (12): 01-1.1b, 01-1.1c, 01-1.3, 04-3.1b, 07-4.5, 08-2.2, M6.1c, M11.4, M13.1b, M13.2c, M21.3, M26.

Rows that wait on a task already running elsewhere: U9 (01-4.2b, 01-7.1b, 01-7.2, 01-8.1, M5.3, M21.2, part of 07-3.3b and M8.2b), A2 (07-3.3b, 10-3.2, M8.2b), A3 (M8.3b), A5 (01-1.2, M3.3), A6 (M4.1, M4.2), A7 (the registry-wide proof behind 01-2.4, 01-4.1, 04-1.1, M29.2a).

