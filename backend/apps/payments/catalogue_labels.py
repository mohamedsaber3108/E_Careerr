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
