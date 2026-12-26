"""Suggested plan values, VAT default and add-on definitions (P02). All of it is SUGGESTED, pending owner approval.

Used by migrations 0009/0010 and by `seed_pricing_catalog`. Nothing here switches enforcement on, activates a price,
or overwrites a value an admin has set: a cell is written only when it is missing, or still holds the old
placeholder from the first seed and nobody has edited the plan (see `apply_suggested`).
"""
from __future__ import annotations

SUGGESTED_SOURCE = "suggested_pending_owner_approval"
ADMIN_SOURCE = "admin"

INDIVIDUAL = ("individual-free", "individual-pro", "individual-plus")
EMPLOYER = ("employer-free", "employer-starter", "employer-growth", "employer-scale")
ALL_PLANS = INDIVIDUAL + EMPLOYER

# feature key -> {plan slug: value}. A plan not listed is "not assigned" (no cell).
SUGGESTED: dict[str, dict[str, object]] = {
    "semantic_search": {p: True for p in ALL_PLANS},
    "companies_directory": {p: True for p in ALL_PLANS},
    "cover_letters": dict(zip(INDIVIDUAL, (3, 40, 150))),
    "resume_builder": {p: True for p in INDIVIDUAL},
    "ats_score": dict(zip(INDIVIDUAL, (5, 50, -1))),
    "career_brain": dict(zip(INDIVIDUAL, ("basic", "full", "full"))),
    "career_goals": dict(zip(INDIVIDUAL, (1, 5, -1))),
    "rashid_assistant": {p: True for p in INDIVIDUAL},  # usage is metered through ai_credits
    "rashid_reactions": {p: True for p in INDIVIDUAL},  # a light touch for all; the switch is OFF until the owner decides
    "rashid_cosmetics": dict(zip(INDIVIDUAL, (False, True, True))),  # themes are a perk of the paid plans
    "notification_center": {p: True for p in ALL_PLANS},
    "portfolio_analysis": dict(zip(INDIVIDUAL, (0, 2, 10))),
    "billing_checkout": {p: True for p in ALL_PLANS},
    "job_trust_signals": {p: True for p in ALL_PLANS},  # spec 14 E1: trust is for everybody; the switch is OFF until the owner decides
    "rashid_upgrade_moments": {p: True for p in INDIVIDUAL},  # spec 14 E11: an explanation, not a perk; the switch is OFF until the owner decides
    "company_insight": {p: True for p in ALL_PLANS},  # spec 14 E4: knowing the company is for everybody; the switch is OFF until the owner decides
    "daily_plan": dict(zip(INDIVIDUAL, (False, True, True))),  # spec 14 E2: a curated daily list is a paid feature (owner direction)
    "ad_free": dict(zip(INDIVIDUAL, (False, True, True))),  # FT-17: paid plans see no ads; the master switch `ads` is OFF anyway
    "monthly_report": dict(zip(INDIVIDUAL, (False, True, True))),  # FT-18: deep analysis is a paid feature (owner direction)
    # Upgrade 2026-12. Values wait for the owner; every switch starts OFF.
    "auto_send": dict(zip(INDIVIDUAL, (False, True, True))),
    "job_tasks_active": dict(zip(EMPLOYER, (1, 3, 15, -1))),
    "task_ai_drafts": dict(zip(EMPLOYER, (1, 5, 30, 100))),
    "hire_plans_active": dict(zip(EMPLOYER, (0, 1, 5, 20))),
    "application_desk": dict(zip(INDIVIDUAL, (1, 30, 70))),
    "job_tracks": dict(zip(INDIVIDUAL, (1, 1, 2))),
    "follow_up_messages": dict(zip(INDIVIDUAL, (False, False, True))),
    "daily_plan_size": dict(zip(INDIVIDUAL, (0, 3, 5))),
    "match_reason_views": dict(zip(INDIVIDUAL, (10, -1, -1))),
    "job_alerts_count": dict(zip(INDIVIDUAL, (1, 10, -1))),
    "chance_filter": dict(zip(INDIVIDUAL, (True, True, True))),
    "interview_company": dict(zip(INDIVIDUAL, (False, False, True))),
    "profile_bilingual": dict(zip(INDIVIDUAL, (False, False, True))),
    "profile_viewers": dict(zip(INDIVIDUAL, (False, False, True))),
    "credits_rollover": dict(zip(INDIVIDUAL, (0, 0, 1000))),
    "next_door_steps": dict(zip(INDIVIDUAL, (1, 3, 3))),
    "search_doctor": dict(zip(INDIVIDUAL, (False, True, True))),
    "early_access": dict(zip(INDIVIDUAL, (False, False, True))),
}

# The first seed wrote these placeholders on individual-pro and individual-plus; they may be replaced.
OLD_PLACEHOLDERS = (False, 0, None)

