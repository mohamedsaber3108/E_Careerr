"""Candidate plans v2 (2026-12-24): Free, Pro and Max. A proposal, not a price list.

`manage.py load_plans_v2` turns this into a draft on the admin page "Plan changes". Nothing changes for a customer
until a person publishes that draft. Amounts are in minor units. The slug `individual-plus` stays; its public name
becomes Max. Employer plans keep their prices and gain three limits.
"""
from __future__ import annotations

from .catalogue_suggested import EMPLOYER, INDIVIDUAL, SUGGESTED
from .catalogue_switches import UPGRADE_KEYS

TITLE = "Plans v2: Free, Pro, Max"

# Heading on the plans page -> feature keys in order. A feature not listed is shown last, under "more".
GROUPS: dict[str, tuple[str, ...]] = {
    "find": ("job_search", "direct_apply_link", "saved_jobs", "applications_tracker", "chance_filter", "match_score",
             "match_explanation", "match_reason_views", "next_door_steps", "job_alerts", "job_alerts_count",
             "daily_plan", "daily_plan_size", "daily_picks", "semantic_search", "companies_directory",
             "company_insight", "job_trust_signals"),
    "apply": ("application_desk", "auto_send", "job_tracks", "native_quick_apply", "assisted_apply",
              "browser_extension", "follow_up_messages"),
    "cv": ("cv_profiles", "resume_builder", "cv_tailor", "cover_letters", "ats_score", "portfolio_analysis",
           "profile_bilingual", "profile_visibility_boost"),
    "interview": ("interview_practice_text", "voice_interviews", "interview_company"),
    "rashid": ("rashid_assistant", "ai_credits", "credits_rollover", "rashid_reactions", "rashid_cosmetics",
               "rashid_upgrade_moments", "ad_free", "early_access"),
    "insight": ("salary_insights", "skills_explorer", "talent_score", "career_graph", "career_brain", "career_goals",
                "career_report", "monthly_report", "search_doctor", "profile_viewers"),
    "hiring": ("job_posts_active", "candidate_search", "ai_ranking", "talent_pools", "job_tasks_active",
               "task_ai_drafts", "hire_plans_active", "featured_jobs", "urgent_badge"),
    "team": ("seats", "employer_branding", "analytics", "api_access"),
}

# Public wording that reads better than the first automatic labels: key -> (English, Arabic)
LABELS = {
    "direct_apply_link": ("Direct link to the employer", "رابط مباشر لصاحب العمل"),
    "applications_tracker": ("Track your applications", "متابعة تقديماتك"),
    "match_score": ("How well you fit each job", "مدى مناسبتك لكل وظيفة"),
    "match_explanation": ("Why each job fits you", "سبب مناسبة كل وظيفة لك"),
    "semantic_search": ("Search by meaning", "بحث بالمعنى"),
    "assisted_apply": ("Extension fills the application form", "الإضافة تملأ نموذج التقديم"),
    "native_quick_apply": ("Quick apply on E-Career", "تقديم سريع داخل المنصة"),
    "cv_profiles": ("CV versions", "نسخ السيرة الذاتية"),
    "cv_tailor": ("CVs tailored to a job", "سير ذاتية مخصصة لوظيفة"),
    "ats_score": ("CV check against hiring systems", "فحص السيرة مع أنظمة التوظيف"),
    "interview_practice_text": ("Written interview practice", "تدريب مقابلات كتابي"),
    "voice_interviews": ("Voice interview practice", "تدريب مقابلات صوتي"),
    "ai_credits": ("Rashid credits", "رصيد رشيد"),
    "ad_free": ("No ads", "بدون إعلانات"),
    "talent_score": ("Your profile strength", "قوة ملفك"),
}

NAMES = {
    "individual-free": {"name_en": "Free", "name_ar": "مجاني",
                        "tagline_en": "Find the right job and apply direct",
                        "tagline_ar": "تلاقي الوظيفة المناسبة وتقدم مباشر",
                        "benefits": ["job_search", "direct_apply_link", "cv_tailor"], "highlight": False},
    "individual-pro": {"name_en": "Pro", "name_ar": "برو",
                       "tagline_en": "Rashid prepares every application",
                       "tagline_ar": "رشيد يجهز لك كل تقديم",
                       "benefits": ["application_desk", "daily_plan", "cv_tailor", "ai_credits"], "highlight": True},
    "individual-plus": {"name_en": "Max", "name_ar": "ماكس",
                        "tagline_en": "For an active search on more than one track",
                        "tagline_ar": "لبحث نشط على أكتر من مسار",
                        "benefits": ["job_tracks", "application_desk", "voice_interviews", "ai_credits"],
                        "highlight": False},
}

PRICES = {
    "individual-pro": [("month", "EGP", 9900), ("year", "EGP", 99000), ("month", "USD", 299), ("year", "USD", 2990)],
    "individual-plus": [("month", "EGP", 16900), ("year", "EGP", 169000), ("month", "USD", 499), ("year", "USD", 4990)],
}

# Limits that exist today and move with the new prices. New features take their value from catalogue_suggested.
LIMITS = {
    "ai_credits": (60, 800, 2000), "cv_tailor": (3, 40, 100), "cover_letters": (3, 40, 100),
    "assisted_apply": (5, 60, 150), "cv_profiles": (1, 5, 20), "voice_interviews": (1, 4, 10),
    "interview_practice_text": (2, 20, -1),
}


def payload() -> dict:
    plans: dict[str, dict] = {}
    for i, slug in enumerate(INDIVIDUAL):
        values = {key: triple[i] for key, triple in LIMITS.items()}
        values.update({k: SUGGESTED[k][slug] for k in sorted(UPGRADE_KEYS) if slug in SUGGESTED[k]})
        plans[slug] = {**NAMES[slug], "is_public": True, "values": values,
                       "prices": [{"interval": n, "currency": c, "amount": a} for n, c, a in PRICES.get(slug, [])]}
    for slug in EMPLOYER:
        plans[slug] = {"values": {k: SUGGESTED[k][slug] for k in sorted(UPGRADE_KEYS) if slug in SUGGESTED[k]}}
    features = {key: {"group": group, "sort": n} for group, keys in GROUPS.items() for n, key in enumerate(keys, 1)}
    for key, (en, ar) in LABELS.items():
        features.setdefault(key, {}).update(label_en=en, label_ar=ar)
    return {"plans": plans, "features": features}
