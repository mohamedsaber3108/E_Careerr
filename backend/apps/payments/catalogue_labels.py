"""Arabic labels for the pricing catalogue features (spec 07 task 12).

A translation of the English label the seed writes (`key` with underscores as spaces, first letter capital).
Used by `seed_pricing_catalog` for new rows and by migration 0006 to fill rows whose `label_ar` is blank.
Neither ever overwrites a label an admin has written.
"""

LABELS_AR = {
    "job_search": "البحث عن وظائف",
    "direct_apply_link": "رابط التقديم المباشر",
    "native_quick_apply": "التقديم السريع داخل المنصة",
    "assisted_apply": "التقديم بمساعدة الذكاء الاصطناعي",
    "cv_profiles": "ملفات السيرة الذاتية",
    "cv_tailor": "تخصيص السيرة الذاتية للوظيفة",
    "match_score": "درجة التوافق مع الوظيفة",
    "match_explanation": "شرح درجة التوافق",
    "daily_picks": "ترشيحات يومية",
    "career_report": "تقرير المسار المهني",
    "ai_credits": "رصيد الذكاء الاصطناعي",
    "voice_interviews": "مقابلات صوتية",
    "job_alerts": "تنبيهات الوظائف",
    "salary_insights": "تحليلات الرواتب",
    "priority_support": "دعم ذو أولوية",
    "saved_jobs": "الوظائف المحفوظة",
    "applications_tracker": "متابعة الطلبات",
    "skills_explorer": "مستكشف المهارات",
    "career_graph": "خريطة المسار المهني",
    "talent_score": "درجة الموهبة",
    "assessments": "اختبارات التقييم",
    "coding_practice": "تدريب البرمجة",
    "interview_practice_text": "تدريب المقابلات الكتابي",
    "profile_visibility_boost": "تعزيز ظهور الملف الشخصي",
    "browser_extension": "إضافة المتصفح",
    "job_posts_active": "الوظائف المنشورة النشطة",
    "candidate_search": "البحث عن المرشحين",
    "seats": "مقاعد الفريق",
    "ai_ranking": "ترتيب المرشحين بالذكاء الاصطناعي",
    "featured_jobs": "الوظائف المميزة",
    "talent_pools": "مجموعات المواهب",
    "employer_branding": "هوية صاحب العمل",
    "analytics": "التحليلات",
    "api_access": "الوصول عبر واجهة البرمجة",
}

# Spec 07 catalogue completion: features that exist in code but were missing from the catalogue.
# key -> (type, period, English label, Arabic label). The yaml lists the same keys; a test keeps them equal.
NEW_FEATURES = {
    "semantic_search": ("bool", "none", "Semantic search", "البحث الدلالي"),
    "companies_directory": ("bool", "none", "Companies directory", "دليل الشركات"),
    "cover_letters": ("limit", "month", "Cover letters", "خطابات التقديم"),
    "resume_builder": ("bool", "none", "Resume builder", "منشئ السيرة الذاتية"),
    "ats_score": ("limit", "month", "ATS score check", "فحص درجة التوافق مع أنظمة التتبع"),
    "career_brain": ("enum", "none", "Career brain", "العقل المهني"),
    "career_goals": ("limit", "none", "Career goals and learning plan", "الأهداف المهنية وخطة التعلم"),
    "rashid_assistant": ("bool", "none", "Rashid assistant", "المساعد رشيد"),
    "rashid_reactions": ("bool", "none", "Rashid reactions", "تفاعل رشيد مع نشاطك"),
    "rashid_cosmetics": ("bool", "none", "Rashid themes", "مظاهر رشيد"),
    "notification_center": ("bool", "none", "Notification center", "مركز الإشعارات"),
    "portfolio_analysis": ("limit", "month", "Portfolio analysis", "تحليل الأعمال والمشاريع"),
    "billing_checkout": ("bool", "none", "Checkout and billing history", "الدفع وسجل الفواتير"),
    "job_trust_signals": ("bool", "none", "Job trust signals", "مؤشرات الثقة في الوظيفة"),
    "daily_plan": ("bool", "none", "Daily plan", "الخطة اليومية"),
    "company_insight": ("bool", "none", "Company insight card", "بطاقة معلومات الشركة"),
    "rashid_upgrade_moments": ("bool", "none", "Rashid explains plan limits", "رشيد يشرح حدود الباقة"),
    "ad_free": ("bool", "none", "Ad-free experience", "تجربة بدون إعلانات"),
    "monthly_report": ("bool", "none", "Monthly self-development report", "تقرير التطوير الذاتي الشهري"),
}

# Catalogue keys with no code surface of their own yet. They stay in the catalogue, marked planned in the
# description (the Feature model has no status field), so the registry gate does not count them as unwired.
PLANNED_NOTES = {
    "ai_credits": "Planned: not a route. Spend is checked and charged inside the AI gateway (spec 07 task 8).",
    "cv_profiles": "Planned: a cap on stored CVs. No separate surface; the limit applies to resume/resumes.",
    "featured_jobs": "Planned: employer job boost is not built yet.",
    "priority_support": "Planned: needs an owner decision (what support, who answers).",
}

LABELS_AR["urgent_badge"] = "شارة وظيفة عاجلة"
LABELS_AR.update({key: spec[3] for key, spec in NEW_FEATURES.items()})