# Feature definitions that must change so the suggested values are valid: (type, period, audience).
FEATURE_FIXES = {
    "career_goals": ("limit", "none"),
    "resume_builder": ("bool", "none"),
}
FEATURE_AUDIENCE_BOTH = ("semantic_search", "companies_directory", "notification_center", "billing_checkout")

# Employer feature missing from the catalogue; used by the urgent-badge add-on.
URGENT_BADGE = {"key": "urgent_badge", "type": "limit", "period": "none", "audience": "employer",
                "label_en": "Urgent job badge", "label_ar": "شارة وظيفة عاجلة",
                "description": "Planned: shown on a job post for a limited time; granted by the add-on."}

# VAT: one setting. Owner order 2026-12-06: 14%, shown inclusive for every plan. Per-audience override defaults to inclusive.
VAT_DEFAULT = {"rate_percent": 14, "display_mode": "inclusive",
               "audience_override": {"individual": "inclusive", "employer": "inclusive"}}
VAT_MODES = ("inclusive", "exclusive")

# Add-ons from pricing_catalog.yaml: slug, audience, amount (piastres), grants, duration_days, name_en, name_ar.
ADDONS = [
    ("addon-interview-pack", "individual", 4900, {"voice_interviews": 5}, None, "Interview pack", "حزمة المقابلات"),
    ("addon-ai-credits-500", "individual", 3900, {"ai_credits": 500}, None, "500 AI credits", "٥٠٠ رصيد ذكاء اصطناعي"),
    ("addon-assisted-apply-50", "individual", 4900, {"assisted_apply": 50}, None, "50 assisted applications",
     "٥٠ تقديمًا بمساعدة"),
    ("addon-single-job-post", "employer", 24900, {"job_posts_active": 1}, 30, "Single job post", "إعلان وظيفة واحد"),
    ("addon-featured-boost", "employer", 14900, {"featured_jobs": 1}, 7, "Featured boost", "ترويج وظيفة"),
    ("addon-urgent-badge", "employer", 9900, {"urgent_badge": 1}, None, "Urgent badge", "شارة عاجل"),
    ("addon-cv-unlock-20", "employer", 29900, {"candidate_search": 20}, None, "20 CV unlocks", "فتح ٢٠ سيرة ذاتية"),
]

# Seven days of Pro for a short search. INACTIVE and with no price: it cannot be switched on until the owner sets one.
SEARCH_PASS = ("addon-search-pass-7", "individual", 0, {"plan": "individual-pro"}, 7, "7-day search pass",
               "باقة بحث 7 أيام")

SPRINT = {"slug": "sprint", "name_en": "Hiring sprint", "name_ar": "حزمة التوظيف السريع", "price_amount": 179900,
          "items": [("employer-growth", 1), ("addon-featured-boost", 3)]}


def apply_suggested(plan_model, feature_model, cell_model, plan_slugs=None) -> int:
    """Write suggested cells. Returns the number written. Never overwrites an admin-set value.

    A missing cell is created with source=SUGGESTED_SOURCE. An existing cell is replaced only when its source is
    blank, it still holds an old placeholder, and its plan has not been edited by an admin.
    """
    written = 0
    plans = {p.slug: p for p in plan_model.objects.filter(slug__in=plan_slugs or ALL_PLANS)}
    for key, per_plan in SUGGESTED.items():
        feature = feature_model.objects.filter(key=key).first()
        if feature is None:
            continue
        for slug, value in per_plan.items():
            plan = plans.get(slug)
            if plan is None:
                continue
            cell = cell_model.objects.filter(plan=plan, feature=feature).first()
            if cell is None:
                cell_model.objects.create(plan=plan, feature=feature, value_json=value, source=SUGGESTED_SOURCE)
                written += 1
            elif (cell.source == "" and not plan.admin_edited and cell.value_json in OLD_PLACEHOLDERS
                  and cell.value_json != value):
                cell.value_json, cell.source = value, SUGGESTED_SOURCE
                cell.save(update_fields=["value_json", "source", "updated_at"])
                written += 1
    return written


def ensure_addons(package_model, spec_model) -> int:
    """Create the add-on Packages (INACTIVE) with their AddonSpec. Existing rows are left exactly as they are."""
    made = 0
    for slug, audience, amount, grants, days, name_en, name_ar in (*ADDONS, SEARCH_PASS):
        pkg, created = package_model.objects.get_or_create(slug=slug, defaults={
            "name": name_en, "audience": audience, "price_amount": amount, "currency": "EGP",
            "interval": "one_time", "is_active": False,
            "description": ""})
        made += int(created)
        spec_model.objects.get_or_create(package=pkg, defaults={
            "grants_json": grants, "duration_days": days, "name_ar": name_ar})
    return made


def ensure_urgent_badge(feature_model) -> None:
    u = URGENT_BADGE
    feature_model.objects.get_or_create(key=u["key"], defaults={k: v for k, v in u.items() if k != "key"})
