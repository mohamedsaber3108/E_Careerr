"""
One kill switch per catalogue feature (go-live rule 1).

`core.FeatureFlag` row with the feature key. A missing row already means "on" (`flags.is_enabled(..., default=True)`),
so a row seeded to the same state changes nothing for customers; it gives the admin a switch to flip. Existing rows are never touched.
"""
from __future__ import annotations

from apps.core.models import FeatureFlag

CATEGORY = "catalogue"

# Seeding rule: a seeded row must equal what the code does with NO row. Every catalogue key is read with the code
# default ON (`FeatureEnabled(key)` and `flags.is_enabled(key, default=True)` in entitlements.resolve), and no
# catalogue key is read with default=False anywhere (a test scans for it). So the row starts ON, except for keys
# with no working surface today, which start OFF so that switching them on is a deliberate act:
#   featured_jobs   employer job boost is not built (catalogue_labels.PLANNED_NOTES)
#   priority_support  needs an owner decision on what support is offered (PLANNED_NOTES)
#   urgent_badge    shown on a job post; the badge is not built (granted by the add-on)
#   rashid_reactions, rashid_cosmetics  (spec 11) have a live surface but start OFF by owner order: Rashid reacts
#                   to nothing until the owner turns the switch on. The reaction engine reads rashid_reactions with
#                   default=False so a database without the row behaves the same.
#   job_trust_signals  (spec 14 E1) is live in the job list and page API but starts OFF by owner order; the
#                   serializers read it with default=False (apps/jobs/serializers.py::_trust_for).
#   daily_plan      (spec 14 E2) has a live API route and starts OFF by owner order; the view and the builder read
#                   it with default=False (apps/analytics/daily_plan.py, views_plan.py).
#   company_insight (spec 14 E4) has a live API route and starts OFF by owner order; the view reads it with
#                   default=False (apps/jobs/views.py::CompanyInsightView).
#   rashid_upgrade_moments (spec 14 E11) has a live API route and starts OFF by owner order; the view reads it with
#                   default=False (apps/rashid/views_upgrade.py).
#   monthly_report  (FT-18) has a live API route and starts OFF by owner order; the view and the builder read it
#                   with default=False (apps/analytics/monthly_report.py, views_monthly.py).
#   UPGRADE_KEYS    (upgrade 2026-12) each is turned on by the owner once its own card is built.
UPGRADE_KEYS = frozenset({
    "auto_send",
    "job_tasks_active",
    "task_ai_drafts",
    "hire_plans_active",
    "application_desk",
    "job_tracks",
    "follow_up_messages",
    "daily_plan_size",
    "match_reason_views",
    "job_alerts_count",
    "chance_filter",
    "interview_company",
    "profile_bilingual",
    "profile_viewers",
    "credits_rollover",
    "next_door_steps",
    "search_doctor",
    "early_access",
})
SEED_OFF = frozenset({"featured_jobs", "priority_support", "urgent_badge", "rashid_reactions", "rashid_cosmetics",
                      "job_trust_signals", "daily_plan", "company_insight", "rashid_upgrade_moments",
                      "monthly_report"}) | UPGRADE_KEYS


def seed_state(key: str) -> bool:
    return key not in SEED_OFF


def ensure_switch(feature) -> FeatureFlag:
    flag, _ = FeatureFlag.objects.get_or_create(
        key=feature.key,
        defaults={"label": feature.label_en or feature.key, "category": CATEGORY, "is_enabled": seed_state(feature.key),
                  "description": "Kill switch for this catalogue feature. Off blocks it for everyone."})
    return flag


def ensure_all(feature_model) -> int:
    before = FeatureFlag.objects.count()
    for f in feature_model.objects.all():
        ensure_switch(f)
    return FeatureFlag.objects.count() - before
